import json
import queue
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer

from .constants import BRIDGE_HOST, BRIDGE_PORT, MAX_IMAGE_BYTES
from .models import ScreenPayload
from .protocol import (
    InvalidSessionError,
    PayloadTooLargeError,
    ProtocolError,
    decode_screen_request,
)


_REQUEST_BODY_TIMEOUT_SECONDS = 1.0
SESSION_INACTIVITY_TIMEOUT_SECONDS = 30 * 60


class _LoopbackHTTPServer(ThreadingHTTPServer):
    def server_bind(self) -> None:
        TCPServer.server_bind(self)
        self.server_name = self.server_address[0]
        self.server_port = self.server_address[1]


class BridgeController:
    def __init__(self, host: str = BRIDGE_HOST, port: int = BRIDGE_PORT):
        if host != "127.0.0.1":
            raise ValueError("Bridge host must be 127.0.0.1")
        self._host = host
        self._port = port
        self._session_token: str | None = None
        self._session_last_activity: float | None = None
        self._payloads: queue.Queue[ScreenPayload] = queue.Queue()
        self._connected = False
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._running = threading.Event()
        self._active_connections: set[socket.socket] = set()

    @property
    def port(self) -> int:
        if self._server is not None:
            return self._server.server_address[1]
        return self._port

    @property
    def status(self) -> str:
        with self._lock:
            self._expire_inactive_session_locked()
            return "connected" if self._connected else "waiting"

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._server = _LoopbackHTTPServer((self._host, self._port), self._handler())
            self._server.daemon_threads = False
            self._server.block_on_close = True
            self._session_token = secrets.token_urlsafe(32)
            self._session_last_activity = None
            self._connected = False
            self._running.set()
            self._thread = threading.Thread(
                target=self._server.serve_forever,
                name="figma-screen-sync-bridge",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            server = self._server
            thread = self._thread
            self._server = None
            self._thread = None
            self._session_token = None
            self._session_last_activity = None
            self._connected = False
            self._running.clear()
            self.clear_payloads()
            active_connections = tuple(self._active_connections)
        if server is not None:
            server.shutdown()
        for connection in active_connections:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                connection.close()
            except OSError:
                pass
        if server is not None:
            server.server_close()
        if thread is not None and thread is not threading.current_thread():
            thread.join()

    def pop_payload(self) -> ScreenPayload | None:
        try:
            return self._payloads.get_nowait()
        except queue.Empty:
            return None

    def clear_payloads(self) -> None:
        while self.pop_payload() is not None:
            pass

    def _open_session(self) -> str | None:
        with self._lock:
            if not self._running.is_set():
                return None
            self._expire_inactive_session_locked()
            if self._session_token is None:
                self._session_token = secrets.token_urlsafe(32)
            self._connected = True
            self._session_last_activity = time.monotonic()
            return self._session_token

    def _session_token_for_validation(self) -> str | None:
        with self._lock:
            if not self._running.is_set():
                return None
            self._expire_inactive_session_locked()
            if not self._connected:
                return None
            return self._session_token

    def _close_session(self, session_token: str) -> bool:
        with self._lock:
            if not self._running.is_set():
                return False
            self._expire_inactive_session_locked()
            if (
                not self._connected
                or self._session_token is None
                or not secrets.compare_digest(session_token, self._session_token)
            ):
                return False
            self._session_token = None
            self._session_last_activity = None
            self._connected = False
            self.clear_payloads()
            return True

    def _expire_inactive_session_locked(self) -> None:
        if not self._connected or self._session_last_activity is None:
            return
        inactive_seconds = time.monotonic() - self._session_last_activity
        if inactive_seconds < SESSION_INACTIVITY_TIMEOUT_SECONDS:
            return
        self._session_token = None
        self._session_last_activity = None
        self._connected = False

    def _register_connection(self, connection: socket.socket) -> bool:
        with self._lock:
            if not self._running.is_set():
                return False
            self._active_connections.add(connection)
            return True

    def _unregister_connection(self, connection: socket.socket) -> None:
        with self._lock:
            self._active_connections.discard(connection)

    def _is_running(self) -> bool:
        return self._running.is_set()

    def _enqueue_payload(
        self,
        payload: ScreenPayload,
        session_token: str | None = None,
    ) -> bool:
        with self._lock:
            if not self._running.is_set():
                return False
            if session_token is not None:
                self._expire_inactive_session_locked()
                if (
                    not self._connected
                    or self._session_token is None
                    or not secrets.compare_digest(session_token, self._session_token)
                ):
                    return False
                self._session_last_activity = time.monotonic()
            self._payloads.put(payload)
            return True

    def _handler(self):
        controller = self

        class BridgeRequestHandler(BaseHTTPRequestHandler):
            def setup(self) -> None:
                super().setup()
                self._registered = controller._register_connection(self.connection)

            def handle(self) -> None:
                if self._registered:
                    super().handle()

            def finish(self) -> None:
                try:
                    super().finish()
                finally:
                    if getattr(self, "_registered", False):
                        controller._unregister_connection(self.connection)

            def do_OPTIONS(self) -> None:
                self._send_json(200, {})

            def do_GET(self) -> None:
                try:
                    if self.path == "/v1/health":
                        self._send_json(200, {"status": controller.status})
                    else:
                        self._send_json(404, {"error": "Not found"})
                except Exception:
                    self._send_json(500, {"error": "Internal server error"})

            def do_POST(self) -> None:
                try:
                    if (
                        self.path
                        in {"/v1/session", "/v1/session/close", "/v1/screens"}
                        and self.headers.get_content_type() != "application/json"
                    ):
                        self._send_json(
                            415,
                            {"error": "Content type must be application/json"},
                        )
                        return
                    if self.path == "/v1/session":
                        session_token = controller._open_session()
                        if session_token is None:
                            self._send_json(503, {"error": "Bridge unavailable"})
                        else:
                            self._send_json(200, {"sessionToken": session_token})
                    elif self.path == "/v1/session/close":
                        self._post_session_close()
                    elif self.path == "/v1/screens":
                        self._post_screen()
                    else:
                        self._send_json(404, {"error": "Not found"})
                except Exception:
                    self._send_json(500, {"error": "Internal server error"})

            def _post_session_close(self) -> None:
                try:
                    content_length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    self._send_json(400, {"error": "Invalid session request"})
                    return
                if content_length < 0 or content_length > MAX_IMAGE_BYTES * 2:
                    self._send_json(400, {"error": "Invalid session request"})
                    return
                body = self._read_body(content_length)
                if body is None:
                    if controller._is_running():
                        self._send_json(400, {"error": "Invalid session request"})
                    return
                try:
                    data = json.loads(body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send_json(400, {"error": "Invalid session request"})
                    return
                session_token = (
                    data.get("sessionToken")
                    if isinstance(data, dict)
                    else None
                )
                if not isinstance(session_token, str) or not controller._close_session(
                    session_token
                ):
                    self._send_json(401, {"error": "Invalid or expired session"})
                    return
                self._send_json(200, {"status": "disconnected"})

            def _post_screen(self) -> None:
                try:
                    content_length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    self._send_json(400, {"error": "Invalid request"})
                    return
                if content_length < 0 or content_length > MAX_IMAGE_BYTES * 2:
                    self._send_json(413, {"error": "Screen payload is too large"})
                    return
                try:
                    body = self._read_body(content_length)
                    if body is None:
                        if controller._is_running():
                            self._send_json(400, {"error": "Invalid screen request"})
                        return
                    session_token = controller._session_token_for_validation()
                    payload = decode_screen_request(body, session_token)
                except InvalidSessionError:
                    self._send_json(401, {"error": "Invalid or expired session"})
                    return
                except PayloadTooLargeError:
                    self._send_json(413, {"error": "Screen payload is too large"})
                    return
                except ProtocolError:
                    self._send_json(400, {"error": "Invalid screen request"})
                    return
                if controller._enqueue_payload(payload, session_token):
                    self._send_json(202, {"status": "queued"})
                elif controller._is_running():
                    self._send_json(401, {"error": "Invalid or expired session"})

            def _read_body(self, content_length: int) -> bytes | None:
                deadline = time.monotonic() + _REQUEST_BODY_TIMEOUT_SECONDS
                body = bytearray()
                while len(body) < content_length:
                    if not controller._is_running():
                        return None
                    timeout = deadline - time.monotonic()
                    if timeout <= 0:
                        return None
                    self.connection.settimeout(timeout)
                    try:
                        chunk = self.rfile.read1(min(64 * 1024, content_length - len(body)))
                    except (OSError, TimeoutError):
                        return None
                    if not chunk:
                        return None
                    body.extend(chunk)
                return bytes(body)

            def send_error(
                self,
                code: int,
                message: str | None = None,
                explain: str | None = None,
            ) -> None:
                self._send_json(code, {"error": "Unsupported method"})

            def _send_json(self, status: int, payload: dict[str, str]) -> None:
                body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header(
                    "Access-Control-Allow-Headers",
                    "Content-Type, X-Screen-Sync-Session",
                )
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                return

        return BridgeRequestHandler
