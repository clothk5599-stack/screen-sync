from __future__ import annotations

from dataclasses import fields, replace

import bpy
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
_UPDATING_SCENES = set()

DEVICE_PROPERTY_NAMES = tuple(
    f"{_PROPERTY_PREFIX}{field.name}" for field in fields(DeviceParameters)
)


def active_generated_device(context) -> bpy.types.Object | None:
    if context is None:
        return None
    try:
        view_layer = context.view_layer
        device = view_layer.objects.active
        if device is None or not device.select_get(view_layer=view_layer):
            return None
        if device.get(_GENERATED_BY_KEY) != _GENERATED_BY_VALUE:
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
            _synchronize_curve_object_property(scene, parameters.curve_object)
            return parameters
        except Exception:
            pass
    parameters = _read_scene_parameters(scene)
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
            apply_device_parameters(
                device,
                replace(parameters, **{field_name: value}),
            )
        except Exception:
            _store_scene_default(scene, field_name, value)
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
    try:
        current_curve_object = scene.screen_sync_device_curve_object
        if current_curve_object is curve_object:
            return
    except (AttributeError, ReferenceError):
        if curve_object is None:
            return
    _UPDATING_SCENES.add(update_key)
    try:
        scene.screen_sync_device_curve_object = curve_object
    finally:
        _UPDATING_SCENES.discard(update_key)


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
    except Exception:
        for property_name in reversed(registered_properties):
            if hasattr(bpy.types.Scene, property_name):
                delattr(bpy.types.Scene, property_name)
        raise


def unregister_device_properties() -> None:
    for property_name in reversed(DEVICE_PROPERTY_NAMES):
        if hasattr(bpy.types.Scene, property_name):
            delattr(bpy.types.Scene, property_name)
    _UPDATING_SCENES.clear()
