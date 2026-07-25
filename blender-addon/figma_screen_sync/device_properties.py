from __future__ import annotations

import re
from dataclasses import fields, replace

import bpy
from bpy.app.handlers import persistent
from bpy.props import (
    BoolProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    PointerProperty,
)

from .device_parameters import (
    DeviceParameters,
    apply_device_parameters,
    read_device_parameters,
)


_GENERATED_BY_KEY = "screen_sync_generated_by"
_GENERATED_BY_VALUE = "figma_screen_sync"
_PROPERTY_PREFIX = "screen_sync_device_"
_PRIVATE_PROPERTY_PREFIX = "_screen_sync_device_"
_DEVICE_ERROR_PREFIX = "Device parameter "
_DEVICE_ERROR_ACTION = (
    "Reselect a valid Screen Sync device or restore the bundled template."
)
_UPDATING_SCENES = set()
_LAST_DEVICE_PARAMETERS = {}

DEVICE_PROPERTY_NAMES = tuple(
    f"{_PROPERTY_PREFIX}{field.name}" for field in fields(DeviceParameters)
)


def active_generated_device(context) -> bpy.types.Object | None:
    from .screen_service import is_generated_device_compatible

    if context is None:
        return None
    try:
        view_layer = context.view_layer
        device = view_layer.objects.active
        if device is None or not device.select_get(view_layer=view_layer):
            return None
        if device.get(_GENERATED_BY_KEY) != _GENERATED_BY_VALUE:
            return None
        if not is_generated_device_compatible(device):
            return None
    except (AttributeError, ReferenceError, RuntimeError):
        return None
    return device


def parameters_from_context(context) -> DeviceParameters:
    if context is None:
        return DeviceParameters()
    try:
        scene = context.scene
    except (AttributeError, ReferenceError):
        return DeviceParameters()
    return _parameters_for_scene(scene, context)


def _parameters_for_scene(scene, context) -> DeviceParameters:
    device = None
    try:
        if scene == context.scene:
            device = active_generated_device(context)
    except (AttributeError, ReferenceError):
        pass
    if device is not None:
        try:
            parameters = read_device_parameters(device)
        except Exception as error:
            parameters = _cached_device_parameters(device) or DeviceParameters()
            _set_device_parameter_error(scene, "read", error)
        else:
            _cache_device_parameters(device, parameters)
            _clear_device_parameter_error(scene)
        _synchronize_curve_object_property(scene, parameters.curve_object)
        return parameters
    parameters = _read_scene_parameters(scene)
    _clear_device_parameter_error(scene)
    _synchronize_curve_object_property(scene, parameters.curve_object)
    return parameters


def _read_scene_parameters(scene) -> DeviceParameters:
    defaults = DeviceParameters()
    values = {
        field.name: _read_scene_default(
            scene,
            field.name,
            getattr(defaults, field.name),
        )
        for field in fields(DeviceParameters)
    }
    values["curve_axis"] = tuple(values["curve_axis"])
    return DeviceParameters(**values)


def _read_scene_default(scene, field_name, default):
    try:
        value = scene.get(f"{_PRIVATE_PROPERTY_PREFIX}{field_name}", default)
    except (ReferenceError, RuntimeError, TypeError):
        return default
    if field_name != "curve_object" or value is None:
        return value
    try:
        if bpy.data.objects.get(value.name) is value:
            return value
    except (AttributeError, ReferenceError, RuntimeError):
        pass
    return None


def _store_scene_default(scene, field_name, value) -> None:
    property_name = f"{_PRIVATE_PROPERTY_PREFIX}{field_name}"
    if field_name == "curve_axis":
        value = tuple(value)
    if value is None:
        try:
            del scene[property_name]
        except KeyError:
            pass
        return
    scene[property_name] = value


def _scene_update_key(scene):
    try:
        return scene.as_pointer()
    except (AttributeError, ReferenceError):
        return id(scene)


def _device_update_key(device):
    try:
        return device.as_pointer()
    except (AttributeError, ReferenceError):
        return id(device)


def _cache_device_parameters(device, parameters) -> None:
    _LAST_DEVICE_PARAMETERS[_device_update_key(device)] = parameters


def _cached_device_parameters(device):
    return _LAST_DEVICE_PARAMETERS.get(_device_update_key(device))


def _device_error_message(operation, error) -> str:
    detail = re.sub(r"\s+", " ", str(error)).strip()
    if not detail:
        detail = "unexpected Blender error"
    return (
        f"Device parameter {operation} failed: {detail[:180]}. "
        f"{_DEVICE_ERROR_ACTION}"
    )


