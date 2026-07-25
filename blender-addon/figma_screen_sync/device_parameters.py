from dataclasses import dataclass

from .constants import (
    BEVEL_AMOUNT_SOCKET_ID,
    BEVEL_SEGMENTS_SOCKET_ID,
    BEVEL_SHAPE_SOCKET_ID,
    BODY_ENABLED_SOCKET_ID,
    CURVE_AXIS_SOCKET_ID,
    CURVE_ENABLED_SOCKET_ID,
    CURVE_OBJECT_SOCKET_ID,
    CURVE_VERTICES_SOCKET_ID,
    DEVICE_THICKNESS_SOCKET_ID,
    GEOMETRY_MODIFIER_NAME,
    HEIGHT_SOCKET_ID,
    SCREEN_BEVEL_ENABLED_SOCKET_ID,
    SCREEN_BEVEL_SOCKET_ID,
    THICKNESS_SCALE_SOCKET_ID,
    WIDTH_SOCKET_ID,
)
from .screen_service import ScreenSyncError


@dataclass(frozen=True)
class DeviceParameters:
    width_mm: float = 65.0
    height_mm: float = 65.0
    body_enabled: bool = True
    screen_bevel_enabled: bool = True
    screen_bevel_mm: float = 7.0
    device_thickness_mm: float = 10.0
    thickness_scale: float = 1.0
    bevel_amount_mm: float = 0.005
    bevel_segments: int = 10
    bevel_shape: float = 0.5
    curve_vertices: int = 2
    curve_enabled: bool = False
    curve_object: object | None = None
    curve_axis: tuple[float, float, float] = (-1.0, 0.0, 0.0)


_SOCKET_FIELDS = (
    ("width_mm", WIDTH_SOCKET_ID),
    ("height_mm", HEIGHT_SOCKET_ID),
    ("body_enabled", BODY_ENABLED_SOCKET_ID),
    ("screen_bevel_enabled", SCREEN_BEVEL_ENABLED_SOCKET_ID),
    ("screen_bevel_mm", SCREEN_BEVEL_SOCKET_ID),
    ("device_thickness_mm", DEVICE_THICKNESS_SOCKET_ID),
    ("thickness_scale", THICKNESS_SCALE_SOCKET_ID),
    ("bevel_amount_mm", BEVEL_AMOUNT_SOCKET_ID),
    ("bevel_segments", BEVEL_SEGMENTS_SOCKET_ID),
    ("bevel_shape", BEVEL_SHAPE_SOCKET_ID),
    ("curve_vertices", CURVE_VERTICES_SOCKET_ID),
    ("curve_enabled", CURVE_ENABLED_SOCKET_ID),
    ("curve_object", CURVE_OBJECT_SOCKET_ID),
    ("curve_axis", CURVE_AXIS_SOCKET_ID),
)


def read_device_parameters(screen) -> DeviceParameters:
    modifier = _device_modifier(screen)
    values = {
        field_name: _modifier_input(modifier, socket_id).value
        for field_name, socket_id in _SOCKET_FIELDS
    }
    values["curve_axis"] = tuple(values["curve_axis"])
    return DeviceParameters(**values)


def apply_device_parameters(screen, parameters: DeviceParameters) -> None:
    _validate_device_parameters(parameters)
    modifier = _device_modifier(screen)
    inputs = {
        field_name: _modifier_input(modifier, socket_id)
        for field_name, socket_id in _SOCKET_FIELDS
    }
    for field_name, input_socket in inputs.items():
        input_socket.value = getattr(parameters, field_name)


def _validate_device_parameters(parameters: DeviceParameters) -> None:
    if parameters.width_mm <= 0:
        raise ScreenSyncError("Width must be greater than zero")
    if parameters.height_mm <= 0:
        raise ScreenSyncError("Height must be greater than zero")
    if parameters.bevel_segments < 1:
        raise ScreenSyncError("Bevel Segments must be at least 1")
    if parameters.curve_vertices < 2:
        raise ScreenSyncError("Curve Vertices must be at least 2")
    if not 0.0 <= parameters.bevel_shape <= 1.0:
        raise ScreenSyncError("Bevel Shape must be between 0.0 and 1.0")


def _device_modifier(screen):
    modifier = screen.modifiers.get(GEOMETRY_MODIFIER_NAME)
    if modifier is None:
        raise ScreenSyncError(GEOMETRY_MODIFIER_NAME)
    return modifier


def _modifier_input(modifier, socket_id):
    try:
        input_socket = getattr(modifier.properties.inputs, socket_id)
        input_socket.value
    except AttributeError as error:
        raise ScreenSyncError(f"{socket_id}.value") from error
    return input_socket
