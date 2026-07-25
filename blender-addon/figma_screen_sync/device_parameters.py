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
    ("width_mm", WIDTH_SOCKET_ID, "Width"),
    ("height_mm", HEIGHT_SOCKET_ID, "Height"),
    ("body_enabled", BODY_ENABLED_SOCKET_ID, "Body Enabled"),
    (
        "screen_bevel_enabled",
        SCREEN_BEVEL_ENABLED_SOCKET_ID,
        "Screen Bevel Enabled",
    ),
    ("screen_bevel_mm", SCREEN_BEVEL_SOCKET_ID, "Screen Bevel"),
    (
        "device_thickness_mm",
        DEVICE_THICKNESS_SOCKET_ID,
        "Device Thickness",
    ),
    ("thickness_scale", THICKNESS_SCALE_SOCKET_ID, "Thickness Scale"),
    ("bevel_amount_mm", BEVEL_AMOUNT_SOCKET_ID, "Bevel Amount"),
    ("bevel_segments", BEVEL_SEGMENTS_SOCKET_ID, "Bevel Segments"),
    ("bevel_shape", BEVEL_SHAPE_SOCKET_ID, "Bevel Shape"),
    ("curve_vertices", CURVE_VERTICES_SOCKET_ID, "Curve Vertices"),
    ("curve_enabled", CURVE_ENABLED_SOCKET_ID, "Curve Enabled"),
    ("curve_object", CURVE_OBJECT_SOCKET_ID, "Curve Object"),
    ("curve_axis", CURVE_AXIS_SOCKET_ID, "Curve Axis"),
)


def _screen_sync_error(message):
    from .screen_service import ScreenSyncError

    return ScreenSyncError(message)


def read_device_parameters(screen) -> DeviceParameters:
    modifier = _device_modifier(screen)
    values = {
        field_name: _read_modifier_value(
            _modifier_input(modifier, socket_id, friendly_name),
            friendly_name,
        )
        for field_name, socket_id, friendly_name in _SOCKET_FIELDS
    }
    try:
        values["curve_axis"] = tuple(values["curve_axis"])
    except Exception as error:
        raise _screen_sync_error("Curve Axis could not be read") from error
    return DeviceParameters(**values)


def apply_device_parameters(screen, parameters: DeviceParameters) -> None:
    _validate_device_parameters(parameters)
    modifier = _device_modifier(screen)
    inputs = [
        (
            field_name,
            _modifier_input(modifier, socket_id, friendly_name),
            friendly_name,
        )
        for field_name, socket_id, friendly_name in _SOCKET_FIELDS
    ]
    snapshots = [
        (
            field_name,
            input_socket,
            friendly_name,
            _snapshot_modifier_value(
                field_name,
                _read_modifier_value(input_socket, friendly_name),
            ),
        )
        for field_name, input_socket, friendly_name in inputs
    ]
    for field_name, input_socket, friendly_name, _previous_value in snapshots:
        try:
            _write_modifier_value(
                input_socket,
                getattr(parameters, field_name),
                friendly_name,
            )
        except Exception as error:
            rollback_errors = []
            for (
                _snapshot_field_name,
                snapshot_socket,
                snapshot_friendly_name,
                previous_value,
            ) in reversed(snapshots):
                try:
                    snapshot_socket.value = previous_value
                except Exception as rollback_error:
                    rollback_errors.append(
                        (snapshot_friendly_name, rollback_error)
                    )
            if rollback_errors:
                rollback_details = ", ".join(
                    f"{name}: {rollback_error}"
                    for name, rollback_error in rollback_errors
                )
                raise _screen_sync_error(
                    f"{friendly_name} could not be written and device "
                    f"parameters could not be restored ({rollback_details})"
                ) from error
            from .screen_service import ScreenSyncError

            if isinstance(error, ScreenSyncError):
                raise
            raise _screen_sync_error(
                f"{friendly_name} could not be written"
            ) from error


def _validate_device_parameters(parameters: DeviceParameters) -> None:
    if parameters.width_mm <= 0:
        raise _screen_sync_error("Width must be greater than zero")
    if parameters.height_mm <= 0:
        raise _screen_sync_error("Height must be greater than zero")
    if parameters.bevel_segments < 1:
        raise _screen_sync_error("Bevel Segments must be at least 1")
    if parameters.curve_vertices < 2:
        raise _screen_sync_error("Curve Vertices must be at least 2")
    if not 0.0 <= parameters.bevel_shape <= 1.0:
        raise _screen_sync_error("Bevel Shape must be between 0.0 and 1.0")


def _device_modifier(screen):
    modifier = screen.modifiers.get(GEOMETRY_MODIFIER_NAME)
    if modifier is None:
        raise _screen_sync_error(GEOMETRY_MODIFIER_NAME)
    return modifier


def _modifier_input(modifier, socket_id, friendly_name):
    try:
        return getattr(modifier.properties.inputs, socket_id)
    except Exception as error:
        raise _screen_sync_error(
            f"{friendly_name} socket is unavailable"
        ) from error


def _read_modifier_value(input_socket, friendly_name):
    try:
        return input_socket.value
    except Exception as error:
        raise _screen_sync_error(
            f"{friendly_name} could not be read"
        ) from error


def _snapshot_modifier_value(field_name, value):
    if field_name == "curve_axis":
        try:
            return tuple(value)
        except Exception as error:
            raise _screen_sync_error("Curve Axis could not be read") from error
    return value


def _write_modifier_value(input_socket, value, friendly_name):
    try:
        input_socket.value = value
    except Exception as error:
        raise _screen_sync_error(
            f"{friendly_name} could not be written"
        ) from error
