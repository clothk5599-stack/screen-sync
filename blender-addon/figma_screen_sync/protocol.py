import base64
import binascii
import json
import secrets

from .constants import MAX_IMAGE_BYTES
from .models import ScreenPayload, ScreenSource


MAX_ENCODED_REQUEST_BYTES = MAX_IMAGE_BYTES * 2


class ProtocolError(ValueError):
    pass


class InvalidSessionError(ProtocolError):
    pass


class PayloadTooLargeError(ProtocolError):
    pass


class EncodedPayloadTooLargeError(PayloadTooLargeError):
    pass


class DecodedPayloadTooLargeError(PayloadTooLargeError):
    pass


def decode_screen_request(body: bytes, session_token: str | None) -> ScreenPayload:
    if len(body) > MAX_ENCODED_REQUEST_BYTES:
        raise EncodedPayloadTooLargeError("Encoded request is too large")
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ProtocolError("Request must be valid UTF-8 JSON") from error
    if not isinstance(data, dict):
        raise ProtocolError("Request must be a JSON object")
    received_token = data.get("sessionToken")
    if (
        session_token is None
        or not isinstance(received_token, str)
        or not secrets.compare_digest(received_token, session_token)
    ):
        raise InvalidSessionError("Invalid or expired session")
    source = data.get("source")
    if not isinstance(source, dict) or source.get("kind") != "figma":
        raise ProtocolError("Source must be a Figma frame")
    frame_name = source.get("frameName")
    file_key = source.get("fileKey")
    node_id = source.get("nodeId")
    if not all(
        isinstance(value, str) and value.strip()
        for value in (frame_name, file_key, node_id)
    ):
        raise ProtocolError("Figma source metadata is incomplete")
    width_px = data.get("widthPx")
    height_px = data.get("heightPx")
    export_scale = data.get("exportScale")
    if (
        not isinstance(width_px, int)
        or isinstance(width_px, bool)
        or width_px <= 0
        or not isinstance(height_px, int)
        or isinstance(height_px, bool)
        or height_px <= 0
    ):
        raise ProtocolError("Pixel dimensions must be positive integers")
    if isinstance(export_scale, bool) or export_scale not in (1, 2, 4):
        raise ProtocolError("Export scale must be 1, 2, or 4")
    encoded_image = data.get("imageBase64")
    if not isinstance(encoded_image, str):
        raise ProtocolError("PNG data is missing")
    try:
        image_bytes = base64.b64decode(encoded_image, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ProtocolError("PNG data is not valid base64") from error
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise DecodedPayloadTooLargeError("PNG exceeds the 32 MB limit")
    if not image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ProtocolError("Image must be a PNG")
    return ScreenPayload(
        source=ScreenSource(
            kind="figma",
            frame_name=frame_name.strip(),
            file_key=file_key.strip(),
            node_id=node_id.strip(),
        ),
        width_px=width_px,
        height_px=height_px,
        export_scale=float(export_scale),
        image_bytes=image_bytes,
    )
