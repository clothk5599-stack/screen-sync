import bpy

from .constants import GEOMETRY_MODIFIER_NAME, HEIGHT_SOCKET_ID, WIDTH_SOCKET_ID
from .operators import has_incompatible_exact_template_source


_GENERATED_BY_KEY = "screen_sync_generated_by"
_GENERATED_BY_VALUE = "figma_screen_sync"


def _active_linked_screen(context):
    screen = context.active_object
    if screen is None:
        return None
    if screen.get(_GENERATED_BY_KEY) != _GENERATED_BY_VALUE:
        return None
    return screen


def _screen_dimensions(screen) -> tuple[float, float] | None:
    try:
        inputs = screen.modifiers[GEOMETRY_MODIFIER_NAME].properties.inputs
        return (
            getattr(inputs, WIDTH_SOCKET_ID).value,
            getattr(inputs, HEIGHT_SOCKET_ID).value,
        )
    except (AttributeError, KeyError):
        return None


def _millimeters(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".")


class SCREEN_SYNC_PT_main(bpy.types.Panel):
    bl_idname = "SCREEN_SYNC_PT_main"
    bl_label = "Figma Screen Sync"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Screen Sync"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        status = scene.screen_sync_connection_status
        icon = {
            "Connected": "CHECKMARK",
            "Waiting for Figma": "TIME",
            "Disconnected": "UNLINKED",
        }.get(status, "INFO")

        layout.row().label(text=status, icon=icon)
        if status == "Disconnected":
            layout.operator("screen_sync.start_bridge", text="Start Figma Connection")
        else:
            layout.operator("screen_sync.stop_bridge", text="Disconnect")

        if scene.screen_sync_last_message:
            layout.label(text=scene.screen_sync_last_message, icon="INFO")
        if status == "Disconnected" and has_incompatible_exact_template_source():
            layout.operator(
                "screen_sync.restore_template",
                text="Restore Bundled Template",
            )

        layout.separator()
        layout.operator("screen_sync.import_image", text="Import PNG/JPG")

        screen = _active_linked_screen(context)
        if screen is None:
            return

        box = layout.box()
        source_kind = screen.get("screen_sync_source_kind", "unknown")
        source_name = screen.get("screen_sync_frame_name", screen.name)
        box.label(text=f"Source: {source_kind} — {source_name}")
        width_px = screen.get("screen_sync_width_px")
        height_px = screen.get("screen_sync_height_px")
        if width_px and height_px:
            box.label(text=f"Pixels: {width_px} x {height_px}px")
        dimensions = _screen_dimensions(screen)
        if dimensions is not None:
            width_mm, height_mm = dimensions
            box.label(
                text=(
                    "Physical: "
                    f"{_millimeters(width_mm)} x {_millimeters(height_mm)} mm"
                )
            )
        if source_kind == "figma":
            box.prop(scene, "screen_sync_lock_physical_size", text="Lock Physical Size")
