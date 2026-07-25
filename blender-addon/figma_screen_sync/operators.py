from pathlib import Path

import bpy
from bpy.props import StringProperty
from bpy_extras.io_utils import ImportHelper

from . import (
    _sanitize_error,
    _set_connection_status,
    _synchronize_connection_status,
    get_bridge_controller,
    is_bridge_running,
    mark_bridge_started,
    stop_bridge,
)
from .constants import (
    GEOMETRY_MODIFIER_NAME,
    HEIGHT_SOCKET_ID,
    RESOURCE_COLLECTION_NAME,
    SOURCE_OBJECT_NAME,
    WIDTH_SOCKET_ID,
)
from .device_properties import parameters_from_context
from .screen_service import (
    ScreenSyncError,
    import_local_image,
    make_generated_screen_visible,
    rollback_generated_device,
    spawn_device,
    validate_source_contract,
)
from .template_resources import ensure_template_resources, restore_bundled_template


_SUPPORTED_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


def _screen_dimensions(screen) -> tuple[float, float]:
    inputs = screen.modifiers[GEOMETRY_MODIFIER_NAME].properties.inputs
    return (
        getattr(inputs, WIDTH_SOCKET_ID).value,
        getattr(inputs, HEIGHT_SOCKET_ID).value,
    )


def _millimeters(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".")


def _spawn_error_message(stage: str, error: Exception) -> str:
    detail = _sanitize_error(error)
    parameter_guidance = (
        (
            "Width must be greater than zero",
            "Check Width (mm); it must be greater than zero.",
        ),
        (
            "Height must be greater than zero",
            "Check Height (mm); it must be greater than zero.",
        ),
        (
            "Bevel Segments must be at least 1",
            "Check Bevel Segments; it must be at least 1.",
        ),
        (
            "Curve Vertices must be at least 2",
            "Check X/Y Vertices; it must be at least 2.",
        ),
        (
            "Bevel Shape must be between 0.0 and 1.0",
            "Check Bevel Shape; it must be between 0.0 and 1.0.",
        ),
    )
    if stage == "placement":
        guidance = "Check that the active scene collection is editable, then try again."
    elif stage == "parameters":
        guidance = "Check the named device parameters, then try again."
    else:
        guidance = next(
            (
                candidate_guidance
                for error_text, candidate_guidance in parameter_guidance
                if error_text in detail
            ),
            "Restore Bundled Template, then try again.",
        )
    return f"Device spawn failed: {guidance}"


def place_generated_screen_in_active_scene(screen, scene) -> None:
    active_collection = scene.collection
    if active_collection.objects.get(screen.name) is not screen:
        active_collection.objects.link(screen)

    resource_collection = bpy.data.collections.get(RESOURCE_COLLECTION_NAME)
    if resource_collection is not None and screen.name in resource_collection.objects:
        resource_collection.objects.unlink(screen)
    make_generated_screen_visible(screen, scene)


def has_incompatible_exact_template_source() -> bool:
    source_object = bpy.data.objects.get(SOURCE_OBJECT_NAME)
    if (
        source_object is None
        or source_object.library is not None
        or not source_object.is_editable
    ):
        return False
    try:
        validate_source_contract()
    except ScreenSyncError:
        return True
    return False


class SCREEN_SYNC_OT_start_bridge(bpy.types.Operator):
    bl_idname = "screen_sync.start_bridge"
    bl_label = "Start Figma Connection"

    @classmethod
    def poll(cls, context):
        return context is not None and getattr(context, "scene", None) is not None

    def execute(self, context):
        if is_bridge_running():
            status = _synchronize_connection_status()
            context.scene.screen_sync_last_message = status
            self.report({"INFO"}, status)
            return {"FINISHED"}

        try:
            ensure_template_resources()
            get_bridge_controller().start()
        except Exception as error:
            message = f"Connection failed: {_sanitize_error(error)}"
            _set_connection_status("Disconnected")
            context.scene.screen_sync_last_message = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}

        mark_bridge_started()
        status = _synchronize_connection_status()
        context.scene.screen_sync_last_message = status
        self.report({"INFO"}, status)
        return {"FINISHED"}


