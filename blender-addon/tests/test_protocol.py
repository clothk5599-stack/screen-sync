import base64
import json
import socket
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from figma_screen_sync.bridge import BridgeController
from figma_screen_sync.constants import MAX_IMAGE_BYTES
from figma_screen_sync.protocol import (
    InvalidSessionError,
    ProtocolError,
    decode_screen_request,
)


PNG = b"\x89PNG\r\n\x1a\nfixture"
JSON_HEADERS = {"Content-Type": "application/json"}


def request_body(**overrides):
    payload = {
        "sessionToken": "secret",
        "source": {
            "kind": "figma",
            "frameName": "Cluster",
            "fileKey": "file-key",
            "nodeId": "1:2",
        },
        "widthPx": 1920,
        "heightPx": 1080,
        "exportScale": 2,
        "imageBase64": base64.b64encode(PNG).decode("ascii"),
    }
    payload.update(overrides)
    return json.dumps(payload).encode("utf-8")


def session_body(session_token):
    return json.dumps({"sessionToken": session_token}).encode("utf-8")


class ProtocolTests(unittest.TestCase):
    def test_decodes_valid_request(self):
        payload = decode_screen_request(request_body(), "secret")
        self.assertEqual(payload.width_px, 1920)
        self.assertEqual(payload.height_px, 1080)
        self.assertEqual(payload.image_bytes, PNG)

    def test_rejects_wrong_session(self):
        with self.assertRaisesRegex(InvalidSessionError, "session"):
            decode_screen_request(request_body(), "other")

    def test_rejects_invalid_png(self):
        bad = base64.b64encode(b"not-png").decode("ascii")
        with self.assertRaisesRegex(ProtocolError, "PNG"):
            decode_screen_request(request_body(imageBase64=bad), "secret")

    def test_rejects_boolean_numeric_fields(self):
        for field_name, value, error_message in (
            ("widthPx", True, "Pixel dimensions"),
            ("heightPx", False, "Pixel dimensions"),
            ("exportScale", True, "Export scale"),
        ):
            with self.subTest(field_name=field_name):
                with self.assertRaisesRegex(ProtocolError, error_message):
                    decode_screen_request(request_body(**{field_name: value}), "secret")

    def test_rejects_oversized_body(self):
        with self.assertRaisesRegex(ProtocolError, "too large") as caught:
            decode_screen_request(b"x" * (MAX_IMAGE_BYTES * 2 + 1), "secret")
        self.assertEqual(type(caught.exception).__name__, "EncodedPayloadTooLargeError")

    def test_distinguishes_decoded_png_size_errors(self):
        oversized_png = b"\x89PNG\r\n\x1a\nx"
        encoded_png = base64.b64encode(oversized_png).decode("ascii")

        with (
            patch("figma_screen_sync.protocol.MAX_IMAGE_BYTES", 8),
            patch(
                "figma_screen_sync.protocol.MAX_ENCODED_REQUEST_BYTES",
                1024,
                create=True,
            ),
        ):
            with self.assertRaisesRegex(ProtocolError, "PNG") as caught:
                decode_screen_request(
                    request_body(imageBase64=encoded_png),
                    "secret",
                )

        self.assertEqual(type(caught.exception).__name__, "DecodedPayloadTooLargeError")

    def test_rejects_malformed_strict_base64(self):
        with self.assertRaisesRegex(ProtocolError, "base64"):
            decode_screen_request(request_body(imageBase64="not-valid-base64!"), "secret")


