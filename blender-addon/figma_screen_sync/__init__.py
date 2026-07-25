import re

try:
    import bpy
    from bpy.app.handlers import persistent
except ModuleNotFoundError:
    bpy = None

    def persistent(function):
        return function

from .bridge import BridgeController


bl_info = {
    "name": "Figma Screen Sync",
    "author": "H_H Design",
    "version": (0, 2, 0),
    "blender": (5, 2, 0),
    "location": "3D View > Sidebar > Screen Sync",
    "description": "Create physically accurate screens from Figma frames or local images",
    "category": "Object",
}


_TIMER_INTERVAL_SECONDS = 0.2
_GENERATED_BY_KEY = "screen_sync_generated_by"
_GENERATED_BY_VALUE = "figma_screen_sync"
_FIGMA_SOURCE_KIND = "figma"


def _teardown_previous_module_instance() -> None:
    previous_controller = globals().get("bridge_controller")
    if previous_controller is not None:
        try:
            previous_controller.stop()
        except Exception:
            pass

    previous_timer = globals().get("_main_thread_timer")
    if callable(previous_timer) and bpy.app.timers.is_registered(previous_timer):
        bpy.app.timers.unregister(previous_timer)

    previous_load_handler = globals().get("_load_pre_handler")
    if (
        callable(previous_load_handler)
        and previous_load_handler in bpy.app.handlers.load_pre
    ):
        bpy.app.handlers.load_pre.remove(previous_load_handler)

    previous_exit_handler = globals().get("_exit_pre_handler")
    if (
        callable(previous_exit_handler)
        and previous_exit_handler in bpy.app.handlers.exit_pre
    ):
        bpy.app.handlers.exit_pre.remove(previous_exit_handler)

    previous_unregister_properties = globals().get("_unregister_scene_properties")
    if callable(previous_unregister_properties):
        previous_unregister_properties()

    for class_type in reversed(globals().get("_CLASSES", ())):
        try:
            bpy.utils.unregister_class(class_type)
        except (RuntimeError, ValueError):
            pass


if bpy is not None:
    _teardown_previous_module_instance()


bridge_controller = BridgeController()
_bridge_started = False
_registered = False


def get_bridge_controller() -> BridgeController:
    return bridge_controller


def is_bridge_running() -> bool:
    return _bridge_started


def mark_bridge_started() -> None:
    global _bridge_started
    _bridge_started = True
    _synchronize_connection_status()


def stop_bridge() -> None:
    global _bridge_started
    bridge_controller.stop()
    _bridge_started = False
    _synchronize_connection_status()


@persistent
def _load_pre_handler(_unused) -> None:
    stop_bridge()


@persistent
def _exit_pre_handler(_unused) -> None:
    try:
        stop_bridge()
    except Exception:
        pass


def _active_linked_screen():
    if bpy is None:
        return None
    screen = bpy.context.view_layer.objects.active
    if screen is None:
        return None
    if screen.get(_GENERATED_BY_KEY) != _GENERATED_BY_VALUE:
        return None
    if screen.get("screen_sync_source_kind") != _FIGMA_SOURCE_KIND:
        return None
    return screen


def _get_lock_physical_size(_scene) -> bool:
    screen = _active_linked_screen()
    return bool(screen and screen.get("screen_sync_lock_physical_size"))


def _set_lock_physical_size(_scene, value: bool) -> None:
    screen = _active_linked_screen()
    if screen is not None:
        screen["screen_sync_lock_physical_size"] = bool(value)


def _sanitize_error(error: Exception) -> str:
    message = re.sub(r"\s+", " ", str(error)).strip()
    return message[:180] or "Unexpected Blender error"


def _set_connection_status(status: str) -> None:
    if bpy is None:
        return
    for scene in bpy.data.scenes:
        if hasattr(scene, "screen_sync_connection_status"):
            scene.screen_sync_connection_status = status


def _synchronize_connection_status() -> str:
    if not _bridge_started:
        status = "Disconnected"
    elif bridge_controller.status == "connected":
        status = "Connected"
    else:
        status = "Waiting for Figma"
    _set_connection_status(status)
    return status


def _main_thread_timer():
    if not _registered:
        return None

    _synchronize_connection_status()
    if not _bridge_started:
        return _TIMER_INTERVAL_SECONDS

    payload = bridge_controller.pop_payload()
    if payload is not None:
        scene = bpy.context.scene
        try:
            from .operators import place_generated_screen_in_active_scene
            from .screen_service import create_or_update_screen

            screen = create_or_update_screen(payload)
            place_generated_screen_in_active_scene(screen, scene)
        except Exception as error:
            scene.screen_sync_last_message = (
                f"Screen sync failed: {_sanitize_error(error)}"
            )
        else:
            scene.screen_sync_last_message = f"Synchronized {screen.name}"
    return _TIMER_INTERVAL_SECONDS