class SCREEN_SYNC_OT_stop_bridge(bpy.types.Operator):
    bl_idname = "screen_sync.stop_bridge"
    bl_label = "Disconnect"

    @classmethod
    def poll(cls, context):
        return context is not None and getattr(context, "scene", None) is not None

    def execute(self, context):
        stop_bridge()
        context.scene.screen_sync_last_message = "Disconnected"
        self.report({"INFO"}, "Disconnected")
        return {"FINISHED"}


class SCREEN_SYNC_OT_restore_template(bpy.types.Operator):
    bl_idname = "screen_sync.restore_template"
    bl_label = "Restore Bundled Template"

    @classmethod
    def poll(cls, context):
        return (
            context is not None
            and getattr(context, "scene", None) is not None
            and has_incompatible_exact_template_source()
        )

    def execute(self, context):
        try:
            stop_bridge()
            result = restore_bundled_template()
        except Exception as error:
            message = f"Template restore failed: {_sanitize_error(error)}"
            _set_connection_status("Disconnected")
            context.scene.screen_sync_last_message = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}

        message = (
            f"Restored bundled template {result.template_version}; "
            f"preserved backup {result.backup_object_name}"
        )
        context.scene.screen_sync_last_message = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class SCREEN_SYNC_OT_spawn_device(bpy.types.Operator):
    bl_idname = "screen_sync.spawn_device"
    bl_label = "Spawn Device"

    @classmethod
    def poll(cls, context):
        return context is not None and getattr(context, "scene", None) is not None

    def execute(self, context):
        screen = None
        stage = "template"
        try:
            ensure_template_resources()
            stage = "parameters"
            parameters = parameters_from_context(context)
            stage = "creation"
            screen = spawn_device(parameters)
            stage = "placement"
            place_generated_screen_in_active_scene(screen, context.scene)
        except Exception as error:
            if screen is not None:
                try:
                    rollback_generated_device(screen)
                except Exception:
                    pass
            message = _spawn_error_message(stage, error)
            context.scene.screen_sync_last_message = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}

        message = (
            f"Spawned {screen.name} "
            f"({_millimeters(parameters.width_mm)} x "
            f"{_millimeters(parameters.height_mm)} mm)"
        )
        context.scene.screen_sync_last_message = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class SCREEN_SYNC_OT_import_image(bpy.types.Operator, ImportHelper):
    bl_idname = "screen_sync.import_image"
    bl_label = "Import PNG/JPG"

    filter_glob: StringProperty(
        default="*.png;*.jpg;*.jpeg",
        options={"HIDDEN"},
    )
    filepath: StringProperty(subtype="FILE_PATH")

    @classmethod
    def poll(cls, context):
        return context is not None and getattr(context, "scene", None) is not None

    def execute(self, context):
        filepath = self.filepath or context.scene.screen_sync_import_path
        if not filepath:
            message = "Choose a PNG or JPG image to import"
            context.scene.screen_sync_last_message = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}
        if Path(filepath).suffix.lower() not in _SUPPORTED_IMAGE_SUFFIXES:
            message = "Choose a PNG or JPG image to import"
            context.scene.screen_sync_last_message = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}

        try:
            ensure_template_resources()
            screen = import_local_image(filepath)
            place_generated_screen_in_active_scene(screen, context.scene)
            width_mm, height_mm = _screen_dimensions(screen)
        except Exception as error:
            message = f"Image import failed: {_sanitize_error(error)}"
            context.scene.screen_sync_last_message = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}

        context.scene.screen_sync_import_path = filepath
        message = (
            f"Imported {screen.name} "
            f"({_millimeters(width_mm)} x {_millimeters(height_mm)} mm)"
        )
        context.scene.screen_sync_last_message = message
        self.report({"INFO"}, message)
        return {"FINISHED"}

    def invoke(self, context, _event):
        self.filepath = context.scene.screen_sync_import_path
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}