class BridgeControllerTests(unittest.TestCase):
    def test_rejects_non_loopback_host(self):
        with self.assertRaisesRegex(ValueError, "127.0.0.1"):
            BridgeController(host="0.0.0.0")

    def test_serves_session_and_queues_valid_screens(self):
        controller = BridgeController(port=0)
        controller.start()
        thread = controller._thread
        base_url = f"http://127.0.0.1:{controller.port}"
        try:
            health, headers = request_json(f"{base_url}/v1/health")
            self.assertEqual(health, {"status": "waiting"})
            self.assertEqual(headers["Access-Control-Allow-Origin"], "*")

            session, _ = request_json(
                f"{base_url}/v1/session",
                method="POST",
                headers=JSON_HEADERS,
            )
            self.assertEqual(controller.status, "connected")
            self.assertIsInstance(session["sessionToken"], str)

            _, headers = request_json(
                f"{base_url}/v1/screens",
                method="POST",
                body=request_body(sessionToken=session["sessionToken"]),
                headers=JSON_HEADERS,
            )
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(controller.pop_payload().image_bytes, PNG)

            _, headers = request_json(f"{base_url}/v1/screens", method="OPTIONS")
            self.assertEqual(headers["Access-Control-Allow-Methods"], "GET, POST, OPTIONS")
        finally:
            controller.stop()
        self.assertFalse(thread.is_alive())

    def test_returns_401_with_standard_headers_for_a_stale_session(self):
        controller = BridgeController(port=0)
        controller.start()
        try:
            status, body, headers = request_response(
                f"http://127.0.0.1:{controller.port}/v1/screens",
                method="POST",
                body=request_body(sessionToken="stale-token"),
                headers=JSON_HEADERS,
            )
        finally:
            controller.stop()

        self.assertEqual(status, 401)
        self.assertEqual(body, b'{"error":"Invalid or expired session"}')
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(headers["Access-Control-Allow-Origin"], "*")
        self.assertEqual(
            headers["Access-Control-Allow-Headers"],
            "Content-Type, X-Screen-Sync-Session",
        )
        self.assertEqual(headers["Access-Control-Allow-Methods"], "GET, POST, OPTIONS")
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_keeps_other_protocol_validation_errors_at_400(self):
        controller = BridgeController(port=0)
        controller.start()
        try:
            session, _ = request_json(
                f"http://127.0.0.1:{controller.port}/v1/session",
                method="POST",
                headers=JSON_HEADERS,
            )
            status, body, headers = request_response(
                f"http://127.0.0.1:{controller.port}/v1/screens",
                method="POST",
                body=request_body(
                    sessionToken=session["sessionToken"],
                    widthPx=0,
                ),
                headers=JSON_HEADERS,
            )
        finally:
            controller.stop()

        self.assertEqual(status, 400)
        self.assertEqual(body, b'{"error":"Invalid screen request"}')
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_returns_json_headers_for_unsupported_methods(self):
        controller = BridgeController(port=0)
        controller.start()
        try:
            status, body, headers = request_response(
                f"http://127.0.0.1:{controller.port}/v1/health",
                method="PUT",
            )
        finally:
            controller.stop()
        self.assertEqual(status, 501)
        self.assertEqual(body, b'{"error":"Unsupported method"}')
        self.assertEqual(headers["Access-Control-Allow-Origin"], "*")
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_stop_prevents_inflight_request_from_queueing(self):
        controller = BridgeController(port=0)
        controller.start()
        thread = controller._thread
        client = socket.create_connection(("127.0.0.1", controller.port), timeout=1)
        try:
            session, _ = request_json(
                f"http://127.0.0.1:{controller.port}/v1/session",
                method="POST",
                headers=JSON_HEADERS,
            )
            body = request_body(sessionToken=session["sessionToken"])
            request = (
                "POST /v1/screens HTTP/1.1\r\n"
                "Host: 127.0.0.1\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\n"
                "Connection: close\r\n"
                "\r\n"
            ).encode("ascii")
            client.sendall(request + body[:1])
            time.sleep(0.05)

            controller.stop()

            try:
                client.sendall(body[1:])
            except OSError:
                pass
            time.sleep(0.05)
            self.assertIsNone(controller.pop_payload())
        finally:
            client.close()
            controller.stop()
        self.assertFalse(thread.is_alive())

    def test_stop_discards_pending_payloads_before_restart(self):
        controller = BridgeController(port=0)
        controller.start()
        try:
            payload = decode_screen_request(
                request_body(sessionToken=controller._session_token),
                controller._session_token,
            )
            self.assertTrue(controller._enqueue_payload(payload))

            controller.stop()
            controller.start()

            self.assertIsNone(controller.pop_payload())
        finally:
            controller.stop()

    def test_restart_rotates_session_and_rejects_the_previous_token(self):
        controller = BridgeController(port=0)
        controller.start()
        try:
            first_session, _ = request_json(
                f"http://127.0.0.1:{controller.port}/v1/session",
                method="POST",
                headers=JSON_HEADERS,
            )
            first_token = first_session["sessionToken"]
            controller.stop()
            self.assertIsNone(controller._session_token)
            self.assertFalse(controller._connected)

            controller.start()
            second_session, _ = request_json(
                f"http://127.0.0.1:{controller.port}/v1/session",
                method="POST",
                headers=JSON_HEADERS,
            )
            second_token = second_session["sessionToken"]

            self.assertNotEqual(first_token, second_token)
            status, body, _ = request_response(
                f"http://127.0.0.1:{controller.port}/v1/screens",
                method="POST",
                body=request_body(sessionToken=first_token),
                headers=JSON_HEADERS,
            )
            self.assertEqual(status, 401)
            self.assertEqual(body, b'{"error":"Invalid or expired session"}')
        finally:
            controller.stop()

    def test_session_expires_after_thirty_minutes_of_inactivity(self):
        controller = BridgeController(port=0)
        controller.start()
        try:
            session, _ = request_json(
                f"http://127.0.0.1:{controller.port}/v1/session",
                method="POST",
                headers=JSON_HEADERS,
            )
            expired_token = session["sessionToken"]
            controller._session_last_activity = time.monotonic() - (30 * 60) - 1

            status, body, _ = request_response(
                f"http://127.0.0.1:{controller.port}/v1/screens",
                method="POST",
                body=request_body(sessionToken=expired_token),
                headers=JSON_HEADERS,
            )

            self.assertEqual(status, 401)
            self.assertEqual(body, b'{"error":"Invalid or expired session"}')
            self.assertEqual(controller.status, "waiting")
            self.assertIsNone(controller._session_token)

            renewed_session, _ = request_json(
                f"http://127.0.0.1:{controller.port}/v1/session",
                method="POST",
                headers=JSON_HEADERS,
            )
            self.assertNotEqual(renewed_session["sessionToken"], expired_token)
        finally:
            controller.stop()

    def test_session_close_revokes_token_clears_queue_and_disconnects(self):
        controller = BridgeController(port=0)
        controller.start()
        try:
            base_url = f"http://127.0.0.1:{controller.port}"
            session, _ = request_json(
                f"{base_url}/v1/session",
                method="POST",
                headers=JSON_HEADERS,
            )
            session_token = session["sessionToken"]
            status, _, _ = request_response(
                f"{base_url}/v1/screens",
                method="POST",
                body=request_body(sessionToken=session_token),
                headers=JSON_HEADERS,
            )
            self.assertEqual(status, 202)

            status, body, headers = request_response(
                f"{base_url}/v1/session/close",
                method="POST",
                body=session_body(session_token),
                headers=JSON_HEADERS,
            )

            self.assertEqual(status, 200)
            self.assertEqual(body, b'{"status":"disconnected"}')
            assert_standard_headers(self, headers)
            self.assertEqual(controller.status, "waiting")
            self.assertFalse(controller._connected)
            self.assertIsNone(controller._session_token)
            self.assertIsNone(controller.pop_payload())
        finally:
            controller.stop()

    def test_closed_session_is_stale_for_close_and_upload_then_reconnect_rotates(self):
        controller = BridgeController(port=0)
        controller.start()
        try:
            base_url = f"http://127.0.0.1:{controller.port}"
            first_session, _ = request_json(
                f"{base_url}/v1/session",
                method="POST",
                headers=JSON_HEADERS,
            )
            stale_token = first_session["sessionToken"]
            status, _, _ = request_response(
                f"{base_url}/v1/session/close",
                method="POST",
                body=session_body(stale_token),
                headers=JSON_HEADERS,
            )
            self.assertEqual(status, 200)

            second_session, _ = request_json(
                f"{base_url}/v1/session",
                method="POST",
                headers=JSON_HEADERS,
            )
            current_token = second_session["sessionToken"]
            self.assertNotEqual(current_token, stale_token)

            for path, body in (
                ("/v1/session/close", session_body(stale_token)),
                ("/v1/screens", request_body(sessionToken=stale_token)),
            ):
                with self.subTest(path=path):
                    status, response_body, headers = request_response(
                        f"{base_url}{path}",
                        method="POST",
                        body=body,
                        headers=JSON_HEADERS,
                    )
                    self.assertEqual(status, 401)
                    self.assertEqual(
                        response_body,
                        b'{"error":"Invalid or expired session"}',
                    )
                    assert_standard_headers(self, headers)

            self.assertEqual(controller.status, "connected")
            self.assertEqual(controller._session_token, current_token)
        finally:
            controller.stop()

    def test_post_endpoints_require_application_json_with_standard_headers(self):
        controller = BridgeController(port=0)
        controller.start()
        try:
            base_url = f"http://127.0.0.1:{controller.port}"
            for path, body in (
                ("/v1/session", b"{}"),
                ("/v1/session/close", session_body("secret")),
                ("/v1/screens", request_body()),
            ):
                for headers in ({}, {"Content-Type": "text/plain"}):
                    with self.subTest(path=path, headers=headers):
                        status, response_body, response_headers = request_response(
                            f"{base_url}{path}",
                            method="POST",
                            body=body,
                            headers=headers,
                        )
                        self.assertEqual(status, 415)
                        self.assertEqual(
                            response_body,
                            b'{"error":"Content type must be application/json"}',
                        )
                        assert_standard_headers(self, response_headers)
        finally:
            controller.stop()

    def test_post_endpoints_allow_application_json_charset_parameters(self):
        controller = BridgeController(port=0)
        controller.start()
        try:
            base_url = f"http://127.0.0.1:{controller.port}"
            session, _ = request_json(
                f"{base_url}/v1/session",
                method="POST",
                body=b"{}",
                headers={"Content-Type": "application/json; charset=UTF-8"},
            )
            status, body, _ = request_response(
                f"{base_url}/v1/screens",
                method="POST",
                body=request_body(sessionToken=session["sessionToken"]),
                headers={"Content-Type": "application/json;charset=utf-8"},
            )
            self.assertEqual(status, 202)
            self.assertEqual(body, b'{"status":"queued"}')
            status, body, headers = request_response(
                f"{base_url}/v1/session/close",
                method="POST",
                body=session_body(session["sessionToken"]),
                headers={"Content-Type": "application/json;charset=UTF-8"},
            )
            self.assertEqual(status, 200)
            self.assertEqual(body, b'{"status":"disconnected"}')
            assert_standard_headers(self, headers)
        finally:
            controller.stop()

    def test_encoded_and_decoded_size_failures_return_413(self):
        controller = BridgeController(port=0)
        controller.start()
        try:
            base_url = f"http://127.0.0.1:{controller.port}"
            session, _ = request_json(
                f"{base_url}/v1/session",
                method="POST",
                headers=JSON_HEADERS,
            )

            with patch("figma_screen_sync.bridge.MAX_IMAGE_BYTES", 8):
                status, _, headers = request_response(
                    f"{base_url}/v1/screens",
                    method="POST",
                    body=b"x" * 17,
                    headers=JSON_HEADERS,
                )
            self.assertEqual(status, 413)
            assert_standard_headers(self, headers)

            oversized_png = b"\x89PNG\r\n\x1a\nx"
            encoded_png = base64.b64encode(oversized_png).decode("ascii")
            with (
                patch("figma_screen_sync.protocol.MAX_IMAGE_BYTES", 8),
                patch(
                    "figma_screen_sync.protocol.MAX_ENCODED_REQUEST_BYTES",
                    1024,
                    create=True,
                ),
            ):
                status, body, headers = request_response(
                    f"{base_url}/v1/screens",
                    method="POST",
                    body=request_body(
                        sessionToken=session["sessionToken"],
                        imageBase64=encoded_png,
                    ),
                    headers=JSON_HEADERS,
                )
            self.assertEqual(status, 413)
            self.assertEqual(body, b'{"error":"Screen payload is too large"}')
            assert_standard_headers(self, headers)
        finally:
            controller.stop()


def assert_standard_headers(test_case, headers):
    test_case.assertEqual(headers["Content-Type"], "application/json")
    test_case.assertEqual(headers["Access-Control-Allow-Origin"], "*")
    test_case.assertEqual(
        headers["Access-Control-Allow-Headers"],
        "Content-Type, X-Screen-Sync-Session",
    )
    test_case.assertEqual(
        headers["Access-Control-Allow-Methods"],
        "GET, POST, OPTIONS",
    )
    test_case.assertEqual(headers["Cache-Control"], "no-store")


def request_json(url, method="GET", body=None, headers=None):
    status, response_body, response_headers = request_response(
        url,
        method,
        body,
        headers,
    )
    if status >= 400:
        raise AssertionError(f"Unexpected HTTP status {status}")
    return json.loads(response_body.decode("utf-8")), response_headers


def request_response(url, method="GET", body=None, headers=None):
    request = Request(url, data=body, method=method, headers=headers or {})
    try:
        with urlopen(request) as response:
            return response.status, response.read(), response.headers
    except HTTPError as error:
        return error.code, error.read(), error.headers


if __name__ == "__main__":
    unittest.main()