def _set_device_parameter_error(scene, operation, error) -> None:
    if hasattr(scene, "screen_sync_last_message"):
        scene.screen_sync_last_message = _device_error_message(
            operation,
            error,
        )


def _clear_device_parameter_error(scene) -> None:
    if (
        hasattr(scene, "screen_sync_last_message")
        and scene.screen_sync_last_message.startswith(_DEVICE_ERROR_PREFIX)
    ):
        scene.screen_sync_last_message = ""


def _get_parameter(field_name):
    def get_parameter(scene):
        return getattr(_parameters_for_scene(scene, bpy.context), field_name)

    return get_parameter


def _assign_parameter(scene, field_name, value, context) -> None:
    update_key = _scene_update_key(scene)
    if update_key in _UPDATING_SCENES:
        return
    _UPDATING_SCENES.add(update_key)
    try:
        device = None
        try:
            if scene == context.scene:
                device = active_generated_device(context)
        except (AttributeError, ReferenceError):
            pass
        if device is None:
            _store_scene_default(scene, field_name, value)
            return
        try:
            parameters = read_device_parameters(device)
        except Exception as error:
            cached_parameters = _cached_device_parameters(device)
            if cached_parameters is not None:
                _set_curve_object_property(
                    scene,
                    cached_parameters.curve_object,
                )
            _set_device_parameter_error(scene, "read", error)
            return
        _cache_device_parameters(device, parameters)
        updated_parameters = replace(parameters, **{field_name: value})
        try:
            apply_device_parameters(
                device,
                updated_parameters,
            )
        except Exception as error:
            _set_curve_object_property(
                scene,
                parameters.curve_object,
            )
            _set_device_parameter_error(scene, "update", error)
            return
        _cache_device_parameters(device, updated_parameters)
        _clear_device_parameter_error(scene)
    finally:
        _UPDATING_SCENES.discard(update_key)


def _set_parameter(field_name):
    def set_parameter(scene, value):
        _assign_parameter(scene, field_name, value, bpy.context)

    return set_parameter


def _update_curve_object(scene, context) -> None:
    _assign_parameter(
        scene,
        "curve_object",
        scene.screen_sync_device_curve_object,
        context,
    )


def _synchronize_curve_object_property(scene, curve_object) -> None:
    update_key = _scene_update_key(scene)
    if update_key in _UPDATING_SCENES:
        return
    _UPDATING_SCENES.add(update_key)
    try:
        _set_curve_object_property(scene, curve_object)
    finally:
        _UPDATING_SCENES.discard(update_key)


def _set_curve_object_property(scene, curve_object) -> None:
    try:
        current_curve_object = scene.screen_sync_device_curve_object
        if current_curve_object is curve_object:
            return
    except (AttributeError, ReferenceError):
        if curve_object is None:
            return
    scene.screen_sync_device_curve_object = curve_object


@persistent
def _selection_change_handler(_scene, _depsgraph) -> None:
    try:
        context = bpy.context
        scene = context.scene
        if hasattr(scene, "screen_sync_device_curve_object"):
            _parameters_for_scene(scene, context)
    except Exception as error:
        try:
            _set_device_parameter_error(
                bpy.context.scene,
                "selection synchronization",
                error,
            )
        except Exception:
            pass


def _register_selection_change_handler() -> None:
    if _selection_change_handler not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(
            _selection_change_handler
        )


def _unregister_selection_change_handler() -> None:
    if _selection_change_handler in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(
            _selection_change_handler
        )


