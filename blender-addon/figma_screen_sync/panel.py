import bpy

from .constants import GEOMETRY_MODIFIER_NAME, HEIGHT_SOCKET_ID, WIDTH_SOCKET_ID
from .device_properties import active_generated_device
from .operators import has_incompatible_exact_template_source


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

        device_box = layout.box()
        device_box.label(text="Device")
        device_box.prop(
            scene,
            "screen_sync_device_body_enabled",
            text="Body On/Off",
        )
        device_box.prop(
            scene,
            "screen_sync_device_screen_bevel_enabled",
            text="Screen Bevel On/Off",
        )

        dimensions_box = layout.box()
        dimensions_box.label(text="Device Dimensions (mm)")
        dimensions_box.prop(
            scene,
            "screen_sync_device_width_mm",
            text="Width (mm)",
        )
        dimensions_box.prop(
            scene,
            "screen_sync_device_height_mm",
            text="Height (mm)",
        )
        dimensions_box.prop(
            scene,
            "screen_sync_device_screen_bevel_mm",
            text="Screen Bevel (mm)",
        )
        dimensions_box.prop(
            scene,
            "screen_sync_device_device_thickness_mm",
            text="Device Thickness (mm)",
        )
        dimensions_box.prop(
            scene,
            "screen_sync_device_thickness_scale",
            text="Thickness Scale",
        )

        edge_bevel_box = layout.box()
        edge_bevel_box.label(text="Edge Bevel")
        edge_bevel_box.prop(
            scene,
            "screen_sync_device_bevel_amount_mm",
            text="Bevel Amount (mm)",
        )
        edge_bevel_box.prop(
            scene,
            "screen_sync_device_bevel_segments",
            text="Bevel Segments",
        )
        edge_bevel_box.prop(
            scene,
            "screen_sync_device_bevel_shape",
            text="Bevel Shape",
        )

        curve_deform_box = layout.box()
        curve_deform_box.label(text="Curve Deform")
        curve_deform_box.prop(
            scene,
            "screen_sync_device_curve_enabled",
            text="Enable",
        )
        curve_deform_box.prop(
            scene,
            "screen_sync_device_curve_vertices",
            text="X/Y Vertices",
        )
        curve_deform_box.prop(
            scene,
            "screen_sync_device_curve_object",
            text="Curve Object",
        )
        curve_deform_box.prop(
            scene,
            "screen_sync_device_curve_axis",
            text="Axis",
        )
        if (
            scene.screen_sync_device_curve_enabled
            and scene.screen_sync_device_curve_object is None
        ):
            curve_deform_box.label(
                text="Choose a Curve Object to see curve deformation",
                icon="INFO",
            )

        screen = active_generated_device(context)
        if screen is None:
            layout.operator("screen_sync.spawn_device", text="Spawn Device")
            return

        selected_device_box = layout.box()
        selected_device_box.label(text=f"Selected Device: {screen.name}")
        source_kind = screen.get("screen_sync_source_kind", "unknown")
        source_name = screen.get("screen_sync_frame_name", screen.name)
        selected_device_box.label(text=f"Source: {source_kind} — {source_name}")
        width_px = screen.get("screen_sync_width_px")
        height_px = screen.get("screen_sync_height_px")
        if width_px and height_px:
            selected_device_box.label(text=f"Pixels: {width_px} x {height_px}px")
        dimensions = _screen_dimensions(screen)
        if dimensions is not None:
            width_mm, height_mm = dimensions
            selected_device_box.label(
                text=(
                    "Physical: "
                    f"{_millimeters(width_mm)} x {_millimeters(height_mm)} mm"
                )
            )
        if source_kind == "figma":
            selected_device_box.prop(
                scene,
                "screen_sync_lock_physical_size",
                text="Lock Physical Size",
            )