def _register_scene_properties() -> None:
    from bpy.props import BoolProperty, StringProperty
    from .device_properties import register_device_properties

    bpy.types.Scene.screen_sync_connection_status = StringProperty(
        name="Connection Status",
        default="Disconnected",
    )
    bpy.types.Scene.screen_sync_last_message = StringProperty(
        name="Last Result",
        default="",
    )
    bpy.types.Scene.screen_sync_import_path = StringProperty(
        name="Import Path",
        subtype="FILE_PATH",
        default="",
    )
    bpy.types.Scene.screen_sync_lock_physical_size = BoolProperty(
        name="Lock Physical Size",
        get=_get_lock_physical_size,
        set=_set_lock_physical_size,
    )
    register_device_properties()


def _unregister_scene_properties() -> None:
    if bpy is None:
        return
    from .device_properties import unregister_device_properties

    unregister_device_properties()
    for property_name in (
        "screen_sync_lock_physical_size",
        "screen_sync_import_path",
        "screen_sync_last_message",
        "screen_sync_connection_status",
    ):
        if hasattr(bpy.types.Scene, property_name):
            delattr(bpy.types.Scene, property_name)


if bpy is not None:
    from .operators import (
        SCREEN_SYNC_OT_import_image,
        SCREEN_SYNC_OT_restore_template,
        SCREEN_SYNC_OT_spawn_device,
        SCREEN_SYNC_OT_start_bridge,
        SCREEN_SYNC_OT_stop_bridge,
    )
    from .panel import SCREEN_SYNC_PT_main

    _CLASSES = (
        SCREEN_SYNC_OT_start_bridge,
        SCREEN_SYNC_OT_stop_bridge,
        SCREEN_SYNC_OT_restore_template,
        SCREEN_SYNC_OT_import_image,
        SCREEN_SYNC_OT_spawn_device,
        SCREEN_SYNC_PT_main,
    )
else:
    _CLASSES = ()


def _register_class(class_type) -> None:
    bpy.utils.register_class(class_type)


def _unregister_class(class_type) -> None:
    try:
        bpy.utils.unregister_class(class_type)
    except (RuntimeError, ValueError):
        pass


def _register_timer() -> None:
    if not bpy.app.timers.is_registered(_main_thread_timer):
        bpy.app.timers.register(
            _main_thread_timer,
            first_interval=_TIMER_INTERVAL_SECONDS,
            persistent=True,
        )


def _unregister_timer() -> None:
    if bpy is not None and bpy.app.timers.is_registered(_main_thread_timer):
        bpy.app.timers.unregister(_main_thread_timer)


def _register_load_handler() -> None:
    if _load_pre_handler not in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.append(_load_pre_handler)


def _unregister_load_handler() -> None:
    if bpy is not None and _load_pre_handler in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_load_pre_handler)


def _register_exit_handler() -> None:
    if _exit_pre_handler not in bpy.app.handlers.exit_pre:
        bpy.app.handlers.exit_pre.append(_exit_pre_handler)


def _unregister_exit_handler() -> None:
    if bpy is not None and _exit_pre_handler in bpy.app.handlers.exit_pre:
        bpy.app.handlers.exit_pre.remove(_exit_pre_handler)


def register() -> None:
    global _registered
    if bpy is None:
        raise RuntimeError("Figma Screen Sync must be registered from Blender")
    if _registered:
        return

    registered_classes = []
    try:
        for class_type in _CLASSES:
            _register_class(class_type)
            registered_classes.append(class_type)
        _register_scene_properties()
        _register_load_handler()
        _register_exit_handler()
        _register_timer()
    except Exception:
        _unregister_timer()
        _unregister_exit_handler()
        _unregister_load_handler()
        _unregister_scene_properties()
        for class_type in reversed(registered_classes):
            _unregister_class(class_type)
        _registered = False
        raise
    _registered = True


def unregister() -> None:
    global _registered
    stop_bridge()
    if bpy is None:
        _registered = False
        return
    _unregister_timer()
    _unregister_exit_handler()
    _unregister_load_handler()
    _unregister_scene_properties()
    for class_type in reversed(_CLASSES):
        _unregister_class(class_type)
    _registered = False