def _device_property_definitions():
    defaults = DeviceParameters()
    return (
        (
            "screen_sync_device_width_mm",
            FloatProperty(
                name="Width (mm)",
                description="Physical device width in millimeters",
                default=defaults.width_mm,
                min=0.001,
                get=_get_parameter("width_mm"),
                set=_set_parameter("width_mm"),
            ),
        ),
        (
            "screen_sync_device_height_mm",
            FloatProperty(
                name="Height (mm)",
                description="Physical device height in millimeters",
                default=defaults.height_mm,
                min=0.001,
                get=_get_parameter("height_mm"),
                set=_set_parameter("height_mm"),
            ),
        ),
        (
            "screen_sync_device_body_enabled",
            BoolProperty(
                name="Body On/Off",
                description="Show or hide the device body",
                default=defaults.body_enabled,
                get=_get_parameter("body_enabled"),
                set=_set_parameter("body_enabled"),
            ),
        ),
        (
            "screen_sync_device_screen_bevel_enabled",
            BoolProperty(
                name="Screen Bevel On/Off",
                description="Show or hide the screen bevel",
                default=defaults.screen_bevel_enabled,
                get=_get_parameter("screen_bevel_enabled"),
                set=_set_parameter("screen_bevel_enabled"),
            ),
        ),
        (
            "screen_sync_device_screen_bevel_mm",
            FloatProperty(
                name="Screen Bevel (mm)",
                description="Screen bevel size in millimeters",
                default=defaults.screen_bevel_mm,
                min=0.0,
                get=_get_parameter("screen_bevel_mm"),
                set=_set_parameter("screen_bevel_mm"),
            ),
        ),
        (
            "screen_sync_device_device_thickness_mm",
            FloatProperty(
                name="Device Thickness (mm)",
                description="Physical device thickness in millimeters",
                default=defaults.device_thickness_mm,
                min=0.0,
                get=_get_parameter("device_thickness_mm"),
                set=_set_parameter("device_thickness_mm"),
            ),
        ),
        (
            "screen_sync_device_thickness_scale",
            FloatProperty(
                name="Thickness Scale",
                description="Scale applied to device thickness",
                default=defaults.thickness_scale,
                min=0.0,
                get=_get_parameter("thickness_scale"),
                set=_set_parameter("thickness_scale"),
            ),
        ),
        (
            "screen_sync_device_bevel_amount_mm",
            FloatProperty(
                name="Bevel Amount (mm)",
                description="Edge bevel amount in millimeters",
                default=defaults.bevel_amount_mm,
                min=0.0,
                get=_get_parameter("bevel_amount_mm"),
                set=_set_parameter("bevel_amount_mm"),
            ),
        ),
        (
            "screen_sync_device_bevel_segments",
            IntProperty(
                name="Bevel Segments",
                description="Number of edge bevel segments",
                default=defaults.bevel_segments,
                min=1,
                get=_get_parameter("bevel_segments"),
                set=_set_parameter("bevel_segments"),
            ),
        ),
        (
            "screen_sync_device_bevel_shape",
            FloatProperty(
                name="Bevel Shape",
                description="Shape of the edge bevel profile",
                default=defaults.bevel_shape,
                min=0.0,
                max=1.0,
                get=_get_parameter("bevel_shape"),
                set=_set_parameter("bevel_shape"),
            ),
        ),
        (
            "screen_sync_device_curve_vertices",
            IntProperty(
                name="X/Y Vertices",
                description="Number of vertices used for curve deformation",
                default=defaults.curve_vertices,
                min=2,
                get=_get_parameter("curve_vertices"),
                set=_set_parameter("curve_vertices"),
            ),
        ),
        (
            "screen_sync_device_curve_enabled",
            BoolProperty(
                name="Enable",
                description="Enable curve deformation",
                default=defaults.curve_enabled,
                get=_get_parameter("curve_enabled"),
                set=_set_parameter("curve_enabled"),
            ),
        ),
        (
            "screen_sync_device_curve_object",
            PointerProperty(
                name="Curve Object",
                description="Curve object used to deform the device",
                type=bpy.types.Object,
                update=_update_curve_object,
            ),
        ),
        (
            "screen_sync_device_curve_axis",
            FloatVectorProperty(
                name="Axis",
                description="Axis used for curve deformation",
                default=defaults.curve_axis,
                size=3,
                get=_get_parameter("curve_axis"),
                set=_set_parameter("curve_axis"),
            ),
        ),
    )


def register_device_properties() -> None:
    unregister_device_properties()
    registered_properties = []
    try:
        for property_name, definition in _device_property_definitions():
            setattr(bpy.types.Scene, property_name, definition)
            registered_properties.append(property_name)
        _register_selection_change_handler()
    except Exception:
        _unregister_selection_change_handler()
        for property_name in reversed(registered_properties):
            if hasattr(bpy.types.Scene, property_name):
                delattr(bpy.types.Scene, property_name)
        raise
    _selection_change_handler(None, None)


def unregister_device_properties() -> None:
    _unregister_selection_change_handler()
    for property_name in reversed(DEVICE_PROPERTY_NAMES):
        if hasattr(bpy.types.Scene, property_name):
            delattr(bpy.types.Scene, property_name)
    _UPDATING_SCENES.clear()
    _LAST_DEVICE_PARAMETERS.clear()
