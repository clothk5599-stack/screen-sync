import importlib
import os
import socket
import sys
import tempfile
import time
import warnings
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import bpy


ADDON_ROOT = Path(__file__).resolve().parents[1]
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from template_contract_manifest import (
    validate_interface_manifest,
    validate_millimeter_semantics,
    validate_modifier_defaults,
)

SCREEN_SYNC_ROOT = ADDON_ROOT.parent
IMAGE_FIXTURE = SCREEN_SYNC_ROOT / "fixtures" / "screen-320x180.png"
OWNERSHIP_KEY = "screen_sync_ownership_id"
GENERATED_MATERIAL_KEY = "screen_sync_generated_material"
GENERATED_IMAGE_KEY = "screen_sync_generated_image"
DEVICE_PROPERTY_NAMES = (
    "screen_sync_device_width_mm",
    "screen_sync_device_height_mm",
    "screen_sync_device_body_enabled",
    "screen_sync_device_screen_bevel_enabled",
    "screen_sync_device_screen_bevel_mm",
    "screen_sync_device_device_thickness_mm",
    "screen_sync_device_thickness_scale",
    "screen_sync_device_bevel_amount_mm",
    "screen_sync_device_bevel_segments",
    "screen_sync_device_bevel_shape",
    "screen_sync_device_curve_vertices",
    "screen_sync_device_curve_enabled",
    "screen_sync_device_curve_object",
    "screen_sync_device_curve_axis",
)
SCENE_PROPERTY_NAMES = (
    "screen_sync_connection_status",
    "screen_sync_last_message",
    "screen_sync_import_path",
    "screen_sync_lock_physical_size",
    *DEVICE_PROPERTY_NAMES,
)


def _payload(node_id, frame_name, width_px=320, height_px=180):
    from figma_screen_sync.models import ScreenPayload, ScreenSource

    return ScreenPayload(
        source=ScreenSource(
            kind="figma",
            frame_name=frame_name,
            file_key="file-a",
            node_id=node_id,
        ),
        width_px=width_px,
        height_px=height_px,
        export_scale=1.0,
        image_bytes=IMAGE_FIXTURE.read_bytes(),
    )


def _dimensions(screen):
    inputs = screen.modifiers["ScreenCreation"].properties.inputs
    return inputs.Socket_2.value, inputs.Socket_3.value


def _material(screen):
    return screen.modifiers["ScreenCreation"].properties.inputs.Socket_16.value


def _image(screen):
    return _material(screen).node_tree.nodes["Image Texture"].image


def _image_node_state(material):
    image_node = material.node_tree.nodes["Image Texture"]
    return (
        image_node.image,
        image_node.interpolation,
        image_node.projection,
        image_node.projection_blend,
        image_node.extension,
    )


def _screen_for_node(node_id):
    for screen in bpy.data.objects:
        if screen.get("screen_sync_node_id") == node_id:
            return screen
    return None


def _assert_close(actual, expected):
    if abs(actual - expected) > 0.00001:
        raise AssertionError(f"Expected {expected}, received {actual}")


def _assert_raises(action, error_type, message):
    try:
        action()
    except error_type as error:
        if message not in str(error):
            raise AssertionError(
                f"Expected error containing {message!r}, received {error!r}"
            ) from error
    else:
        raise AssertionError(f"Expected {error_type.__name__} containing {message!r}")


def _inventory():
    return {
        "objects": {datablock.as_pointer() for datablock in bpy.data.objects},
        "meshes": {datablock.as_pointer() for datablock in bpy.data.meshes},
        "materials": {datablock.as_pointer() for datablock in bpy.data.materials},
        "images": {datablock.as_pointer() for datablock in bpy.data.images},
    }


def _resource_inventory():
    return {
        "objects": {datablock.as_pointer() for datablock in bpy.data.objects},
        "meshes": {datablock.as_pointer() for datablock in bpy.data.meshes},
        "materials": {datablock.as_pointer() for datablock in bpy.data.materials},
        "node_groups": {datablock.as_pointer() for datablock in bpy.data.node_groups},
        "images": {datablock.as_pointer() for datablock in bpy.data.images},
        "collections": {datablock.as_pointer() for datablock in bpy.data.collections},
    }


def _assert_blank_start_initializes_template():
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    import figma_screen_sync as addon

    addon.register()
    try:
        missing_layout = _PanelLayout()
        addon.SCREEN_SYNC_PT_main.draw(
            SimpleNamespace(layout=missing_layout),
            bpy.context,
        )
        if addon.SCREEN_SYNC_OT_restore_template.poll(bpy.context):
            raise AssertionError("Restore was available with no template source")
        if ("operator", "screen_sync.restore_template") in missing_layout.operations:
            raise AssertionError("Panel showed restore with no template source")

        start_result = bpy.ops.screen_sync.start_bridge()
        if start_result != {"FINISHED"}:
            raise AssertionError(
                f"Blank-file start did not finish: {start_result}"
            )
        if bpy.data.objects.get(SOURCE_OBJECT_NAME) is None:
            raise AssertionError("Blank-file start did not initialize the template")
        if addon.SCREEN_SYNC_OT_restore_template.poll(bpy.context):
            raise AssertionError("Restore was available for a valid template")

        stop_result = bpy.ops.screen_sync.stop_bridge()
        if stop_result != {"FINISHED"}:
            raise AssertionError(f"Blank-file stop did not finish: {stop_result}")
        if addon.is_bridge_running():
            raise AssertionError("Blank-file stop did not stop the bridge")

        bpy.ops.wm.read_factory_settings(use_empty=True)
        import_result = bpy.ops.screen_sync.import_image(filepath=str(IMAGE_FIXTURE))
        if import_result != {"FINISHED"}:
            raise AssertionError(
                f"Blank-file import did not finish: {import_result}"
            )
        source_object = bpy.data.objects.get(SOURCE_OBJECT_NAME)
        imported_screen = bpy.context.view_layer.objects.active
        resource_collection = bpy.data.collections.get(RESOURCE_COLLECTION_NAME)
        if source_object is None or resource_collection is None:
            raise AssertionError("Blank-file import did not initialize the template")
        if resource_collection.objects.get(SOURCE_OBJECT_NAME) is not source_object:
            raise AssertionError("Blank-file import misplaced the template source")
        if imported_screen is None or imported_screen is source_object:
            raise AssertionError("Blank-file import did not create a generated screen")
        if resource_collection.objects.get(imported_screen.name) is imported_screen:
            raise AssertionError(
                "Blank-file import placed the generated screen with template resources"
            )
        if not imported_screen.users_collection:
            raise AssertionError("Blank-file import did not place the generated screen")

        source_modifier = source_object.modifiers["ScreenCreation"]
        source_node_group = source_modifier.node_group
        source_modifier.node_group = None
        try:
            scene = bpy.context.scene
            scene.screen_sync_connection_status = "Disconnected"
            scene.screen_sync_last_message = "Template source is incompatible"
            if not addon.SCREEN_SYNC_OT_restore_template.poll(bpy.context):
                raise AssertionError("Restore was unavailable for an incompatible template")

            incompatible_layout = _PanelLayout()
            addon.SCREEN_SYNC_PT_main.draw(
                SimpleNamespace(layout=incompatible_layout),
                bpy.context,
            )
            restore_operation = ("operator", "screen_sync.restore_template")
            if restore_operation not in incompatible_layout.operations:
                raise AssertionError("Panel did not show restore for incompatible template")
            if incompatible_layout.operations.index(restore_operation) < (
                incompatible_layout.operations.index(
                    ("label", "Template source is incompatible")
                )
            ):
                raise AssertionError("Panel showed restore before the template error")

            scene.screen_sync_connection_status = "Waiting for Figma"
            connected_layout = _PanelLayout()
            addon.SCREEN_SYNC_PT_main.draw(
                SimpleNamespace(layout=connected_layout),
                bpy.context,
            )
            if restore_operation in connected_layout.operations:
                raise AssertionError("Panel showed restore while connected")
        finally:
            source_modifier.node_group = source_node_group
    finally:
        addon.unregister()


def _assert_blank_import_initializes_template():
    import figma_screen_sync as addon
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon.register()
    try:
        if bpy.data.objects.get(SOURCE_OBJECT_NAME) is not None:
            raise AssertionError("Blank-file fixture already has a template source")

        import_result = bpy.ops.screen_sync.import_image(filepath=str(IMAGE_FIXTURE))
        if import_result != {"FINISHED"}:
            raise AssertionError(
                f"Blank-file image import did not finish: {import_result}"
            )
        source_object = bpy.data.objects.get(SOURCE_OBJECT_NAME)
        imported_screen = bpy.context.view_layer.objects.active
        resource_collection = bpy.data.collections.get(RESOURCE_COLLECTION_NAME)
        if source_object is None or resource_collection is None:
            raise AssertionError("Blank-file image import did not initialize resources")
        if (
            imported_screen is None
            or imported_screen is source_object
            or imported_screen.get("screen_sync_source_kind") != "local"
        ):
            raise AssertionError("Blank-file image import did not create a local screen")
        if resource_collection.objects.get(imported_screen.name) is imported_screen:
            raise AssertionError("Generated screen was placed in template resources")
    finally:
        addon.unregister()


def _assert_figma_textures_persist_beside_saved_blend():
    from figma_screen_sync.screen_service import (
        ScreenSyncError,
        create_or_update_screen,
    )
    from figma_screen_sync.template_resources import ensure_template_resources

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ensure_template_resources()
    _assert_raises(
        lambda: create_or_update_screen(_payload("persist-unsaved", "Unsaved")),
        ScreenSyncError,
        "Save the Blender file before sending from Figma",
    )
    if _screen_for_node("persist-unsaved") is not None:
        raise AssertionError("Unsaved Figma send created a screen")

    with tempfile.TemporaryDirectory(prefix="screen-sync-persistence-") as directory:
        test_directory = Path(directory)
        project_path = test_directory / "Project.blend"
        bpy.ops.wm.save_as_mainfile(
            filepath=str(project_path),
            check_existing=False,
        )

        screen = create_or_update_screen(
            _payload("persist-1", "Hero / Screen")
        )
        image = _image(screen)
        persisted_path = Path(bpy.path.abspath(image.filepath)).resolve()
        if persisted_path.parent != (test_directory / "ScreenSync").resolve():
            raise AssertionError(
                "Figma texture was not stored beside the blend file"
            )
        if (
            not persisted_path.is_file()
            or persisted_path.read_bytes() != IMAGE_FIXTURE.read_bytes()
        ):
            raise AssertionError("Persisted Figma texture bytes are incorrect")
        if image.packed_file is None:
            raise AssertionError("Persisted Figma image is not packed")

        first_path = persisted_path
        updated = create_or_update_screen(
            _payload("persist-1", "Renamed Hero", 640, 360)
        )
        if updated is not screen:
            raise AssertionError("Resend did not update the existing screen")
        if Path(bpy.path.abspath(_image(updated).filepath)).resolve() != first_path:
            raise AssertionError(
                "Resend changed the identity-stable texture path"
            )
        if first_path.read_bytes() != IMAGE_FIXTURE.read_bytes():
            raise AssertionError("Resend did not replace the persisted PNG")

        bpy.ops.wm.save_as_mainfile(
            filepath=str(project_path),
            check_existing=False,
        )
        bpy.ops.wm.open_mainfile(filepath=str(project_path))
        reopened = _screen_for_node("persist-1")
        if reopened is None or _image(reopened).packed_file is None:
            raise AssertionError("Reopened Figma texture is not packed")


def _texture_transaction_temporary_paths(destination):
    if not destination.parent.is_dir():
        return ()
    return tuple(
        sorted(
            path.name
            for path in destination.parent.iterdir()
            if path.name.startswith(f".{destination.stem}-")
        )
    )


def _assert_fresh_create_texture_file_rollback():
    import figma_screen_sync.screen_service as screen_service
    from figma_screen_sync.screen_service import create_or_update_screen
    from figma_screen_sync.template_resources import ensure_template_resources
    from figma_screen_sync.texture_storage import texture_path

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ensure_template_resources()
    with tempfile.TemporaryDirectory(
        prefix="screen-sync-file-transaction-"
    ) as directory:
        project_path = Path(directory) / "Project.blend"
        bpy.ops.wm.save_as_mainfile(
            filepath=str(project_path),
            check_existing=False,
        )

        fresh_payload = _payload("file-tx:fresh", "File Transaction Fresh")
        fresh_path = texture_path(
            bpy.data.filepath,
            fresh_payload.source,
        )
        original_activate = screen_service._activate
        fresh_replacement_observed = {"value": False}

        def fail_fresh_create(_screen):
            fresh_replacement_observed["value"] = (
                fresh_path.is_file()
                and fresh_path.read_bytes() == fresh_payload.image_bytes
            )
            raise RuntimeError("controlled fresh create after PNG replacement")

        screen_service._activate = fail_fresh_create
        try:
            _assert_raises(
                lambda: create_or_update_screen(fresh_payload),
                RuntimeError,
                "controlled fresh create after PNG replacement",
            )
        finally:
            screen_service._activate = original_activate
        if not fresh_replacement_observed["value"]:
            raise AssertionError(
                "Fresh create failure did not occur after PNG replacement"
            )
        if fresh_path.exists():
            raise AssertionError("Fresh create failure retained the project PNG")
        if _texture_transaction_temporary_paths(fresh_path):
            raise AssertionError(
                "Fresh create failure retained PNG transaction files"
            )
        if _screen_for_node("file-tx:fresh") is not None:
            raise AssertionError("Fresh create failure retained a Figma screen")


def _assert_existing_update_texture_file_rollback():
    import figma_screen_sync.screen_service as screen_service
    from figma_screen_sync.screen_service import create_or_update_screen
    from figma_screen_sync.template_resources import ensure_template_resources
    from figma_screen_sync.texture_storage import texture_path

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ensure_template_resources()
    with tempfile.TemporaryDirectory(
        prefix="screen-sync-file-transaction-"
    ) as directory:
        project_path = Path(directory) / "Project.blend"
        bpy.ops.wm.save_as_mainfile(
            filepath=str(project_path),
            check_existing=False,
        )
        original_payload = _payload(
            "file-tx:update",
            "File Transaction Existing",
        )
        existing_screen = create_or_update_screen(original_payload)
        existing_path = texture_path(
            bpy.data.filepath,
            original_payload.source,
        )
        old_bytes = b"preexisting-project-png-bytes"
        existing_path.write_bytes(old_bytes)
        existing_state = _generated_device_state(existing_screen)
        update_payload = _payload(
            "file-tx:update",
            "File Transaction Existing Updated",
            width_px=640,
            height_px=360,
        )
        original_activate = screen_service._activate
        update_replacement_observed = {"value": False}

        def fail_existing_update(_screen):
            update_replacement_observed["value"] = (
                existing_path.read_bytes() == update_payload.image_bytes
            )
            raise RuntimeError("controlled existing update after PNG replacement")

        screen_service._activate = fail_existing_update
        try:
            _assert_raises(
                lambda: create_or_update_screen(update_payload),
                RuntimeError,
                "controlled existing update after PNG replacement",
            )
        finally:
            screen_service._activate = original_activate
        if not update_replacement_observed["value"]:
            raise AssertionError(
                "Existing update failure did not occur after PNG replacement"
            )
        if existing_path.read_bytes() != old_bytes:
            raise AssertionError(
                "Existing update failure did not restore exact project PNG bytes"
            )
        if _texture_transaction_temporary_paths(existing_path):
            raise AssertionError(
                "Existing update failure retained PNG transaction files"
            )
        if _generated_device_state(existing_screen) != existing_state:
            raise AssertionError(
                "Existing update file rollback changed the Blender device"
            )


def _assert_v01c_texture_file_rollback():
    import figma_screen_sync.screen_service as screen_service
    from figma_screen_sync.screen_service import (
        ScreenSyncError,
        create_or_update_screen,
    )
    from figma_screen_sync.template_resources import restore_bundled_template
    from figma_screen_sync.texture_storage import texture_path

    fixture_path = _v01c_fixture_path()
    fixture_mtime_ns = fixture_path.stat().st_mtime_ns
    bpy.ops.wm.open_mainfile(filepath=str(fixture_path), load_ui=False)
    legacy_device = _create_v01c_generated_figma_device(
        "file-tx:v01c",
        "File Transaction Legacy",
    )
    with tempfile.TemporaryDirectory(
        prefix="screen-sync-v01c-file-transaction-"
    ) as directory:
        project_path = Path(directory) / "V01cFileTransaction.blend"
        bpy.ops.wm.save_as_mainfile(
            filepath=str(project_path),
            check_existing=False,
        )
        restore_bundled_template()

        payload = _payload(
            "file-tx:v01c",
            "File Transaction Legacy Updated",
        )
        destination = texture_path(bpy.data.filepath, payload.source)
        destination.parent.mkdir(exist_ok=True)
        old_bytes = b"preexisting-v01c-project-png-bytes"
        destination.write_bytes(old_bytes)
        legacy_state = _generated_device_state(legacy_device)
        replacement_observed = {"value": False}
        original_write = screen_service._write_migration_material_input

        def fail_migration_after_replacement(modifier, socket_id, material):
            original_write(modifier, socket_id, material)
            if socket_id == "Socket_15":
                replacement_observed["value"] = (
                    destination.read_bytes() == payload.image_bytes
                )
                raise RuntimeError(
                    "controlled v01c migration after PNG replacement"
                )

        screen_service._write_migration_material_input = (
            fail_migration_after_replacement
        )
        try:
            _assert_raises(
                lambda: create_or_update_screen(payload),
                ScreenSyncError,
                "Delete the incompatible Screen Sync device, then resend it "
                "from Figma.",
            )
        finally:
            screen_service._write_migration_material_input = original_write
        if not replacement_observed["value"]:
            raise AssertionError(
                "v01c migration failure did not occur after PNG replacement"
            )
        if destination.read_bytes() != old_bytes:
            raise AssertionError(
                "v01c migration failure did not restore exact project PNG bytes"
            )
        if _texture_transaction_temporary_paths(destination):
            raise AssertionError(
                "v01c migration failure retained PNG transaction files"
            )
        if _generated_device_state(legacy_device) != legacy_state:
            raise AssertionError(
                "v01c file rollback changed the legacy Blender device"
            )
    if fixture_path.stat().st_mtime_ns != fixture_mtime_ns:
        raise AssertionError(
            "v01c file transaction scenario modified the fixture"
        )


def _assert_superseded_image_cleanup_is_best_effort():
    import figma_screen_sync.screen_service as screen_service
    from figma_screen_sync.screen_service import create_or_update_screen
    from figma_screen_sync.template_resources import ensure_template_resources
    from figma_screen_sync.texture_storage import texture_path

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ensure_template_resources()
    with tempfile.TemporaryDirectory(
        prefix="screen-sync-cleanup-transaction-"
    ) as directory:
        project_path = Path(directory) / "Project.blend"
        bpy.ops.wm.save_as_mainfile(
            filepath=str(project_path),
            check_existing=False,
        )
        original_payload = _payload(
            "cleanup-tx:update",
            "Cleanup Transaction Existing",
        )
        screen = create_or_update_screen(original_payload)
        old_image = _image(screen)
        update_payload = _payload(
            "cleanup-tx:update",
            "Cleanup Transaction Updated",
            width_px=640,
            height_px=360,
        )
        destination = texture_path(bpy.data.filepath, update_payload.source)
        original_remove_image = screen_service._remove_image
        cleanup_observed = {"value": False}

        def fail_superseded_image_cleanup(image):
            if image is old_image:
                cleanup_observed["value"] = True
                raise RuntimeError("controlled superseded image cleanup failure")
            return original_remove_image(image)

        screen_service._remove_image = fail_superseded_image_cleanup
        try:
            updated = create_or_update_screen(update_payload)
        finally:
            screen_service._remove_image = original_remove_image
        if not cleanup_observed["value"]:
            raise AssertionError("Superseded image cleanup failure was not injected")
        if updated is not screen:
            raise AssertionError("Cleanup failure changed the updated screen identity")
        if destination.read_bytes() != update_payload.image_bytes:
            raise AssertionError("Cleanup failure rolled back a committed project PNG")
        if _image(screen) is old_image:
            raise AssertionError("Cleanup failure restored the superseded image")
        if _texture_transaction_temporary_paths(destination):
            raise AssertionError("Cleanup failure retained PNG transaction files")


def _assert_superseded_image_predicate_is_best_effort():
    import figma_screen_sync.screen_service as screen_service
    from figma_screen_sync.screen_service import create_or_update_screen
    from figma_screen_sync.template_resources import ensure_template_resources
    from figma_screen_sync.texture_storage import texture_path

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ensure_template_resources()
    with tempfile.TemporaryDirectory(
        prefix="screen-sync-cleanup-predicate-"
    ) as directory:
        project_path = Path(directory) / "Project.blend"
        bpy.ops.wm.save_as_mainfile(
            filepath=str(project_path),
            check_existing=False,
        )
        original_payload = _payload(
            "cleanup-predicate:update",
            "Cleanup Predicate Existing",
        )
        screen = create_or_update_screen(original_payload)
        update_payload = _payload(
            "cleanup-predicate:update",
            "Cleanup Predicate Updated",
            width_px=640,
            height_px=360,
        )
        destination = texture_path(bpy.data.filepath, update_payload.source)
        original_predicate = screen_service._superseded_image_is_removable
        predicate_observed = {"value": False}

        def fail_cleanup_predicate(_old_image, _new_image):
            predicate_observed["value"] = True
            raise RuntimeError("controlled superseded image predicate failure")

        screen_service._superseded_image_is_removable = fail_cleanup_predicate
        try:
            updated = create_or_update_screen(update_payload)
        finally:
            screen_service._superseded_image_is_removable = original_predicate
        if not predicate_observed["value"]:
            raise AssertionError("Superseded image predicate failure was not injected")
        if updated is not screen:
            raise AssertionError("Predicate failure changed the updated screen identity")
        if destination.read_bytes() != update_payload.image_bytes:
            raise AssertionError("Predicate failure rolled back a committed project PNG")
        if _texture_transaction_temporary_paths(destination):
            raise AssertionError("Predicate failure retained PNG transaction files")


def _assert_rollback_runs_when_new_image_cleanup_fails():
    import figma_screen_sync.screen_service as screen_service
    from figma_screen_sync.screen_service import create_or_update_screen
    from figma_screen_sync.template_resources import ensure_template_resources
    from figma_screen_sync.texture_storage import texture_path

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ensure_template_resources()
    with tempfile.TemporaryDirectory(
        prefix="screen-sync-cleanup-transaction-"
    ) as directory:
        project_path = Path(directory) / "Project.blend"
        bpy.ops.wm.save_as_mainfile(
            filepath=str(project_path),
            check_existing=False,
        )
        original_payload = _payload(
            "cleanup-tx:rollback",
            "Cleanup Rollback Existing",
        )
        screen = create_or_update_screen(original_payload)
        destination = texture_path(bpy.data.filepath, original_payload.source)
        old_bytes = b"cleanup-rollback-original-bytes"
        destination.write_bytes(old_bytes)
        previous_state = _generated_device_state(screen)
        update_payload = _payload(
            "cleanup-tx:rollback",
            "Cleanup Rollback Updated",
            width_px=640,
            height_px=360,
        )
        original_activate = screen_service._activate
        original_remove_image = screen_service._remove_image
        new_image = {"value": None}

        def fail_update(screen_object):
            new_image["value"] = _image(screen_object)
            raise RuntimeError("controlled update failure before rollback")

        def fail_new_image_cleanup(image):
            if image is new_image["value"]:
                raise RuntimeError("controlled new image cleanup failure")
            return original_remove_image(image)

        screen_service._activate = fail_update
        screen_service._remove_image = fail_new_image_cleanup
        try:
            _assert_raises(
                lambda: create_or_update_screen(update_payload),
                RuntimeError,
                "controlled update failure before rollback",
            )
        finally:
            screen_service._activate = original_activate
            screen_service._remove_image = original_remove_image
        if new_image["value"] is None:
            raise AssertionError("New image cleanup failure was not injected")
        if destination.read_bytes() != old_bytes:
            raise AssertionError(
                "New image cleanup failure prevented project PNG rollback"
            )
        if _generated_device_state(screen) != previous_state:
            raise AssertionError(
                "New image cleanup failure prevented Blender device rollback"
            )
        if _texture_transaction_temporary_paths(destination):
            raise AssertionError(
                "New image cleanup failure retained PNG transaction files"
            )


def _assert_generated_screen_visible(screen):
    if screen.hide_viewport or screen.hide_render:
        raise AssertionError("Generated screen inherited template hide flags")
    for view_layer in bpy.context.scene.view_layers:
        if screen.name in view_layer.objects and not screen.visible_get(
            view_layer=view_layer
        ):
            raise AssertionError(f"Generated screen is hidden in {view_layer.name}")


def _assert_generated_screen_visibility():
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
    )
    from figma_screen_sync.operators import place_generated_screen_in_active_scene
    from figma_screen_sync.screen_service import create_or_update_screen
    from figma_screen_sync.template_resources import ensure_template_resources

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ensure_template_resources()

    with tempfile.TemporaryDirectory(prefix="screen-sync-visibility-") as directory:
        project_path = Path(directory) / "Project.blend"
        bpy.ops.wm.save_as_mainfile(
            filepath=str(project_path),
            check_existing=False,
        )
        screen = create_or_update_screen(
            _payload("visible-1", "Visible Screen")
        )
        place_generated_screen_in_active_scene(screen, bpy.context.scene)
        _assert_generated_screen_visible(screen)

        screen.hide_viewport = True
        screen.hide_render = True
        screen.hide_set(True, view_layer=bpy.context.view_layer)
        updated = create_or_update_screen(
            _payload("visible-1", "Visible Screen Updated")
        )
        place_generated_screen_in_active_scene(updated, bpy.context.scene)
        _assert_generated_screen_visible(updated)

        source = bpy.data.objects[SOURCE_OBJECT_NAME]
        if not source.hide_viewport or not source.hide_render:
            raise AssertionError(
                "Visibility normalization exposed the template source"
            )
        if (
            bpy.context.view_layer.objects.active is not updated
            or not updated.select_get()
        ):
            raise AssertionError(
                "Updated generated screen is not active and selected"
            )
        resource_collection = bpy.data.collections[RESOURCE_COLLECTION_NAME]
        if resource_collection.objects.get(updated.name) is updated:
            raise AssertionError(
                "Generated screen remains in template resources"
            )


def _assert_template_resource_blank_initialization():
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        RESOURCE_LIBRARY_FILENAME,
        SOURCE_OBJECT_NAME,
        TEMPLATE_VERSION,
    )
    from figma_screen_sync.screen_service import ScreenSyncError, validate_source_contract

    bpy.ops.wm.read_factory_settings(use_empty=True)
    _assert_raises(
        validate_source_contract,
        ScreenSyncError,
        SOURCE_OBJECT_NAME,
    )
    inventory_before = _resource_inventory()

    from figma_screen_sync.template_resources import (
        ensure_template_resources,
        resource_library_path,
    )

    expected_library_path = (
        ADDON_ROOT
        / "figma_screen_sync"
        / "resources"
        / RESOURCE_LIBRARY_FILENAME
    ).resolve()
    if resource_library_path() != expected_library_path:
        raise AssertionError("Template resource service returned the wrong library path")
    if not resource_library_path().is_file():
        raise AssertionError("Bundled template library does not exist")

    contract = ensure_template_resources()
    source_object = bpy.data.objects.get(SOURCE_OBJECT_NAME)
    resource_collection = bpy.data.collections.get(RESOURCE_COLLECTION_NAME)
    if contract.source_object is not source_object:
        raise AssertionError("Initialization returned the wrong source object")
    if resource_collection is None:
        raise AssertionError("Initialization did not append the resource collection")
    if bpy.context.scene.collection.children.get(RESOURCE_COLLECTION_NAME) is not resource_collection:
        raise AssertionError("Resource collection is not linked to the active scene")
    if resource_collection.objects.get(SOURCE_OBJECT_NAME) is not source_object:
        raise AssertionError("Template object is not in the resource collection")
    layer_collection = bpy.context.view_layer.layer_collection.children.get(
        RESOURCE_COLLECTION_NAME
    )
    if (
        resource_collection.hide_viewport
        or resource_collection.hide_render
        or layer_collection is None
        or layer_collection.exclude
        or layer_collection.hide_viewport
    ):
        raise AssertionError("Resource collection is hidden in the Outliner")
    if not source_object.hide_viewport or not source_object.hide_render:
        raise AssertionError("Template object must be hidden in viewport and render")
    if source_object.get("screen_sync_template_version") != TEMPLATE_VERSION:
        raise AssertionError("Template object has the wrong version metadata")
    if resource_collection.get("screen_sync_template_version") != TEMPLATE_VERSION:
        raise AssertionError("Resource collection has the wrong version metadata")

    inventory_after_first = _resource_inventory()
    for inventory_name, pointers_before in inventory_before.items():
        datablocks = getattr(bpy.data, inventory_name)
        appended = [
            datablock
            for datablock in datablocks
            if datablock.as_pointer() not in pointers_before
        ]
        if any(datablock.library is not None for datablock in appended):
            raise AssertionError(
                f"Initialization left linked {inventory_name} datablocks"
            )

    repeated_contract = ensure_template_resources()
    if repeated_contract.source_object is not source_object:
        raise AssertionError("Repeated initialization replaced the template object")
    if _resource_inventory() != inventory_after_first:
        raise AssertionError("Repeated initialization changed datablock inventories")


def _bundled_resource_names(library_path):
    with bpy.data.libraries.load(str(library_path), link=False) as (data_from, _data_to):
        return {
            inventory_name: tuple(getattr(data_from, inventory_name))
            for inventory_name in (
                "objects",
                "meshes",
                "materials",
                "node_groups",
                "images",
                "collections",
            )
        }


def _exact_datablocks(inventory_name, canonical_name, local=None):
    matches = [
        datablock
        for datablock in getattr(bpy.data, inventory_name)
        if datablock.name == canonical_name
    ]
    if local is None:
        return matches
    return [
        datablock
        for datablock in matches
        if (datablock.library is None and datablock.is_editable) is local
    ]


def _local_exact_datablock(inventory_name, canonical_name):
    matches = _exact_datablocks(inventory_name, canonical_name, local=True)
    if len(matches) != 1:
        raise AssertionError(
            f"Expected one local exact {inventory_name} {canonical_name!r}, "
            f"received {len(matches)}"
        )
    return matches[0]


def _link_bundled_resource_library(library_path):
    from figma_screen_sync.constants import RESOURCE_COLLECTION_NAME

    with bpy.data.libraries.load(str(library_path), link=True) as (
        data_from,
        data_to,
    ):
        if RESOURCE_COLLECTION_NAME not in data_from.collections:
            raise AssertionError("Bundled library is missing its resource collection")
        data_to.collections = [RESOURCE_COLLECTION_NAME]
    linked_collection = data_to.collections[0]
    if linked_collection is None or linked_collection.library is None:
        raise AssertionError("Linked resource fixture did not remain linked")
    return linked_collection


def _layer_collection_paths(layer_collection, target_collection, path=()):
    current_path = (*path, layer_collection)
    matches = (
        [current_path]
        if layer_collection.collection is target_collection
        else []
    )
    for child in layer_collection.children:
        matches.extend(
            _layer_collection_paths(child, target_collection, current_path)
        )
    return matches


def _assert_local_canonical_graph(contract, resource_names):
    from figma_screen_sync.constants import (
        GEOMETRY_GROUP_NAME,
        RESOURCE_COLLECTION_NAME,
        SOURCE_MATERIAL_NAME,
        SOURCE_OBJECT_NAME,
    )

    for inventory_name, canonical_names in resource_names.items():
        for canonical_name in canonical_names:
            _local_exact_datablock(inventory_name, canonical_name)
    if contract.source_object is not _local_exact_datablock(
        "objects",
        SOURCE_OBJECT_NAME,
    ):
        raise AssertionError("Source contract did not select the local exact object")
    if contract.source_material is not _local_exact_datablock(
        "materials",
        SOURCE_MATERIAL_NAME,
    ):
        raise AssertionError("Source contract did not select the local exact material")
    if contract.modifier.node_group is not _local_exact_datablock(
        "node_groups",
        GEOMETRY_GROUP_NAME,
    ):
        raise AssertionError("Source contract did not select the local exact node group")
    resource_collection = _local_exact_datablock(
        "collections",
        RESOURCE_COLLECTION_NAME,
    )
    if resource_collection.objects.get(SOURCE_OBJECT_NAME) is not contract.source_object:
        raise AssertionError("Local source is not in the local resource collection")


def _assert_linked_only_resources_append_local_graph():
    from figma_screen_sync.constants import RESOURCE_COLLECTION_NAME
    from figma_screen_sync.screen_service import validate_source_contract
    from figma_screen_sync.template_resources import (
        ensure_template_resources,
        resource_library_path,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    resource_names = _bundled_resource_names(resource_library_path())
    linked_collection = _link_bundled_resource_library(resource_library_path())
    linked_inventory = {
        inventory_name: {
            datablock.as_pointer(): datablock.name
            for datablock in getattr(bpy.data, inventory_name)
            if datablock.library is not None
        }
        for inventory_name in resource_names
    }

    contract = ensure_template_resources()

    if contract.source_object.library is not None or not contract.source_object.is_editable:
        raise AssertionError("Linked-only ensure returned a linked source")
    _assert_local_canonical_graph(contract, resource_names)
    if validate_source_contract().source_object is not contract.source_object:
        raise AssertionError("Source validation did not deterministically prefer local")
    local_collection = _local_exact_datablock(
        "collections",
        RESOURCE_COLLECTION_NAME,
    )
    if (
        bpy.context.scene.collection.children.get(RESOURCE_COLLECTION_NAME)
        is not local_collection
    ):
        raise AssertionError("Local resource collection is not linked to the scene")
    if linked_collection.name != RESOURCE_COLLECTION_NAME:
        raise AssertionError("Linked exact collection was renamed")
    for inventory_name, pointer_names in linked_inventory.items():
        current = {
            datablock.as_pointer(): datablock.name
            for datablock in getattr(bpy.data, inventory_name)
            if datablock.library is not None
        }
        if current != pointer_names:
            raise AssertionError(
                f"Local append mutated linked {inventory_name} fixtures"
            )


def _assert_valid_fast_path_repairs_collection_visibility():
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        TEMPLATE_VERSION,
    )
    from figma_screen_sync.template_resources import (
        ensure_template_resources,
        resource_library_path,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    resource_names = _bundled_resource_names(resource_library_path())
    contract = ensure_template_resources()
    source_object = contract.source_object
    resource_collection = _local_exact_datablock(
        "collections",
        RESOURCE_COLLECTION_NAME,
    )
    source_object["screen_sync_test_customization"] = "preserve-fast-path"
    source_object["screen_sync_template_version"] = "custom-stale-version"
    resource_collection.pop("screen_sync_template_version", None)
    resource_collection.hide_viewport = True
    resource_collection.hide_render = True

    scene = bpy.context.scene
    secondary_view_layer = scene.view_layers.new("Task 2 Secondary View Layer")
    parent_collection = bpy.data.collections.new("Task 2 Hidden Parent")
    other_collection = bpy.data.collections.new("Task 2 Other Source Link")
    scene.collection.children.link(parent_collection)
    scene.collection.children.link(other_collection)
    parent_collection.children.link(resource_collection)
    scene.collection.children.unlink(resource_collection)
    other_collection.objects.link(source_object)
    resource_collection.objects.unlink(source_object)

    for view_layer in (bpy.context.view_layer, secondary_view_layer):
        paths = _layer_collection_paths(
            view_layer.layer_collection,
            resource_collection,
        )
        if len(paths) != 1:
            raise AssertionError("Fast-path fixture has the wrong layer collection count")
        for layer_collection in reversed(paths[0][1:]):
            layer_collection.hide_viewport = True
            layer_collection.exclude = True

    inventory_before = _resource_inventory()
    source_data = source_object.data
    source_material = contract.source_material
    source_node_group = contract.modifier.node_group

    repeated_contract = ensure_template_resources()

    if repeated_contract.source_object is not source_object:
        raise AssertionError("Fast path replaced the valid customized source")
    if source_object.data is not source_data:
        raise AssertionError("Fast path replaced the customized source mesh")
    if repeated_contract.source_material is not source_material:
        raise AssertionError("Fast path replaced the customized source material")
    if repeated_contract.modifier.node_group is not source_node_group:
        raise AssertionError("Fast path replaced the customized node group")
    if source_object.get("screen_sync_test_customization") != "preserve-fast-path":
        raise AssertionError("Fast path lost customized source data")
    if (
        source_object.get("screen_sync_template_version")
        != "custom-stale-version"
    ):
        raise AssertionError("Fast path overwrote stale informational metadata")
    if (
        resource_collection.get("screen_sync_template_version")
        != TEMPLATE_VERSION
    ):
        raise AssertionError("Fast path did not fill missing collection metadata")
    if _resource_inventory() != inventory_before:
        raise AssertionError("Fast path changed datablock inventories")
    if resource_collection.hide_viewport or resource_collection.hide_render:
        raise AssertionError("Fast path did not clear collection hide flags")
    if (
        scene.collection.children.get(RESOURCE_COLLECTION_NAME)
        is not resource_collection
    ):
        raise AssertionError("Fast path did not relink the exact collection")
    if resource_collection.objects.get(source_object.name) is not source_object:
        raise AssertionError("Fast path did not relink source to resource collection")
    if other_collection.objects.get(source_object.name) is not source_object:
        raise AssertionError("Fast path removed another user collection link")
    for view_layer in scene.view_layers:
        paths = _layer_collection_paths(
            view_layer.layer_collection,
            resource_collection,
        )
        if not paths:
            raise AssertionError("Resource collection is absent from a view layer")
        if any(
            layer_collection.exclude or layer_collection.hide_viewport
            for path in paths
            for layer_collection in path
            if layer_collection.collection is resource_collection
        ):
            raise AssertionError("Resource layer collection remains hidden or excluded")
        if source_object.visible_get(view_layer=view_layer):
            raise AssertionError("Hidden template source became viewport-visible")
    _assert_local_canonical_graph(repeated_contract, resource_names)


def _assert_valid_fast_path_recreates_missing_collection():
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        TEMPLATE_VERSION,
    )
    from figma_screen_sync.template_resources import ensure_template_resources

    bpy.ops.wm.read_factory_settings(use_empty=True)
    contract = ensure_template_resources()
    source_object = contract.source_object
    resource_collection = _local_exact_datablock(
        "collections",
        RESOURCE_COLLECTION_NAME,
    )
    other_collection = bpy.data.collections.new("Task 2 Preserved Source Link")
    bpy.context.scene.collection.children.link(other_collection)
    other_collection.objects.link(source_object)
    bpy.data.collections.remove(resource_collection, do_unlink=True)
    source_object.pop("screen_sync_template_version", None)
    source_object["screen_sync_test_customization"] = "preserve-missing-collection"
    inventory_before = _resource_inventory()

    repeated_contract = ensure_template_resources()

    if repeated_contract.source_object is not source_object:
        raise AssertionError("Missing collection repair replaced the valid source")
    if source_object.get("screen_sync_test_customization") != (
        "preserve-missing-collection"
    ):
        raise AssertionError("Missing collection repair lost customization")
    if source_object.get("screen_sync_template_version") != TEMPLATE_VERSION:
        raise AssertionError("Missing collection repair did not fill source metadata")
    repaired_collection = _local_exact_datablock(
        "collections",
        RESOURCE_COLLECTION_NAME,
    )
    if repaired_collection.objects.get(source_object.name) is not source_object:
        raise AssertionError("Missing collection repair did not link source")
    if other_collection.objects.get(source_object.name) is not source_object:
        raise AssertionError("Missing collection repair removed another source link")
    inventory_after = _resource_inventory()
    for inventory_name in inventory_before:
        expected_delta = 1 if inventory_name == "collections" else 0
        actual_delta = (
            len(inventory_after[inventory_name]) - len(inventory_before[inventory_name])
        )
        if actual_delta != expected_delta:
            raise AssertionError(
                f"Missing collection repair changed {inventory_name} by {actual_delta}"
            )


def _linked_exact_datablock(inventory_name, canonical_name):
    matches = [
        datablock
        for datablock in _exact_datablocks(
            inventory_name,
            canonical_name,
            local=False,
        )
        if datablock.library is not None
    ]
    if len(matches) != 1:
        raise AssertionError(
            f"Expected one linked exact {inventory_name} {canonical_name!r}, "
            f"received {len(matches)}"
        )
    return matches[0]


def _inject_linked_transitive_dependency(contract, dependency_kind):
    if dependency_kind == "nested-group":
        bevel_material = (
            contract.modifier.properties.inputs.Socket_14.value
        )
        wave_group_node = next(
            (
                node
                for node in bevel_material.node_tree.nodes
                if getattr(getattr(node, "node_tree", None), "name", None)
                == "wave glass"
                and node.node_tree.library is None
            ),
            None,
        )
        if wave_group_node is None:
            raise AssertionError("Fixture cannot find the local wave glass group")
        nested_group_node = next(
            (
                node
                for node in wave_group_node.node_tree.nodes
                if getattr(getattr(node, "node_tree", None), "name", None)
                == "COORD DETECT.064"
                and node.node_tree.library is None
            ),
            None,
        )
        if nested_group_node is None:
            raise AssertionError(
                "Fixture cannot find the recursively nested local group"
            )
        local_dependency = nested_group_node.node_tree
        linked_dependency = _linked_exact_datablock(
            "node_groups",
            "COORD DETECT.064",
        )
        nested_group_node.node_tree = linked_dependency
        return nested_group_node, "node_tree", local_dependency, linked_dependency
    if dependency_kind == "nested-image":
        crt_group_node = next(
            (
                node
                for node in contract.source_material.node_tree.nodes
                if getattr(getattr(node, "node_tree", None), "name", None)
                == "CRT/LCD Shader"
                and node.node_tree.library is None
            ),
            None,
        )
        if crt_group_node is None:
            raise AssertionError("Fixture cannot find the local CRT/LCD group")
        image_node = next(
            (
                node
                for node in crt_group_node.node_tree.nodes
                if getattr(getattr(node, "image", None), "name", None)
                == "pixel_LCD.png"
                and node.image.library is None
            ),
            None,
        )
        if image_node is None:
            raise AssertionError("Fixture cannot find the nested local image")
        local_dependency = image_node.image
        linked_dependency = _linked_exact_datablock(
            "images",
            "pixel_LCD.png",
        )
        image_node.image = linked_dependency
        return image_node, "image", local_dependency, linked_dependency
    raise AssertionError(f"Unknown transitive dependency: {dependency_kind}")


def _assert_fast_path_rejects_linked_transitive_dependency(
    dependency_kind,
):
    from figma_screen_sync.screen_service import ScreenSyncError
    from figma_screen_sync.template_resources import ensure_template_resources
    from figma_screen_sync.template_resources import resource_library_path

    bpy.ops.wm.read_factory_settings(use_empty=True)
    contract = ensure_template_resources()
    linked_collection = _link_bundled_resource_library(resource_library_path())
    linked_scene = bpy.data.scenes.new(
        f"Task 2 Fast Linked {dependency_kind}"
    )
    linked_scene.collection.children.link(linked_collection)
    owner, attribute_name, local_dependency, linked_dependency = (
        _inject_linked_transitive_dependency(contract, dependency_kind)
    )
    inventory_before = _resource_inventory()

    _assert_raises(
        ensure_template_resources,
        ScreenSyncError,
        "local editable graph",
    )

    if getattr(owner, attribute_name) is not linked_dependency:
        raise AssertionError(
            f"Fast-path refusal changed the linked {dependency_kind}"
        )
    if linked_dependency.library is None:
        raise AssertionError(
            f"Fast-path fixture lost linked {dependency_kind} locality"
        )
    local_matches = _exact_datablocks(
        "node_groups" if dependency_kind == "nested-group" else "images",
        local_dependency.name,
        local=True,
    )
    if local_matches != [local_dependency]:
        raise AssertionError(
            f"Fast-path fixture lacks the unused local {dependency_kind}"
        )
    if _resource_inventory() != inventory_before:
        raise AssertionError(
            f"Fast-path linked {dependency_kind} refusal changed inventories"
        )


def _assert_append_rejects_linked_transitive_dependency(
    dependency_kind,
):
    import figma_screen_sync.template_resources as template_resources
    from figma_screen_sync.constants import SOURCE_OBJECT_NAME
    from figma_screen_sync.screen_service import ScreenSyncError

    bpy.ops.wm.read_factory_settings(use_empty=True)
    linked_collection = _link_bundled_resource_library(
        template_resources.resource_library_path()
    )
    linked_scene = bpy.data.scenes.new(
        f"Task 2 Append Linked {dependency_kind}"
    )
    linked_scene.collection.children.link(linked_collection)
    inventory_before = _resource_inventory()
    linked_state_before = {
        inventory_name: {
            datablock.as_pointer(): datablock.name
            for datablock in getattr(bpy.data, inventory_name)
            if datablock.library is not None
        }
        for inventory_name in (
            "objects",
            "meshes",
            "materials",
            "node_groups",
            "images",
            "collections",
        )
    }
    original_configure = template_resources._configure_template
    injection_count = {"value": 0}

    def configure_with_linked_dependency(resource_collection):
        original_configure(resource_collection)
        contract = template_resources.validate_source_contract()
        _inject_linked_transitive_dependency(contract, dependency_kind)
        injection_count["value"] += 1

    template_resources._configure_template = (
        configure_with_linked_dependency
    )
    try:
        _assert_raises(
            template_resources.ensure_template_resources,
            ScreenSyncError,
            "local editable graph",
        )
    finally:
        template_resources._configure_template = original_configure

    if injection_count["value"] != 1:
        raise AssertionError(
            f"Append did not inject one linked {dependency_kind}"
        )
    if _resource_inventory() != inventory_before:
        raise AssertionError(
            f"Append linked {dependency_kind} failure changed inventories"
        )
    if template_resources._local_exact_datablock(
        "objects",
        SOURCE_OBJECT_NAME,
    ) is not None:
        raise AssertionError(
            f"Append linked {dependency_kind} failure left a local source"
        )
    for inventory_name, expected in linked_state_before.items():
        current = {
            datablock.as_pointer(): datablock.name
            for datablock in getattr(bpy.data, inventory_name)
            if datablock.library is not None
        }
        if current != expected:
            raise AssertionError(
                f"Append failure changed linked {inventory_name}"
            )


def _assert_unrelated_backup_graph_does_not_invalidate_source():
    from figma_screen_sync.constants import RESOURCE_COLLECTION_NAME
    from figma_screen_sync.template_resources import (
        ensure_template_resources,
        resource_library_path,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    contract = ensure_template_resources()
    resource_collection = _local_exact_datablock(
        "collections",
        RESOURCE_COLLECTION_NAME,
    )
    linked_collection = _link_bundled_resource_library(
        resource_library_path()
    )
    linked_scene = bpy.data.scenes.new("Task 2 Unrelated Linked Backup")
    linked_scene.collection.children.link(linked_collection)
    linked_image = _linked_exact_datablock("images", "pixel_LCD.png")

    backup_mesh = bpy.data.meshes.new("Task 2 Unrelated Backup Mesh")
    backup_material = bpy.data.materials.new(
        "Task 2 Unrelated Backup Material"
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        backup_material.use_nodes = True
    backup_image_node = backup_material.node_tree.nodes.new(
        "ShaderNodeTexImage"
    )
    backup_image_node.image = linked_image
    backup_mesh.materials.append(backup_material)
    backup_object = bpy.data.objects.new(
        "Task 2 Unrelated Backup Object",
        backup_mesh,
    )
    resource_collection.objects.link(backup_object)
    inventory_before = _resource_inventory()

    repeated_contract = ensure_template_resources()

    if repeated_contract.source_object is not contract.source_object:
        raise AssertionError("Unrelated backup graph replaced the valid source")
    if backup_image_node.image is not linked_image:
        raise AssertionError("Unrelated backup graph was mutated")
    if _resource_inventory() != inventory_before:
        raise AssertionError("Unrelated backup graph changed inventories")


def _assert_noncanonical_local_graph_preserved():
    from figma_screen_sync.template_resources import ensure_template_resources

    bpy.ops.wm.read_factory_settings(use_empty=True)
    contract = ensure_template_resources()
    source_object = contract.source_object
    canonical_mesh = source_object.data
    customized_mesh = bpy.data.meshes.new("Task 2 Noncanonical Source Mesh")
    source_object.data = customized_mesh
    inventory_before = _resource_inventory()

    repeated_contract = ensure_template_resources()

    if repeated_contract.source_object is not source_object:
        raise AssertionError("Noncanonical local graph replaced the source")
    if source_object.data is not customized_mesh:
        raise AssertionError("Noncanonical local graph replaced the custom mesh")
    if canonical_mesh.name != "Plane":
        raise AssertionError("Noncanonical local graph renamed the unused mesh")
    if _resource_inventory() != inventory_before:
        raise AssertionError("Noncanonical local graph changed inventories")


def _create_canonical_dependency_conflicts(resource_names):
    def create_node_group(name):
        node_tree_type = (
            "GeometryNodeTree"
            if name == "ScreenCreator"
            else "ShaderNodeTree"
        )
        node_group = bpy.data.node_groups.new(name, node_tree_type)
        if node_tree_type == "GeometryNodeTree":
            node_group.interface.new_socket(
                name="Geometry",
                in_out="OUTPUT",
                socket_type="NodeSocketGeometry",
            )
            node_group.nodes.new("NodeGroupOutput")
        return node_group

    factories = {
        "meshes": bpy.data.meshes.new,
        "materials": bpy.data.materials.new,
        "node_groups": create_node_group,
        "images": lambda name: bpy.data.images.new(name, width=1, height=1),
    }
    conflicts = {}
    for inventory_name, factory in factories.items():
        conflicts[inventory_name] = {}
        for canonical_name in resource_names[inventory_name]:
            if _exact_datablocks(
                inventory_name,
                canonical_name,
                local=True,
            ):
                raise AssertionError(
                    f"Unexpected local {inventory_name} conflict: {canonical_name}"
                )
            conflicting_datablock = factory(canonical_name)
            if (
                conflicting_datablock.name != canonical_name
                or conflicting_datablock.library is not None
                or not conflicting_datablock.is_editable
            ):
                raise AssertionError(
                    f"Failed to create local exact {inventory_name}: {canonical_name}"
                )
            conflicts[inventory_name][canonical_name] = conflicting_datablock
    return conflicts


def _assert_backup_name(datablock, canonical_name):
    prefix = f"{canonical_name}__ScreenSyncBackup_"
    if not datablock.name.startswith(prefix) or datablock.name == prefix:
        raise AssertionError(
            f"Expected timestamp backup for {canonical_name}, received {datablock.name}"
        )


def _assert_valid_customized_template_preserved():
    from figma_screen_sync.constants import RESOURCE_COLLECTION_NAME
    from figma_screen_sync.template_resources import ensure_template_resources

    bpy.ops.wm.read_factory_settings(use_empty=True)
    contract = ensure_template_resources()
    source_object = contract.source_object
    resource_collection = bpy.data.collections[RESOURCE_COLLECTION_NAME]
    modifier = contract.modifier
    inputs = modifier.properties.inputs
    curve_data = bpy.data.curves.new("Task 1 Custom Curve", "CURVE")
    curve_object = bpy.data.objects.new("Task 1 Custom Curve", curve_data)
    bpy.context.scene.collection.objects.link(curve_object)
    customized_values = {
        "Socket_2": 92.25,
        "Socket_3": 41.75,
        "Socket_4": 6.5,
        "Socket_5": 12.0,
        "Socket_6": 0.0125,
        "Socket_7": 4,
        "Socket_8": 0.25,
        "Socket_9": 0.75,
        "Socket_17": False,
        "Socket_18": True,
        "Socket_19": 3,
        "Socket_24": curve_object,
        "Socket_26": True,
        "Socket_28": (0.0, 1.0, 0.0),
    }
    customized_materials = {
        "Socket_14": bpy.data.materials["CID_Screen"],
        "Socket_15": bpy.data.materials["CID_ScreenBevel.001"],
        "Socket_16": bpy.data.materials["CID_Body"],
    }
    original_values = {}
    for socket_id in (*customized_values, *customized_materials):
        original_value = getattr(inputs, socket_id).value
        original_values[socket_id] = (
            tuple(original_value) if socket_id == "Socket_28" else original_value
        )
    original_source_metadata = {
        "screen_sync_template_version": source_object.get(
            "screen_sync_template_version"
        )
    }
    original_collection_metadata = {
        "screen_sync_template_version": resource_collection.get(
            "screen_sync_template_version"
        )
    }
    try:
        for socket_id, value in customized_values.items():
            getattr(inputs, socket_id).value = value
        for socket_id, material in customized_materials.items():
            getattr(inputs, socket_id).value = material
        source_object["screen_sync_template_version"] = "stale-source-version"
        resource_collection["screen_sync_template_version"] = "stale-collection-version"
        inventory_before = _resource_inventory()

        repeated_contract = ensure_template_resources()

        if repeated_contract.source_object is not source_object:
            raise AssertionError("Valid customized template was replaced")
        if repeated_contract.modifier != modifier:
            raise AssertionError("Valid customized template modifier was replaced")
        for socket_id, expected_value in customized_values.items():
            actual_value = getattr(inputs, socket_id).value
            if isinstance(expected_value, tuple):
                actual_value = tuple(actual_value)
            if isinstance(expected_value, float):
                _assert_close(actual_value, expected_value)
            elif actual_value != expected_value:
                raise AssertionError(
                    f"Fast path reset customized {socket_id}: {actual_value!r}"
                )
        for socket_id, material in customized_materials.items():
            if getattr(inputs, socket_id).value is not material:
                raise AssertionError(f"Fast path reset customized {socket_id}")
        if source_object.get("screen_sync_template_version") != "stale-source-version":
            raise AssertionError("Fast path overwrote stale source metadata")
        if (
            resource_collection.get("screen_sync_template_version")
            != "stale-collection-version"
        ):
            raise AssertionError("Fast path overwrote stale collection metadata")
        if _resource_inventory() != inventory_before:
            raise AssertionError("Valid customized template changed inventories")
        print("SCREEN_SYNC_TASK_1_CUSTOMIZED_TEMPLATE_PASS")
    finally:
        for socket_id, value in original_values.items():
            getattr(inputs, socket_id).value = value
        _restore_properties(source_object, original_source_metadata)
        _restore_properties(resource_collection, original_collection_metadata)
        _remove_test_object(curve_object)
        if curve_data.users == 0:
            bpy.data.curves.remove(curve_data, do_unlink=True)


def _assert_incompatible_exact_template_refused():
    from figma_screen_sync.constants import SOURCE_OBJECT_NAME
    from figma_screen_sync.screen_service import ScreenSyncError
    from figma_screen_sync.template_resources import (
        ensure_template_resources,
        resource_library_path,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    resource_names = _bundled_resource_names(resource_library_path())
    conflicts = _create_canonical_dependency_conflicts(resource_names)
    incompatible_mesh = bpy.data.meshes.new("Incompatible Template Mesh")
    incompatible_object = bpy.data.objects.new(SOURCE_OBJECT_NAME, incompatible_mesh)
    bpy.context.scene.collection.objects.link(incompatible_object)
    incompatible_object["screen_sync_test_customization"] = "keep-incompatible"
    inventory_before = _resource_inventory()

    try:
        ensure_template_resources()
    except ScreenSyncError as error:
        if not str(error).endswith("Use Restore Bundled Template."):
            raise AssertionError(
                f"Incompatible template error did not require restore: {error}"
            ) from error
    else:
        raise AssertionError("Incompatible exact template was not refused")

    if bpy.data.objects.get(SOURCE_OBJECT_NAME) is not incompatible_object:
        raise AssertionError("Incompatible exact template was renamed or replaced")
    if incompatible_object.get("screen_sync_test_customization") != "keep-incompatible":
        raise AssertionError("Incompatible exact template was mutated")
    if _resource_inventory() != inventory_before:
        raise AssertionError("Incompatible exact template changed inventories")
    for inventory_name, canonical_conflicts in conflicts.items():
        datablocks = getattr(bpy.data, inventory_name)
        for canonical_name, conflicting_datablock in canonical_conflicts.items():
            if datablocks.get(canonical_name) is not conflicting_datablock:
                raise AssertionError(
                    f"Incompatible refusal renamed {inventory_name}: "
                    f"{canonical_name}"
                )


def _assert_exact_collection_reuse_with_canonical_conflicts():
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
    )
    from figma_screen_sync.template_resources import (
        ensure_template_resources,
        resource_library_path,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    resource_names = _bundled_resource_names(resource_library_path())
    resource_collection = bpy.data.collections.new(RESOURCE_COLLECTION_NAME)
    resource_collection["screen_sync_test_reuse"] = "keep-collection"
    resource_collection.hide_viewport = True
    resource_collection.hide_render = True
    conflicts = _create_canonical_dependency_conflicts(resource_names)
    inventory_before = _resource_inventory()

    contract = ensure_template_resources()

    if bpy.data.collections.get(RESOURCE_COLLECTION_NAME) is not resource_collection:
        raise AssertionError("Initialization replaced the exact resource collection")
    if resource_collection.get("screen_sync_test_reuse") != "keep-collection":
        raise AssertionError("Initialization mutated the reused collection")
    if (
        bpy.context.scene.collection.children.get(RESOURCE_COLLECTION_NAME)
        is not resource_collection
    ):
        raise AssertionError("Reused resource collection was not linked to the scene")
    if resource_collection.objects.get(SOURCE_OBJECT_NAME) is not contract.source_object:
        raise AssertionError("Fresh template was not moved into the reused collection")
    if bpy.data.collections.get(f"{RESOURCE_COLLECTION_NAME}.001") is not None:
        raise AssertionError("Initialization leaked a suffixed resource collection")
    if resource_collection.hide_viewport or resource_collection.hide_render:
        raise AssertionError("Reused resource collection was not made visible")

    for inventory_name, canonical_conflicts in conflicts.items():
        datablocks = getattr(bpy.data, inventory_name)
        for canonical_name, conflicting_datablock in canonical_conflicts.items():
            _assert_backup_name(conflicting_datablock, canonical_name)
            if not conflicting_datablock.use_fake_user:
                raise AssertionError(
                    f"Successful ensure backup lacks fake user: "
                    f"{inventory_name} {conflicting_datablock.name}"
                )
            canonical_datablock = datablocks.get(canonical_name)
            if canonical_datablock is None or canonical_datablock is conflicting_datablock:
                raise AssertionError(
                    f"Fresh template did not claim canonical {inventory_name} name: "
                    f"{canonical_name}"
                )
            if canonical_datablock.library is not None:
                raise AssertionError(
                    f"Fresh canonical {inventory_name} is still library-linked: "
                    f"{canonical_name}"
                )

    inventory_after = _resource_inventory()
    expected_deltas = {
        "objects": len(resource_names["objects"]),
        "meshes": len(resource_names["meshes"]),
        "materials": len(resource_names["materials"]),
        "node_groups": len(resource_names["node_groups"]),
        "images": len(resource_names["images"]),
        "collections": 0,
    }
    for inventory_name, expected_delta in expected_deltas.items():
        actual_delta = (
            len(inventory_after[inventory_name]) - len(inventory_before[inventory_name])
        )
        if actual_delta != expected_delta:
            raise AssertionError(
                f"Unexpected {inventory_name} inventory delta: "
                f"expected {expected_delta}, received {actual_delta}"
            )


def _assert_failed_ensure_rolls_back_canonical_conflicts():
    import figma_screen_sync.template_resources as template_resources
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
    )
    from figma_screen_sync.screen_service import ScreenSyncError

    bpy.ops.wm.read_factory_settings(use_empty=True)
    resource_names = _bundled_resource_names(
        template_resources.resource_library_path()
    )
    resource_collection = bpy.data.collections.new(RESOURCE_COLLECTION_NAME)
    resource_collection["screen_sync_test_rollback"] = "keep-collection"
    resource_collection["screen_sync_template_version"] = "preexisting-version"
    resource_collection.hide_viewport = True
    resource_collection.hide_render = True
    conflicts = _create_canonical_dependency_conflicts(resource_names)
    inventory_before = _resource_inventory()
    original_validate_source_contract = template_resources.validate_source_contract

    def fail_after_append():
        if bpy.data.objects.get(SOURCE_OBJECT_NAME) is not None:
            raise ScreenSyncError("controlled template validation failure")
        return original_validate_source_contract()

    template_resources.validate_source_contract = fail_after_append
    try:
        _assert_raises(
            template_resources.ensure_template_resources,
            ScreenSyncError,
            "controlled template validation failure",
        )
    finally:
        template_resources.validate_source_contract = original_validate_source_contract

    if _resource_inventory() != inventory_before:
        raise AssertionError("Failed initialization changed datablock inventories")
    if bpy.data.collections.get(RESOURCE_COLLECTION_NAME) is not resource_collection:
        raise AssertionError("Failed initialization replaced the resource collection")
    if list(resource_collection.objects):
        raise AssertionError("Failed initialization left objects in reused collection")
    if resource_collection.get("screen_sync_test_rollback") != "keep-collection":
        raise AssertionError("Failed initialization mutated the resource collection")
    if resource_collection.get("screen_sync_template_version") != "preexisting-version":
        raise AssertionError("Failed initialization changed collection version metadata")
    if not resource_collection.hide_viewport or not resource_collection.hide_render:
        raise AssertionError("Failed initialization changed collection visibility")
    if bpy.context.scene.collection.children.get(RESOURCE_COLLECTION_NAME) is not None:
        raise AssertionError("Failed initialization linked the reused collection")
    for inventory_name, canonical_conflicts in conflicts.items():
        datablocks = getattr(bpy.data, inventory_name)
        for canonical_name, conflicting_datablock in canonical_conflicts.items():
            if datablocks.get(canonical_name) is not conflicting_datablock:
                raise AssertionError(
                    f"Failed initialization did not restore {inventory_name} name: "
                    f"{canonical_name}"
                )


def _assert_template_resource_ensure_edge_cases():
    _assert_linked_only_resources_append_local_graph()
    _assert_valid_fast_path_repairs_collection_visibility()
    _assert_valid_fast_path_recreates_missing_collection()
    _assert_fast_path_rejects_linked_transitive_dependency("nested-group")
    _assert_fast_path_rejects_linked_transitive_dependency("nested-image")
    _assert_append_rejects_linked_transitive_dependency("nested-group")
    _assert_append_rejects_linked_transitive_dependency("nested-image")
    _assert_unrelated_backup_graph_does_not_invalidate_source()
    _assert_noncanonical_local_graph_preserved()
    _assert_valid_customized_template_preserved()
    _assert_incompatible_exact_template_refused()
    _assert_mid_scan_failure_restores_local_names_with_linked_ids()
    _assert_exact_collection_reuse_with_canonical_conflicts()
    _assert_failed_ensure_rolls_back_canonical_conflicts()
    _assert_valid_repair_failure_matrix()
    _assert_transaction_failure_matrix()


def _assert_mid_scan_failure_restores_local_names_with_linked_ids():
    import figma_screen_sync.template_resources as template_resources

    bpy.ops.wm.read_factory_settings(use_empty=True)
    resource_names = _bundled_resource_names(
        template_resources.resource_library_path()
    )
    _link_bundled_resource_library(template_resources.resource_library_path())
    conflicts = _create_canonical_dependency_conflicts(resource_names)
    inventory_before = _resource_inventory()
    original_exact_datablocks = template_resources._exact_datablocks

    def fail_after_a_local_rename(inventory_name, canonical_name):
        matches = original_exact_datablocks(inventory_name, canonical_name)
        prior_rename_exists = any(
            conflict.name != original_name
            for conflict_group in conflicts.values()
            for original_name, conflict in conflict_group.items()
        )
        if prior_rename_exists and any(
            datablock.library is not None for datablock in matches
        ):
            raise RuntimeError("controlled linked conflict scan failure")
        return matches

    template_resources._exact_datablocks = fail_after_a_local_rename
    try:
        _assert_raises(
            template_resources.ensure_template_resources,
            RuntimeError,
            "controlled linked conflict scan failure",
        )
    finally:
        template_resources._exact_datablocks = original_exact_datablocks

    if _resource_inventory() != inventory_before:
        raise AssertionError("Mid-scan failure changed datablock inventories")
    for inventory_name, conflict_group in conflicts.items():
        for canonical_name, conflict in conflict_group.items():
            if conflict.name != canonical_name:
                raise AssertionError(
                    f"Mid-scan failure leaked renamed {inventory_name}: "
                    f"{conflict.name}"
                )
            if conflict.use_fake_user:
                raise AssertionError("Failed scan fake-usered a local conflict")
    for inventory_name, canonical_names in resource_names.items():
        for canonical_name in canonical_names:
            linked_matches = _exact_datablocks(
                inventory_name,
                canonical_name,
                local=False,
            )
            if not linked_matches:
                raise AssertionError(
                    f"Mid-scan fixture lost linked {inventory_name}: {canonical_name}"
                )


def _test_collection_state(resource_collection):
    scene = bpy.context.scene
    return {
        "direct_scene_link": any(
            child is resource_collection for child in scene.collection.children
        ),
        "hide_viewport": resource_collection.hide_viewport,
        "hide_render": resource_collection.hide_render,
        "template_version": resource_collection.get(
            "screen_sync_template_version"
        ),
        "objects": {
            source_object.as_pointer()
            for source_object in resource_collection.objects
        },
        "layer_states": {
            view_layer.name: tuple(
                sorted(
                    (
                        path[-1].as_pointer(),
                        path[-1].exclude,
                        path[-1].hide_viewport,
                    )
                    for path in _layer_collection_paths(
                        view_layer.layer_collection,
                        resource_collection,
                    )
                )
            )
            for view_layer in scene.view_layers
        },
    }


def _test_id_metadata(datablock):
    return tuple(
        sorted(
            (key, repr(value))
            for key, value in datablock.items()
        )
    )


def _test_object_placement_state(source_object):
    view_layer_hidden = []
    for view_layer in bpy.context.scene.view_layers:
        try:
            hidden = source_object.hide_get(view_layer=view_layer)
        except RuntimeError:
            hidden = "unavailable"
        view_layer_hidden.append((view_layer.name, hidden))
    return {
        "collections": tuple(
            sorted(
                resource_collection.as_pointer()
                for resource_collection in source_object.users_collection
            )
        ),
        "hide_viewport": source_object.hide_viewport,
        "hide_render": source_object.hide_render,
        "metadata": _test_id_metadata(source_object),
        "view_layer_hidden": tuple(view_layer_hidden),
    }


def _test_valid_repair_state(source_object, resource_collection):
    scene = bpy.context.scene
    return {
        "inventory": _resource_inventory(),
        "scene_children": tuple(
            child.as_pointer()
            for child in scene.collection.children
        ),
        "source": _test_object_placement_state(source_object),
        "resource_pointer": (
            resource_collection.as_pointer()
            if resource_collection is not None
            else None
        ),
        "resource": (
            {
                **_test_collection_state(resource_collection),
                "metadata": _test_id_metadata(resource_collection),
            }
            if resource_collection is not None
            else None
        ),
    }


def _assert_valid_repair_failure_stage(stage):
    import figma_screen_sync.template_resources as template_resources
    from figma_screen_sync.constants import RESOURCE_COLLECTION_NAME

    bpy.ops.wm.read_factory_settings(use_empty=True)
    contract = template_resources.ensure_template_resources()
    scene = bpy.context.scene
    scene.view_layers.new(f"Task 2 Repair {stage} View Layer")
    source_object = contract.source_object
    resource_collection = _local_exact_datablock(
        "collections",
        RESOURCE_COLLECTION_NAME,
    )
    other_collection = bpy.data.collections.new(
        f"Task 2 Repair {stage} Source Origin"
    )
    scene.collection.children.link(other_collection)
    other_collection.objects.link(source_object)
    resource_collection.objects.unlink(source_object)
    source_object.hide_viewport = False
    source_object.hide_render = False
    source_object.pop("screen_sync_template_version", None)
    source_object["screen_sync_test_repair"] = f"source-{stage}"
    for index, view_layer in enumerate(scene.view_layers):
        source_object.hide_set(index % 2 == 0, view_layer=view_layer)

    if stage == "collection-creation":
        bpy.data.collections.remove(resource_collection, do_unlink=True)
        resource_collection = None
    else:
        parent_collection = bpy.data.collections.new(
            f"Task 2 Repair {stage} Parent"
        )
        scene.collection.children.link(parent_collection)
        parent_collection.children.link(resource_collection)
        scene.collection.children.unlink(resource_collection)
        sentinel_object = bpy.data.objects.new(
            f"Task 2 Repair {stage} Sentinel",
            None,
        )
        resource_collection.objects.link(sentinel_object)
        resource_collection.hide_viewport = True
        resource_collection.hide_render = True
        resource_collection.pop("screen_sync_template_version", None)
        resource_collection["screen_sync_test_repair"] = (
            f"collection-{stage}"
        )
        for view_layer in scene.view_layers:
            paths = _layer_collection_paths(
                view_layer.layer_collection,
                resource_collection,
            )
            if len(paths) != 1:
                raise AssertionError(
                    f"{stage} repair fixture has the wrong layer path count"
                )
            paths[0][-1].exclude = True
            paths[0][-1].hide_viewport = True

    state_before = _test_valid_repair_state(
        source_object,
        resource_collection,
    )
    if stage == "collection-creation":
        attribute_name = "_ensure_local_resource_collection"
    elif stage == "object-linking":
        attribute_name = "_link_object_to_resource_collection"
    elif stage == "scene-linking":
        attribute_name = "_link_collection_to_active_scene"
    elif stage == "visibility":
        attribute_name = "_set_placement_visibility"
    elif stage == "metadata":
        attribute_name = "_set_missing_placement_metadata"
    else:
        raise AssertionError(f"Unknown valid repair stage: {stage}")
    original = getattr(template_resources, attribute_name)

    def fail_after_mutation(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError(f"controlled repair {stage} failure")

    setattr(template_resources, attribute_name, fail_after_mutation)
    try:
        _assert_raises(
            template_resources.ensure_template_resources,
            RuntimeError,
            f"controlled repair {stage} failure",
        )
    finally:
        setattr(template_resources, attribute_name, original)

    current_resource_matches = _exact_datablocks(
        "collections",
        RESOURCE_COLLECTION_NAME,
        local=True,
    )
    if stage == "collection-creation":
        if current_resource_matches:
            raise AssertionError(
                "Collection-creation failure retained a new resource collection"
            )
        current_resource = None
    else:
        if current_resource_matches != [resource_collection]:
            raise AssertionError(
                f"{stage} failure replaced the existing resource collection"
            )
        current_resource = resource_collection
    state_after = _test_valid_repair_state(
        source_object,
        current_resource,
    )
    if state_after != state_before:
        raise AssertionError(
            f"{stage} failure did not restore exact placement state: "
            f"before={state_before}, after={state_after}"
        )


def _assert_valid_repair_failure_matrix():
    for stage in (
        "collection-creation",
        "object-linking",
        "scene-linking",
        "visibility",
        "metadata",
    ):
        _assert_valid_repair_failure_stage(stage)


def _assert_transaction_failure_stage(stage):
    import figma_screen_sync.template_resources as template_resources
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
    )
    from figma_screen_sync.screen_service import ScreenSyncError

    bpy.ops.wm.read_factory_settings(use_empty=True)
    resource_names = _bundled_resource_names(
        template_resources.resource_library_path()
    )
    linked_collection = _link_bundled_resource_library(
        template_resources.resource_library_path()
    )
    linked_scene = bpy.data.scenes.new(f"Task 2 Linked Failure {stage}")
    linked_scene.collection.children.link(linked_collection)

    scene = bpy.context.scene
    scene.view_layers.new(f"Task 2 Failure View Layer {stage}")
    parent_collection = bpy.data.collections.new(f"Task 2 Failure Parent {stage}")
    scene.collection.children.link(parent_collection)
    resource_collection = bpy.data.collections.new(RESOURCE_COLLECTION_NAME)
    parent_collection.children.link(resource_collection)
    resource_collection["screen_sync_test_failure_stage"] = stage
    resource_collection["screen_sync_template_version"] = "failure-version"
    resource_collection.hide_viewport = True
    resource_collection.hide_render = True
    sentinel_object = bpy.data.objects.new(f"Task 2 Sentinel {stage}", None)
    resource_collection.objects.link(sentinel_object)
    for view_layer in scene.view_layers:
        paths = _layer_collection_paths(
            view_layer.layer_collection,
            resource_collection,
        )
        if len(paths) != 1:
            raise AssertionError("Failure fixture has wrong layer collection count")
        paths[0][-1].hide_viewport = True
        paths[0][-1].exclude = True

    conflicts = _create_canonical_dependency_conflicts(resource_names)
    next(iter(conflicts["meshes"].values())).use_fake_user = True
    inventory_before = _resource_inventory()
    collection_state_before = _test_collection_state(resource_collection)
    conflict_state_before = {
        inventory_name: {
            canonical_name: (
                conflict.as_pointer(),
                conflict.name,
                conflict.use_fake_user,
            )
            for canonical_name, conflict in conflict_group.items()
        }
        for inventory_name, conflict_group in conflicts.items()
    }
    linked_state_before = {
        inventory_name: {
            datablock.as_pointer(): datablock.name
            for datablock in getattr(bpy.data, inventory_name)
            if datablock.library is not None
        }
        for inventory_name in resource_names
    }

    restored_attributes = []
    cleanup_injections = {"count": 0}

    def patch_attribute(name, replacement):
        original = getattr(template_resources, name, None)
        restored_attributes.append((name, original))
        setattr(template_resources, name, replacement)
        return original

    if stage == "library-load-exit":
        def failing_library_load(path, link=False):
            wrapped = bpy.data.libraries.load(path, link=link)

            class FailingLoadContext:
                def __enter__(self):
                    return wrapped.__enter__()

                def __exit__(self, error_type, error, traceback):
                    result = wrapped.__exit__(error_type, error, traceback)
                    if error_type is None:
                        raise RuntimeError(
                            "controlled library load exit failure"
                        )
                    return result

            return FailingLoadContext()

        patch_attribute("_load_resource_library", failing_library_load)
        expected_message = "controlled library load exit failure"
    elif stage == "adoption":
        original_adopt = template_resources._adopt_resource_collection

        def fail_after_adoption(*args):
            original_adopt(*args)
            raise RuntimeError("controlled collection adoption failure")

        patch_attribute("_adopt_resource_collection", fail_after_adoption)
        expected_message = "controlled collection adoption failure"
    elif stage == "linking":
        original_link = template_resources._link_resource_collection

        def fail_after_link(resource):
            original_link(resource)
            raise RuntimeError("controlled collection linking failure")

        patch_attribute("_link_resource_collection", fail_after_link)
        expected_message = "controlled collection linking failure"
    elif stage == "configuration":
        original_configure = template_resources._configure_template

        def fail_after_configuration(resource):
            original_configure(resource)
            raise RuntimeError("controlled template configuration failure")

        patch_attribute("_configure_template", fail_after_configuration)
        expected_message = "controlled template configuration failure"
    elif stage == "validation":
        original_validate = template_resources.validate_source_contract

        def fail_fresh_validation():
            if template_resources._local_exact_datablock(
                "objects",
                SOURCE_OBJECT_NAME,
            ) is not None:
                raise ScreenSyncError("controlled final validation failure")
            return original_validate()

        patch_attribute("validate_source_contract", fail_fresh_validation)
        expected_message = "controlled final validation failure"
    elif stage == "cleanup":
        original_configure = template_resources._configure_template

        def fail_for_cleanup(resource):
            original_configure(resource)
            raise RuntimeError("controlled cleanup primary failure")

        patch_attribute("_configure_template", fail_for_cleanup)
        original_remove = getattr(
            template_resources,
            "_remove_datablock",
            None,
        )

        def fail_first_cleanup_remove(inventory_name, datablock):
            cleanup_injections["count"] += 1
            if cleanup_injections["count"] == 1:
                raise RuntimeError("controlled cleanup removal failure")
            if original_remove is not None:
                return original_remove(inventory_name, datablock)
            getattr(bpy.data, inventory_name).remove(datablock, do_unlink=True)

        patch_attribute("_remove_datablock", fail_first_cleanup_remove)
        expected_message = "controlled cleanup primary failure"
    else:
        raise AssertionError(f"Unknown transaction failure stage: {stage}")

    try:
        _assert_raises(
            template_resources.ensure_template_resources,
            RuntimeError,
            expected_message,
        )
    finally:
        for attribute_name, original in reversed(restored_attributes):
            if original is None:
                delattr(template_resources, attribute_name)
            else:
                setattr(template_resources, attribute_name, original)

    if stage == "cleanup" and cleanup_injections["count"] < 2:
        raise AssertionError("Cleanup failure injection was not retried")
    if _resource_inventory() != inventory_before:
        raise AssertionError(f"{stage} failure changed datablock inventories")
    if _test_collection_state(resource_collection) != collection_state_before:
        raise AssertionError(f"{stage} failure changed collection or layer state")
    if not any(
        child is resource_collection for child in parent_collection.children
    ):
        raise AssertionError(f"{stage} failure removed the parent collection link")
    if template_resources._local_exact_datablock(
        "objects",
        SOURCE_OBJECT_NAME,
    ) is not None:
        raise AssertionError(f"{stage} failure left a local source object")
    for inventory_name, conflict_group in conflicts.items():
        for canonical_name, conflict in conflict_group.items():
            expected_pointer, expected_name, expected_fake_user = (
                conflict_state_before[inventory_name][canonical_name]
            )
            if (
                conflict.as_pointer() != expected_pointer
                or conflict.name != expected_name
                or conflict.use_fake_user != expected_fake_user
            ):
                raise AssertionError(
                    f"{stage} failure changed {inventory_name} conflict: "
                    f"{canonical_name}"
                )
    for inventory_name, pointer_names in linked_state_before.items():
        current_linked_state = {
            datablock.as_pointer(): datablock.name
            for datablock in getattr(bpy.data, inventory_name)
            if datablock.library is not None
        }
        if current_linked_state != pointer_names:
            raise AssertionError(f"{stage} failure changed linked {inventory_name}")


def _assert_transaction_failure_matrix():
    for stage in (
        "library-load-exit",
        "adoption",
        "linking",
        "configuration",
        "validation",
        "cleanup",
    ):
        _assert_transaction_failure_stage(stage)


def _create_incompatible_template(resource_collection=None, conflicts=None):
    from figma_screen_sync.constants import SOURCE_OBJECT_NAME

    incompatible_mesh = (
        conflicts["meshes"]["Plane"]
        if conflicts is not None
        else bpy.data.meshes.new("Incompatible Template Mesh")
    )
    incompatible_object = bpy.data.objects.new(SOURCE_OBJECT_NAME, incompatible_mesh)
    if resource_collection is not None:
        resource_collection.objects.link(incompatible_object)
    if conflicts is not None:
        backup_material = conflicts["materials"]["CID_Screen"]
        incompatible_mesh.materials.append(backup_material)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            backup_material.use_nodes = True
        backup_image_node = backup_material.node_tree.nodes.new(
            "ShaderNodeTexImage"
        )
        backup_image_node.name = "Task 2 Backup Image Reference"
        backup_image_node.image = conflicts["images"]["pixel_LCD.png"]
        backup_modifier = incompatible_object.modifiers.new(
            "ScreenCreation",
            "NODES",
        )
        backup_modifier.node_group = conflicts["node_groups"]["ScreenCreator"]
    incompatible_object["screen_sync_test_customization"] = "preserve-backup"
    incompatible_object.hide_viewport = True
    incompatible_object.hide_render = True
    try:
        incompatible_object.hide_set(True)
    except RuntimeError as error:
        if "not in View Layer" not in str(error):
            raise
    return incompatible_object


def _assert_restore_places_backup_before_append_and_survives_reopen(
    fixture_kind,
):
    import figma_screen_sync.template_resources as template_resources
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.view_layers.new(f"Task 2 Backup {fixture_kind} View Layer")
    original_collection = None
    if fixture_kind == "hidden-collection":
        original_collection = bpy.data.collections.new(
            "Task 2 Hidden Backup Origin"
        )
        scene.collection.children.link(original_collection)
        original_collection.hide_viewport = True
        original_collection.hide_render = True
        incompatible_object = _create_incompatible_template(
            original_collection
        )
        for view_layer in scene.view_layers:
            paths = _layer_collection_paths(
                view_layer.layer_collection,
                original_collection,
            )
            if len(paths) != 1:
                raise AssertionError(
                    "Hidden backup fixture has the wrong layer path count"
                )
            paths[0][-1].exclude = True
            paths[0][-1].hide_viewport = True
    elif fixture_kind == "no-users-collection":
        incompatible_object = _create_incompatible_template()
        if incompatible_object.users_collection:
            raise AssertionError("No-user backup fixture unexpectedly has a collection")
    else:
        raise AssertionError(f"Unknown backup fixture: {fixture_kind}")

    original_append = template_resources._append_bundled_template
    placement_checks = {"count": 0}

    def assert_backup_placement_before_append():
        resource_matches = _exact_datablocks(
            "collections",
            RESOURCE_COLLECTION_NAME,
            local=True,
        )
        if len(resource_matches) != 1:
            raise AssertionError(
                "Backup was not placed before the fresh resource append"
            )
        resource_collection = resource_matches[0]
        if not any(
            child is resource_collection
            for child in scene.collection.children
        ):
            raise AssertionError(
                "Backup resource collection was not linked before append"
            )
        if not any(
            candidate is incompatible_object
            for candidate in resource_collection.objects
        ):
            raise AssertionError(
                "Renamed backup was not linked to the exact collection before append"
            )
        if (
            resource_collection.hide_viewport
            or resource_collection.hide_render
            or incompatible_object.hide_viewport
            or incompatible_object.hide_render
        ):
            raise AssertionError("Backup placement retained datablock hide flags")
        for view_layer in scene.view_layers:
            paths = _layer_collection_paths(
                view_layer.layer_collection,
                resource_collection,
            )
            if not paths or any(
                path[-1].exclude or path[-1].hide_viewport
                for path in paths
            ):
                raise AssertionError(
                    "Backup resource collection is excluded before append"
                )
            if incompatible_object.hide_get(view_layer=view_layer):
                raise AssertionError(
                    "Backup object remains hidden in an active-scene view layer"
                )
        if not any(
            incompatible_object.visible_get(view_layer=view_layer)
            for view_layer in scene.view_layers
        ):
            raise AssertionError("Backup is not effectively visible before append")
        placement_checks["count"] += 1
        return original_append()

    template_resources._append_bundled_template = (
        assert_backup_placement_before_append
    )
    try:
        result = template_resources.restore_bundled_template()
    finally:
        template_resources._append_bundled_template = original_append

    if placement_checks["count"] != 1:
        raise AssertionError("Backup placement was not checked exactly once")
    backup_name = result.backup_object_name
    if incompatible_object.name != backup_name:
        raise AssertionError("Restore result did not retain the placed backup")
    resource_collection = _local_exact_datablock(
        "collections",
        RESOURCE_COLLECTION_NAME,
    )
    if not any(
        candidate is incompatible_object
        for candidate in resource_collection.objects
    ):
        raise AssertionError("Successful restore lost the placed backup link")
    if (
        original_collection is not None
        and not any(
            candidate is incompatible_object
            for candidate in original_collection.objects
        )
    ):
        raise AssertionError("Restore removed the backup's original collection link")

    descriptor, output_name = tempfile.mkstemp(
        prefix=f"screen-sync-task-2-{fixture_kind}-",
        suffix=".blend",
    )
    os.close(descriptor)
    output_path = Path(output_name)
    try:
        save_result = bpy.ops.wm.save_as_mainfile(
            filepath=str(output_path),
            check_existing=False,
        )
        if "FINISHED" not in save_result:
            raise AssertionError(
                f"Backup placement save failed: {save_result}"
            )
        bpy.ops.wm.open_mainfile(filepath=str(output_path))
        reopened_backup = _local_exact_datablock("objects", backup_name)
        reopened_resource = _local_exact_datablock(
            "collections",
            RESOURCE_COLLECTION_NAME,
        )
        if not any(
            child is reopened_resource
            for child in bpy.context.scene.collection.children
        ):
            raise AssertionError(
                "Reopened resource collection is absent from the active scene"
            )
        if not any(
            candidate is reopened_backup
            for candidate in reopened_resource.objects
        ):
            raise AssertionError(
                "Reopened backup is absent from the exact resource collection"
            )
        if (
            reopened_backup.hide_viewport
            or reopened_backup.hide_render
        ):
            raise AssertionError("Reopened backup retained object hide flags")
        for view_layer in bpy.context.scene.view_layers:
            paths = _layer_collection_paths(
                view_layer.layer_collection,
                reopened_resource,
            )
            if not paths or any(
                path[-1].exclude or path[-1].hide_viewport
                for path in paths
            ):
                raise AssertionError(
                    "Reopened resource collection is hidden or excluded"
                )
            if reopened_backup.hide_get(view_layer=view_layer):
                raise AssertionError(
                    "Reopened backup remains hidden in a view layer"
                )
        if not any(
            reopened_backup.visible_get(view_layer=view_layer)
            for view_layer in bpy.context.scene.view_layers
        ):
            raise AssertionError("Reopened backup is not effectively visible")
        if (
            fixture_kind == "hidden-collection"
            and bpy.data.collections.get("Task 2 Hidden Backup Origin") is None
        ):
            raise AssertionError("Save/reopen lost the original hidden collection")
        if bpy.data.objects.get(SOURCE_OBJECT_NAME) is None:
            raise AssertionError("Save/reopen lost the fresh source object")
    finally:
        output_path.unlink(missing_ok=True)


def _assert_durable_backups_survive_save_reopen():
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
    )
    from figma_screen_sync.template_resources import (
        resource_library_path,
        restore_bundled_template,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    resource_names = _bundled_resource_names(resource_library_path())
    linked_collection = _link_bundled_resource_library(resource_library_path())
    linked_scene = bpy.data.scenes.new("Task 2 Linked Resource Fixture")
    linked_scene.collection.children.link(linked_collection)
    resource_collection = bpy.data.collections.new(RESOURCE_COLLECTION_NAME)
    bpy.context.scene.collection.children.link(resource_collection)
    conflicts = _create_canonical_dependency_conflicts(resource_names)
    incompatible_object = _create_incompatible_template(
        resource_collection,
        conflicts,
    )

    result = restore_bundled_template()

    backup_names = {
        inventory_name: {
            canonical_name: conflict.name
            for canonical_name, conflict in conflict_group.items()
        }
        for inventory_name, conflict_group in conflicts.items()
    }
    for inventory_name, conflict_group in conflicts.items():
        for canonical_name, conflict in conflict_group.items():
            _assert_backup_name(conflict, canonical_name)
            if not conflict.use_fake_user:
                raise AssertionError(
                    f"Successful backup lacks fake user: "
                    f"{inventory_name} {conflict.name}"
                )
    if incompatible_object.name != result.backup_object_name:
        raise AssertionError("Restore result lost the backup object name")

    descriptor, output_name = tempfile.mkstemp(
        prefix="screen-sync-task-2-backups-",
        suffix=".blend",
    )
    os.close(descriptor)
    output_path = Path(output_name)
    try:
        save_result = bpy.ops.wm.save_as_mainfile(
            filepath=str(output_path),
            check_existing=False,
        )
        if "FINISHED" not in save_result:
            raise AssertionError(f"Backup durability save failed: {save_result}")
        bpy.ops.wm.open_mainfile(filepath=str(output_path))

        reopened_collection = _local_exact_datablock(
            "collections",
            RESOURCE_COLLECTION_NAME,
        )
        reopened_backup = _local_exact_datablock(
            "objects",
            result.backup_object_name,
        )
        reopened_source = _local_exact_datablock(
            "objects",
            SOURCE_OBJECT_NAME,
        )
        if (
            reopened_collection.objects.get(reopened_backup.name)
            is not reopened_backup
        ):
            raise AssertionError("Reopened backup object is not in resource collection")
        if not any(
            reopened_backup.visible_get(view_layer=view_layer)
            for view_layer in bpy.context.scene.view_layers
        ):
            raise AssertionError("Reopened backup object is not effectively visible")
        if any(
            reopened_source.visible_get(view_layer=view_layer)
            for view_layer in bpy.context.scene.view_layers
        ):
            raise AssertionError("Reopened template source is viewport-visible")

        for inventory_name, canonical_backups in backup_names.items():
            for canonical_name, backup_name in canonical_backups.items():
                reopened_backup_datablock = _local_exact_datablock(
                    inventory_name,
                    backup_name,
                )
                if not reopened_backup_datablock.use_fake_user:
                    raise AssertionError(
                        f"Reopened backup lost fake user: "
                        f"{inventory_name} {canonical_name}"
                    )

        mesh_backup_name = backup_names["meshes"]["Plane"]
        material_backup_name = backup_names["materials"]["CID_Screen"]
        node_group_backup_name = backup_names["node_groups"]["ScreenCreator"]
        image_backup_name = backup_names["images"]["pixel_LCD.png"]
        if reopened_backup.data.name != mesh_backup_name:
            raise AssertionError("Reopened backup mesh reference is invalid")
        reopened_material = reopened_backup.data.materials[0]
        if reopened_material.name != material_backup_name:
            raise AssertionError("Reopened backup material reference is invalid")
        if (
            reopened_backup.modifiers["ScreenCreation"].node_group.name
            != node_group_backup_name
        ):
            raise AssertionError("Reopened backup node-group reference is invalid")
        if (
            reopened_material.node_tree.nodes[
                "Task 2 Backup Image Reference"
            ].image.name
            != image_backup_name
        ):
            raise AssertionError("Reopened backup image reference is invalid")

        for inventory_name, canonical_names in resource_names.items():
            for canonical_name in canonical_names:
                if not _exact_datablocks(
                    inventory_name,
                    canonical_name,
                    local=False,
                ):
                    raise AssertionError(
                        f"Save/reopen lost linked {inventory_name}: {canonical_name}"
                    )
    finally:
        output_path.unlink(missing_ok=True)


def _assert_collision_free_repeated_restore_names():
    import figma_screen_sync.template_resources as template_resources
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    resource_collection = bpy.data.collections.new(RESOURCE_COLLECTION_NAME)
    bpy.context.scene.collection.children.link(resource_collection)
    _create_incompatible_template(resource_collection)
    fixed_timestamp = "20260723T123456Z"
    backup_base = f"{SOURCE_OBJECT_NAME}__ScreenSyncBackup_{fixed_timestamp}"
    preexisting_names = (backup_base, f"{backup_base}_001")
    for backup_name in preexisting_names:
        backup_object = bpy.data.objects.new(backup_name, None)
        resource_collection.objects.link(backup_object)

    original_timestamp = getattr(
        template_resources,
        "_utc_backup_timestamp",
        None,
    )
    template_resources._utc_backup_timestamp = lambda: fixed_timestamp
    try:
        first_result = template_resources.restore_bundled_template()
        second_result = template_resources.restore_bundled_template()
    finally:
        if original_timestamp is None:
            del template_resources._utc_backup_timestamp
        else:
            template_resources._utc_backup_timestamp = original_timestamp

    expected_names = (f"{backup_base}_002", f"{backup_base}_003")
    if (
        first_result.backup_object_name,
        second_result.backup_object_name,
    ) != expected_names:
        raise AssertionError(
            "Repeated restore backup names are not deterministic: "
            f"{first_result.backup_object_name}, "
            f"{second_result.backup_object_name}"
        )
    for backup_name in (*preexisting_names, *expected_names):
        backup_object = _local_exact_datablock("objects", backup_name)
        if (
            resource_collection.objects.get(backup_name) is not backup_object
            or backup_object.hide_viewport
            or backup_object.hide_render
        ):
            raise AssertionError(
                f"Repeated restore did not preserve visible backup: {backup_name}"
            )
    if _local_exact_datablock("objects", SOURCE_OBJECT_NAME) is None:
        raise AssertionError("Repeated restore lost the exact fresh source")


def _assert_restored_canonical_inventory(resource_names, conflicts):
    for inventory_name in (
        "objects",
        "meshes",
        "materials",
        "node_groups",
        "images",
        "collections",
    ):
        datablocks = getattr(bpy.data, inventory_name)
        for canonical_name in resource_names[inventory_name]:
            canonical_datablock = datablocks.get(canonical_name)
            if canonical_datablock is None:
                raise AssertionError(
                    f"Restore is missing canonical {inventory_name}: {canonical_name}"
                )
            if canonical_datablock.library is not None:
                raise AssertionError(
                    f"Restored canonical {inventory_name} is library-linked: "
                    f"{canonical_name}"
                )
    for inventory_name, canonical_conflicts in conflicts.items():
        for canonical_name, conflicting_datablock in canonical_conflicts.items():
            _assert_backup_name(conflicting_datablock, canonical_name)


def _assert_successful_explicit_restore():
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
        TEMPLATE_VERSION,
    )
    from figma_screen_sync.template_resources import (
        RestoreResult,
        resource_library_path,
        restore_bundled_template,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    resource_names = _bundled_resource_names(resource_library_path())
    resource_collection = bpy.data.collections.new(RESOURCE_COLLECTION_NAME)
    resource_collection["screen_sync_test_restore"] = "keep-collection"
    resource_collection.hide_viewport = True
    resource_collection.hide_render = True
    conflicts = _create_canonical_dependency_conflicts(resource_names)
    incompatible_object = _create_incompatible_template(resource_collection)
    inventory_before = _resource_inventory()

    result = restore_bundled_template()

    if not isinstance(result, RestoreResult):
        raise AssertionError("Restore returned the wrong result type")
    fresh_source = bpy.data.objects.get(SOURCE_OBJECT_NAME)
    if fresh_source is None or fresh_source is incompatible_object:
        raise AssertionError("Restore did not install a fresh exact source object")
    if result.template_object_name != SOURCE_OBJECT_NAME:
        raise AssertionError("Restore returned the wrong template object name")
    if result.backup_object_name != incompatible_object.name:
        raise AssertionError("Restore returned the wrong backup object name")
    if result.template_version != TEMPLATE_VERSION:
        raise AssertionError("Restore returned the wrong template version")
    _assert_backup_name(incompatible_object, SOURCE_OBJECT_NAME)
    if incompatible_object.get("screen_sync_test_customization") != "preserve-backup":
        raise AssertionError("Restore did not preserve the customized backup object")
    if resource_collection.objects.get(incompatible_object.name) is not incompatible_object:
        raise AssertionError("Backup object is no longer linked to its collection")
    if (
        incompatible_object.hide_viewport
        or incompatible_object.hide_render
        or incompatible_object.hide_get()
    ):
        raise AssertionError("Backup object is not visible after restore")
    if resource_collection.objects.get(SOURCE_OBJECT_NAME) is not fresh_source:
        raise AssertionError("Fresh source object is not in the exact resource collection")
    if (
        bpy.context.scene.collection.children.get(RESOURCE_COLLECTION_NAME)
        is not resource_collection
    ):
        raise AssertionError("Restore did not link the exact resource collection")
    if resource_collection.get("screen_sync_test_restore") != "keep-collection":
        raise AssertionError("Restore replaced the existing resource collection")
    if resource_collection.get("screen_sync_template_version") != TEMPLATE_VERSION:
        raise AssertionError("Restore did not update collection version metadata")
    if resource_collection.hide_viewport or resource_collection.hide_render:
        raise AssertionError("Restore did not make the resource collection visible")
    if bpy.data.collections.get(f"{RESOURCE_COLLECTION_NAME}.001") is not None:
        raise AssertionError("Restore leaked a suffixed resource collection")
    _assert_restored_canonical_inventory(resource_names, conflicts)

    inventory_after = _resource_inventory()
    for inventory_name, pointers_before in inventory_before.items():
        if not pointers_before.issubset(inventory_after[inventory_name]):
            raise AssertionError(
                f"Restore removed pre-existing {inventory_name} datablocks"
            )
    expected_deltas = {
        "objects": len(resource_names["objects"]),
        "meshes": len(resource_names["meshes"]),
        "materials": len(resource_names["materials"]),
        "node_groups": len(resource_names["node_groups"]),
        "images": len(resource_names["images"]),
        "collections": 0,
    }
    for inventory_name, expected_delta in expected_deltas.items():
        actual_delta = (
            len(inventory_after[inventory_name]) - len(inventory_before[inventory_name])
        )
        if actual_delta != expected_delta:
            raise AssertionError(
                f"Unexpected restore {inventory_name} inventory delta: "
                f"expected {expected_delta}, received {actual_delta}"
            )


def _assert_failed_explicit_restore_rolls_back():
    import figma_screen_sync.template_resources as template_resources
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
    )
    from figma_screen_sync.screen_service import ScreenSyncError

    bpy.ops.wm.read_factory_settings(use_empty=True)
    resource_names = _bundled_resource_names(
        template_resources.resource_library_path()
    )
    resource_collection = bpy.data.collections.new(RESOURCE_COLLECTION_NAME)
    resource_collection["screen_sync_test_restore_rollback"] = "keep-collection"
    resource_collection["screen_sync_template_version"] = "preexisting-version"
    resource_collection.hide_viewport = True
    resource_collection.hide_render = True
    bpy.context.scene.collection.children.link(resource_collection)
    conflicts = _create_canonical_dependency_conflicts(resource_names)
    incompatible_object = _create_incompatible_template(resource_collection)
    inventory_before = _resource_inventory()
    original_validate_source_contract = template_resources.validate_source_contract

    def fail_fresh_validation():
        exact_source = bpy.data.objects.get(SOURCE_OBJECT_NAME)
        if exact_source is not None and exact_source is not incompatible_object:
            raise ScreenSyncError("controlled restore validation failure")
        return original_validate_source_contract()

    template_resources.validate_source_contract = fail_fresh_validation
    try:
        _assert_raises(
            template_resources.restore_bundled_template,
            ScreenSyncError,
            "controlled restore validation failure",
        )
    finally:
        template_resources.validate_source_contract = original_validate_source_contract

    if _resource_inventory() != inventory_before:
        raise AssertionError("Failed restore changed datablock inventories")
    if bpy.data.objects.get(SOURCE_OBJECT_NAME) is not incompatible_object:
        raise AssertionError("Failed restore did not restore the original source name")
    if incompatible_object.get("screen_sync_test_customization") != "preserve-backup":
        raise AssertionError("Failed restore mutated the original source")
    if (
        not incompatible_object.hide_viewport
        or not incompatible_object.hide_render
        or not incompatible_object.hide_get()
    ):
        raise AssertionError("Failed restore changed original source visibility")
    if resource_collection.objects.get(SOURCE_OBJECT_NAME) is not incompatible_object:
        raise AssertionError("Failed restore unlinked the original source")
    if resource_collection.get("screen_sync_template_version") != "preexisting-version":
        raise AssertionError("Failed restore changed collection version metadata")
    if not resource_collection.hide_viewport or not resource_collection.hide_render:
        raise AssertionError("Failed restore changed collection visibility")
    for inventory_name, canonical_conflicts in conflicts.items():
        datablocks = getattr(bpy.data, inventory_name)
        for canonical_name, conflicting_datablock in canonical_conflicts.items():
            if datablocks.get(canonical_name) is not conflicting_datablock:
                raise AssertionError(
                    f"Failed restore did not restore {inventory_name} name: "
                    f"{canonical_name}"
                )


def _assert_template_resource_restore_transactions():
    _assert_successful_explicit_restore()
    _assert_failed_explicit_restore_rolls_back()
    _assert_restore_places_backup_before_append_and_survives_reopen(
        "hidden-collection"
    )
    _assert_restore_places_backup_before_append_and_survives_reopen(
        "no-users-collection"
    )
    _assert_durable_backups_survive_save_reopen()
    _assert_collision_free_repeated_restore_names()


def _assert_owned_update_rejected(screen, action, error_type, message):
    material = _material(screen)
    image = _image(screen)
    object_name = screen.name
    material_name = material.name
    image_name = image.name
    dimensions = _dimensions(screen)
    inventory = _inventory()

    _assert_raises(action, error_type, message)

    if screen.name != object_name:
        raise AssertionError("Rejected ownership update renamed the screen")
    if _material(screen) != material or material.name != material_name:
        raise AssertionError("Rejected ownership update changed the material")
    if _image(screen) != image or image.name != image_name:
        raise AssertionError("Rejected ownership update changed the image")
    if _dimensions(screen) != dimensions:
        raise AssertionError("Rejected ownership update changed physical dimensions")
    if _inventory() != inventory:
        raise AssertionError("Rejected ownership update leaked datablocks")


def _restore_properties(owner, values):
    for key, value in values.items():
        if value is None:
            owner.pop(key, None)
        else:
            owner[key] = value


def _remove_test_object(test_object):
    mesh = test_object.data if test_object.type == "MESH" else None
    bpy.data.objects.remove(test_object, do_unlink=True)
    if mesh is not None and mesh.users == 0:
        bpy.data.meshes.remove(mesh, do_unlink=True)


def _assert_validation_requires_use_nodes(screen_service, error_type):
    socket = SimpleNamespace(value=1.0)
    modifier = SimpleNamespace(
        type="NODES",
        node_group=SimpleNamespace(name="ScreenCreator"),
        properties=SimpleNamespace(
            inputs=SimpleNamespace(
                Socket_2=socket,
                Socket_3=socket,
                Socket_16=socket,
            )
        ),
    )
    source_object = SimpleNamespace(
        type="MESH",
        modifiers={"ScreenCreation": modifier},
    )
    source_material = SimpleNamespace(
        use_nodes=False,
        node_tree=SimpleNamespace(
            nodes={
                "Image Texture": SimpleNamespace(bl_idname="ShaderNodeTexImage"),
            }
        ),
    )
    original_bpy = screen_service.bpy
    screen_service.bpy = SimpleNamespace(
        data=SimpleNamespace(
            objects={"ScreenCreator_Base": source_object},
            materials={"CID_Screen": source_material},
            node_groups={"ScreenCreator": modifier.node_group},
        )
    )
    try:
        _assert_raises(
            screen_service.validate_source_contract,
            error_type,
            "CID_Screen.use_nodes",
        )
    finally:
        screen_service.bpy = original_bpy


def _assert_v01d_source_contract(contract, scene=None):
    from figma_screen_sync.constants import DEVICE_PARAMETER_UI_LABELS

    modifier = contract.modifier
    validate_interface_manifest(modifier.node_group, AssertionError)
    validate_modifier_defaults(modifier, AssertionError)
    if scene is not None:
        validate_millimeter_semantics(scene, modifier.node_group, AssertionError)
    expected_labels = {
        "Socket_2": "Width (mm)",
        "Socket_3": "Height (mm)",
        "Socket_4": "Screen bevel (mm)",
        "Socket_5": "Device thickness (mm)",
        "Socket_6": "Bevel amount (mm)",
    }
    for socket_id, expected_label in expected_labels.items():
        if DEVICE_PARAMETER_UI_LABELS.get(socket_id) != expected_label:
            raise AssertionError(f"Explicit UI label: {socket_id}")


def _v01c_fixture_path():
    fixture_value = os.environ.get("SCREEN_SYNC_V01C_FIXTURE")
    if not fixture_value:
        raise AssertionError("SCREEN_SYNC_V01C_FIXTURE is required")
    fixture_path = Path(fixture_value)
    if not fixture_path.is_file():
        raise AssertionError(f"v01c fixture does not exist: {fixture_path}")
    return fixture_path


def _assert_v01c_source_requires_restore():
    import figma_screen_sync.operators as operators
    from figma_screen_sync.screen_service import (
        ScreenSyncError,
        validate_source_contract,
    )

    fixture_path = _v01c_fixture_path()
    fixture_mtime_ns = fixture_path.stat().st_mtime_ns
    bpy.ops.wm.open_mainfile(filepath=str(fixture_path), load_ui=False)

    _assert_raises(
        validate_source_contract,
        ScreenSyncError,
        "v01d socket contract",
    )
    if not operators.has_incompatible_exact_template_source():
        raise AssertionError("v01c source did not make Restore available")
    if fixture_path.stat().st_mtime_ns != fixture_mtime_ns:
        raise AssertionError("v01c source validation modified the fixture")


def _legacy_v01c_parameters():
    from figma_screen_sync.device_parameters import DeviceParameters

    return DeviceParameters(
        width_mm=91.0,
        height_mm=52.0,
        body_enabled=False,
        screen_bevel_enabled=False,
        screen_bevel_mm=4.25,
        device_thickness_mm=11.0,
        thickness_scale=1.3,
        bevel_amount_mm=0.4,
        bevel_segments=5,
        bevel_shape=0.2,
    )


def _create_v01c_generated_figma_device(node_id, frame_name):
    source = bpy.data.objects["ScreenCreator_Base"]
    source_material = bpy.data.materials["CID_Screen"]
    parameters = _legacy_v01c_parameters()
    generated_object = source.copy()
    generated_mesh = source.data.copy()
    generated_object.data = generated_mesh
    bpy.context.scene.collection.objects.link(generated_object)

    generated_material = source_material.copy()
    generated_image = bpy.data.images.load(
        str(IMAGE_FIXTURE),
        check_existing=False,
    )
    generated_image.pack()
    ownership_id = f"v01c-{node_id.replace(':', '-')}"
    generated_object.name = f"{frame_name}_Legacy"
    generated_material.name = f"{frame_name}_Legacy_Screen"
    generated_image.name = f"{frame_name}_Legacy_Image"
    generated_material.node_tree.nodes["Image Texture"].image = generated_image
    for material_slot in generated_object.material_slots:
        if material_slot.material is source_material:
            material_slot.material = generated_material

    inputs = generated_object.modifiers["ScreenCreation"].properties.inputs
    legacy_values = {
        "Socket_2": parameters.width_mm,
        "Socket_3": parameters.height_mm,
        "Socket_17": parameters.body_enabled,
        "Socket_18": parameters.screen_bevel_enabled,
        "Socket_4": parameters.screen_bevel_mm,
        "Socket_5": parameters.device_thickness_mm,
        "Socket_9": parameters.thickness_scale,
        "Socket_6": parameters.bevel_amount_mm,
        "Socket_7": parameters.bevel_segments,
        "Socket_8": parameters.bevel_shape,
        "Socket_14": source.modifiers[
            "ScreenCreation"
        ].properties.inputs.Socket_14.value,
        "Socket_15": source.modifiers[
            "ScreenCreation"
        ].properties.inputs.Socket_15.value,
        "Socket_16": generated_material,
    }
    for socket_id, value in legacy_values.items():
        getattr(inputs, socket_id).value = value

    for datablock in (generated_material, generated_image):
        datablock["screen_sync_generated_by"] = "figma_screen_sync"
        datablock[OWNERSHIP_KEY] = ownership_id
    generated_image["screen_sync_generated"] = True
    metadata = {
        "screen_sync_generated_by": "figma_screen_sync",
        OWNERSHIP_KEY: ownership_id,
        GENERATED_MATERIAL_KEY: generated_material.name,
        GENERATED_IMAGE_KEY: generated_image.name,
        "screen_sync_source_kind": "figma",
        "screen_sync_frame_name": frame_name,
        "screen_sync_width_px": 320,
        "screen_sync_height_px": 180,
        "screen_sync_export_scale": 1.0,
        "screen_sync_lock_physical_size": True,
        "screen_sync_file_key": "file-a",
        "screen_sync_node_id": node_id,
    }
    for key, value in metadata.items():
        generated_object[key] = value
    generated_object.hide_viewport = False
    generated_object.hide_render = False
    return generated_object


def _modifier_input_state(modifier):
    state = []
    for property_definition in modifier.properties.inputs.bl_rna.properties:
        socket_id = property_definition.identifier
        if socket_id in {"rna_type", "name"}:
            continue
        value = getattr(
            getattr(modifier.properties.inputs, socket_id, None),
            "value",
            None,
        )
        if isinstance(value, bpy.types.ID):
            value = ("ID", value.as_pointer(), value.name)
        elif hasattr(value, "__len__") and not isinstance(value, (str, bytes)):
            try:
                value = tuple(value)
            except TypeError:
                pass
        state.append((socket_id, value))
    return tuple(state)


def _generated_device_state(screen):
    material = _material(screen)
    image = material.node_tree.nodes["Image Texture"].image
    modifier = screen.modifiers["ScreenCreation"]
    return {
        "inventory": _inventory(),
        "object": screen.as_pointer(),
        "object_name": screen.name,
        "mesh": screen.data.as_pointer(),
        "modifier": modifier.as_pointer(),
        "node_group": modifier.node_group.as_pointer(),
        "inputs": _modifier_input_state(modifier),
        "material": material.as_pointer(),
        "material_name": material.name,
        "image": image.as_pointer() if image is not None else None,
        "image_name": image.name if image is not None else None,
        "metadata": _test_id_metadata(screen),
        "collections": tuple(
            collection.as_pointer() for collection in screen.users_collection
        ),
    }


def _assert_v01c_generated_device_upgrade():
    import figma_screen_sync as addon
    import figma_screen_sync.screen_service as screen_service
    from figma_screen_sync.device_parameters import (
        DeviceParameters,
        read_device_parameters,
    )
    from figma_screen_sync.device_properties import (
        active_generated_device,
        parameters_from_context,
    )
    from figma_screen_sync.screen_service import (
        ScreenSyncError,
        create_or_update_screen,
        import_local_image,
    )
    from figma_screen_sync.template_resources import restore_bundled_template

    fixture_path = _v01c_fixture_path()
    fixture_mtime_ns = fixture_path.stat().st_mtime_ns
    bpy.ops.wm.open_mainfile(filepath=str(fixture_path), load_ui=False)
    legacy_device = _create_v01c_generated_figma_device(
        "legacy:valid",
        "Legacy Valid",
    )
    unsafe_device = _create_v01c_generated_figma_device(
        "legacy:unsafe",
        "Legacy Unsafe",
    )
    rollback_device = _create_v01c_generated_figma_device(
        "legacy:rollback",
        "Legacy Rollback",
    )
    unsafe_group = unsafe_device.modifiers["ScreenCreation"].node_group.copy()
    unsafe_device.modifiers["ScreenCreation"].node_group = unsafe_group
    unsafe_socket = next(
        item
        for item in unsafe_group.interface.items_tree
        if item.identifier == "Socket_7"
    )
    unsafe_group.interface.remove(unsafe_socket)

    with tempfile.TemporaryDirectory(
        prefix="screen-sync-v01c-upgrade-"
    ) as directory:
        project_path = Path(directory) / "V01cUpgrade.blend"
        bpy.ops.wm.save_as_mainfile(
            filepath=str(project_path),
            check_existing=False,
        )
        restore_bundled_template()
        canonical_group = bpy.data.node_groups["ScreenCreator"]

        addon.unregister()
        addon.register()
        try:
            scene = bpy.context.scene
            bpy.ops.object.select_all(action="DESELECT")
            bpy.context.view_layer.objects.active = None
            scene.screen_sync_device_width_mm = 77.0
            scene.screen_sync_device_height_mm = 44.0
            _select_object_for_device_property_sync(legacy_device)

            if active_generated_device(bpy.context) is not None:
                raise AssertionError(
                    "v01c generated device remained live-editable"
                )
            expected_next_parameters = replace(
                DeviceParameters(),
                width_mm=77.0,
                height_mm=44.0,
            )
            _assert_device_parameters_equal(
                parameters_from_context(bpy.context),
                expected_next_parameters,
                "v01c selection poisoned next-device defaults",
            )

            local_screen = import_local_image(str(IMAGE_FIXTURE))
            if (
                local_screen.modifiers["ScreenCreation"].node_group
                is not canonical_group
            ):
                raise AssertionError(
                    "v01c device selection poisoned local import"
                )
            read_device_parameters(local_screen)

            _select_object_for_device_property_sync(legacy_device)
            original_object = legacy_device.as_pointer()
            original_mesh = legacy_device.data.as_pointer()
            original_modifier = legacy_device.modifiers[
                "ScreenCreation"
            ].as_pointer()
            original_material = _material(legacy_device).as_pointer()
            original_ownership = legacy_device[OWNERSHIP_KEY]
            original_collections = tuple(
                collection.as_pointer()
                for collection in legacy_device.users_collection
            )
            updated_device = create_or_update_screen(
                _payload(
                    "legacy:valid",
                    "Legacy Valid Updated",
                    width_px=640,
                    height_px=360,
                ),
                lock_physical_size=True,
            )
            if updated_device is not legacy_device:
                raise AssertionError("v01c migration replaced the generated object")
            if (
                legacy_device.as_pointer(),
                legacy_device.data.as_pointer(),
                legacy_device.modifiers["ScreenCreation"].as_pointer(),
                _material(legacy_device).as_pointer(),
            ) != (
                original_object,
                original_mesh,
                original_modifier,
                original_material,
            ):
                raise AssertionError(
                    "v01c migration changed object, mesh, modifier, or material identity"
                )
            if (
                legacy_device.modifiers["ScreenCreation"].node_group
                is not canonical_group
            ):
                raise AssertionError(
                    "v01c migration did not adopt the canonical v01d group"
                )
            if tuple(
                collection.as_pointer()
                for collection in legacy_device.users_collection
            ) != original_collections:
                raise AssertionError("v01c migration changed collection membership")
            migrated_parameters = read_device_parameters(legacy_device)
            _assert_device_parameters_equal(
                migrated_parameters,
                _legacy_v01c_parameters(),
                "v01c migration did not preserve shared controls and v01d defaults",
            )
            if legacy_device[OWNERSHIP_KEY] != original_ownership:
                raise AssertionError("v01c migration changed ownership metadata")
            if legacy_device["screen_sync_file_key"] != "file-a":
                raise AssertionError("v01c migration changed Figma file identity")
            if legacy_device["screen_sync_node_id"] != "legacy:valid":
                raise AssertionError("v01c migration changed Figma node identity")
            migrated_image = _image(legacy_device)
            if (
                migrated_image.get(OWNERSHIP_KEY) != original_ownership
                or _material(legacy_device).get(OWNERSHIP_KEY)
                != original_ownership
            ):
                raise AssertionError(
                    "v01c migration lost owned CID_Screen/image"
                )
            if active_generated_device(bpy.context) is not legacy_device:
                raise AssertionError(
                    "Migrated v01d device did not become live-editable"
                )

            rollback_state = _generated_device_state(rollback_device)
            original_migration_write = (
                screen_service._write_migration_material_input
            )
            migration_failure = {"value": False}

            def fail_after_migration_material_write(
                modifier,
                socket_id,
                material,
            ):
                original_migration_write(modifier, socket_id, material)
                if (
                    socket_id == "Socket_15"
                    and not migration_failure["value"]
                ):
                    migration_failure["value"] = True
                    raise RuntimeError(
                        "controlled v01c migration write failure"
                    )

            screen_service._write_migration_material_input = (
                fail_after_migration_material_write
            )
            try:
                _assert_raises(
                    lambda: create_or_update_screen(
                        _payload(
                            "legacy:rollback",
                            "Legacy Rollback Update",
                        )
                    ),
                    ScreenSyncError,
                    "Delete the incompatible Screen Sync device, then resend it from Figma.",
                )
            finally:
                screen_service._write_migration_material_input = (
                    original_migration_write
                )
            if not migration_failure["value"]:
                raise AssertionError(
                    "v01c migration write failure was not injected"
                )
            if _generated_device_state(rollback_device) != rollback_state:
                raise AssertionError(
                    "Failed v01c migration left a partial modifier mutation"
                )

            unsafe_state = _generated_device_state(unsafe_device)
            _assert_raises(
                lambda: create_or_update_screen(
                    _payload("legacy:unsafe", "Unsafe Legacy Update")
                ),
                ScreenSyncError,
                "Delete the incompatible Screen Sync device, then resend it from Figma.",
            )
            if _generated_device_state(unsafe_device) != unsafe_state:
                raise AssertionError(
                    "Unsafe v01c migration partially mutated the device"
                )
        finally:
            addon.unregister()

    if fixture_path.stat().st_mtime_ns != fixture_mtime_ns:
        raise AssertionError("v01c upgrade scenarios modified the fixture")


def _assert_device_parameters_equal(actual, expected, message):
    float_fields = (
        "width_mm",
        "height_mm",
        "screen_bevel_mm",
        "device_thickness_mm",
        "thickness_scale",
        "bevel_amount_mm",
        "bevel_shape",
    )
    exact_fields = (
        "body_enabled",
        "screen_bevel_enabled",
        "bevel_segments",
        "curve_vertices",
        "curve_enabled",
    )
    for field_name in float_fields:
        try:
            _assert_close(
                getattr(actual, field_name),
                getattr(expected, field_name),
            )
        except AssertionError as error:
            raise AssertionError(f"{message}: {field_name}") from error
    for field_name in exact_fields:
        if getattr(actual, field_name) != getattr(expected, field_name):
            raise AssertionError(f"{message}: {field_name}")
    if actual.curve_object is not expected.curve_object:
        raise AssertionError(f"{message}: curve_object")
    for actual_component, expected_component in zip(
        actual.curve_axis,
        expected.curve_axis,
    ):
        try:
            _assert_close(actual_component, expected_component)
        except AssertionError as error:
            raise AssertionError(f"{message}: curve_axis") from error


def _parameters_from_scene_properties(scene):
    from figma_screen_sync.device_parameters import DeviceParameters

    return DeviceParameters(
        **{
            property_name.removeprefix("screen_sync_device_"): getattr(
                scene,
                property_name,
            )
            for property_name in DEVICE_PROPERTY_NAMES
        }
    )


def _assert_device_property_metadata():
    expected_metadata = {
        "screen_sync_device_width_mm": (
            "Width (mm)",
            "Physical device width in millimeters",
            "FLOAT",
            0,
        ),
        "screen_sync_device_height_mm": (
            "Height (mm)",
            "Physical device height in millimeters",
            "FLOAT",
            0,
        ),
        "screen_sync_device_body_enabled": (
            "Body On/Off",
            "Show or hide the device body",
            "BOOLEAN",
            0,
        ),
        "screen_sync_device_screen_bevel_enabled": (
            "Screen Bevel On/Off",
            "Show or hide the screen bevel",
            "BOOLEAN",
            0,
        ),
        "screen_sync_device_screen_bevel_mm": (
            "Screen Bevel (mm)",
            "Screen bevel size in millimeters",
            "FLOAT",
            0,
        ),
        "screen_sync_device_device_thickness_mm": (
            "Device Thickness (mm)",
            "Physical device thickness in millimeters",
            "FLOAT",
            0,
        ),
        "screen_sync_device_thickness_scale": (
            "Thickness Scale",
            "Scale applied to device thickness",
            "FLOAT",
            0,
        ),
        "screen_sync_device_bevel_amount_mm": (
            "Bevel Amount (mm)",
            "Edge bevel amount in millimeters",
            "FLOAT",
            0,
        ),
        "screen_sync_device_bevel_segments": (
            "Bevel Segments",
            "Number of edge bevel segments",
            "INT",
            0,
        ),
        "screen_sync_device_bevel_shape": (
            "Bevel Shape",
            "Shape of the edge bevel profile",
            "FLOAT",
            0,
        ),
        "screen_sync_device_curve_vertices": (
            "X/Y Vertices",
            "Number of vertices used for curve deformation",
            "INT",
            0,
        ),
        "screen_sync_device_curve_enabled": (
            "Enable",
            "Enable curve deformation",
            "BOOLEAN",
            0,
        ),
        "screen_sync_device_curve_object": (
            "Curve Object",
            "Curve object used to deform the device",
            "POINTER",
            0,
        ),
        "screen_sync_device_curve_axis": (
            "Axis",
            "Axis used for curve deformation",
            "FLOAT",
            3,
        ),
    }
    for property_name, expected in expected_metadata.items():
        property_definition = bpy.types.Scene.bl_rna.properties[property_name]
        actual = (
            property_definition.name,
            property_definition.description,
            property_definition.type,
            getattr(property_definition, "array_length", 0),
        )
        if actual != expected:
            raise AssertionError(
                f"Scene property metadata mismatch: {property_name} "
                f"expected={expected!r} actual={actual!r}"
            )
    curve_property = bpy.types.Scene.bl_rna.properties[
        "screen_sync_device_curve_object"
    ]
    if curve_property.fixed_type.identifier != "Object":
        raise AssertionError("Curve Object is not an Object pointer property")


def _set_scene_device_parameters(scene, parameters):
    for property_name in DEVICE_PROPERTY_NAMES:
        field_name = property_name.removeprefix("screen_sync_device_")
        setattr(scene, property_name, getattr(parameters, field_name))


def _select_object_for_device_property_sync(target):
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = target
    target.select_set(True)
    bpy.ops.object.select_pattern(
        pattern=target.name,
        case_sensitive=True,
        extend=False,
    )


def _require_registered_device_selection_handler():
    import figma_screen_sync.device_properties as device_properties

    handler = device_properties._selection_change_handler
    registrations = sum(
        registered_handler is handler
        for registered_handler in bpy.app.handlers.depsgraph_update_post
    )
    if registrations != 1:
        raise AssertionError(
            "Expected one device selection-change handler, "
            f"received {registrations}"
        )
    if not hasattr(handler, "_bpy_persistent"):
        raise AssertionError(
            "Device selection-change handler is not persistent"
        )
    return handler


def _assert_device_property_bridge():
    import figma_screen_sync as addon
    import figma_screen_sync.device_properties as device_properties
    from figma_screen_sync.device_parameters import (
        DeviceParameters,
        read_device_parameters,
    )
    from figma_screen_sync.screen_service import spawn_device

    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon.unregister()
    addon.register()
    descriptor, output_name = tempfile.mkstemp(
        prefix="screen-sync-device-properties-",
        suffix=".blend",
    )
    os.close(descriptor)
    output_path = Path(output_name)
    generated_device = None
    try:
        scene = bpy.context.scene
        _require_registered_device_selection_handler()
        _assert_device_property_metadata()
        _assert_device_parameters_equal(
            device_properties.parameters_from_context(bpy.context),
            DeviceParameters(),
            "Blank-file scene defaults do not match v01d",
        )
        _assert_device_parameters_equal(
            _parameters_from_scene_properties(scene),
            DeviceParameters(),
            "Registered scene property defaults do not match v01d",
        )

        curve_data = bpy.data.curves.new(
            "Screen Sync Default Curve",
            type="CURVE",
        )
        curve = bpy.data.objects.new("Screen Sync Default Curve", curve_data)
        scene.collection.objects.link(curve)
        curve_name = curve.name
        next_device_parameters = DeviceParameters(
            width_mm=123.0,
            height_mm=71.0,
            body_enabled=False,
            screen_bevel_enabled=False,
            screen_bevel_mm=4.0,
            device_thickness_mm=13.0,
            thickness_scale=1.4,
            bevel_amount_mm=0.8,
            bevel_segments=7,
            bevel_shape=0.3,
            curve_vertices=16,
            curve_enabled=True,
            curve_object=curve,
            curve_axis=(0.0, 1.0, 0.0),
        )
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = None
        _set_scene_device_parameters(scene, next_device_parameters)
        _assert_device_parameters_equal(
            device_properties.parameters_from_context(bpy.context),
            next_device_parameters,
            "Next-device properties were not stored in the scene",
        )

        save_result = bpy.ops.wm.save_as_mainfile(
            filepath=str(output_path),
            check_existing=False,
        )
        if save_result != {"FINISHED"}:
            raise AssertionError(
                f"Device property persistence save failed: {save_result}"
            )
        bpy.ops.wm.open_mainfile(filepath=str(output_path))
        scene = bpy.context.scene
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = None
        reopened_curve = bpy.data.objects.get(curve_name)
        if reopened_curve is None:
            raise AssertionError("Save/reopen lost the next-device curve object")
        selected_curve_data = bpy.data.curves.new(
            "Screen Sync Selected Curve",
            type="CURVE",
        )
        selected_curve = bpy.data.objects.new(
            "Screen Sync Selected Curve",
            selected_curve_data,
        )
        scene.collection.objects.link(selected_curve)
        failure_curve_data = bpy.data.curves.new(
            "Screen Sync Failure Curve",
            type="CURVE",
        )
        failure_curve = bpy.data.objects.new(
            "Screen Sync Failure Curve",
            failure_curve_data,
        )
        scene.collection.objects.link(failure_curve)
        persisted_parameters = replace(
            next_device_parameters,
            curve_object=reopened_curve,
        )
        _assert_device_parameters_equal(
            device_properties.parameters_from_context(bpy.context),
            persisted_parameters,
            "Save/reopen lost next-device scene defaults",
        )

        selected_parameters = DeviceParameters(
            width_mm=90.0,
            height_mm=55.0,
            body_enabled=True,
            screen_bevel_enabled=True,
            screen_bevel_mm=2.5,
            device_thickness_mm=8.0,
            thickness_scale=0.9,
            bevel_amount_mm=0.2,
            bevel_segments=4,
            bevel_shape=0.6,
            curve_vertices=8,
            curve_enabled=False,
            curve_object=selected_curve,
            curve_axis=(1.0, 0.0, 0.0),
        )
        generated_device = spawn_device(selected_parameters)
        _select_object_for_device_property_sync(generated_device)
        if scene.screen_sync_device_curve_object is not selected_curve:
            raise AssertionError(
                "Direct Curve Object read did not follow active selection"
            )
        if (
            device_properties.active_generated_device(bpy.context)
            is not generated_device
        ):
            raise AssertionError("Active generated device was not detected")
        _assert_device_parameters_equal(
            device_properties.parameters_from_context(bpy.context),
            selected_parameters,
            "Selected-device getters did not read the modifier",
        )
        _assert_device_parameters_equal(
            _parameters_from_scene_properties(scene),
            selected_parameters,
            "Scene properties did not expose selected-device values",
        )

        updated_parameters = DeviceParameters(
            width_mm=140.0,
            height_mm=84.0,
            body_enabled=False,
            screen_bevel_enabled=False,
            screen_bevel_mm=6.0,
            device_thickness_mm=15.0,
            thickness_scale=1.6,
            bevel_amount_mm=1.2,
            bevel_segments=9,
            bevel_shape=0.25,
            curve_vertices=20,
            curve_enabled=True,
            curve_object=selected_curve,
            curve_axis=(0.0, 0.0, 1.0),
        )
        _set_scene_device_parameters(scene, updated_parameters)
        _assert_device_parameters_equal(
            read_device_parameters(generated_device),
            updated_parameters,
            "Selected-device setters did not update the modifier",
        )

        original_apply_device_parameters = (
            device_properties.apply_device_parameters
        )
        recursive_apply_calls = []

        def recursively_assign_width(screen, parameters):
            recursive_apply_calls.append(screen)
            scene.screen_sync_device_width_mm = parameters.width_mm
            original_apply_device_parameters(screen, parameters)

        device_properties.apply_device_parameters = recursively_assign_width
        try:
            scene.screen_sync_device_width_mm = 141.0
        finally:
            device_properties.apply_device_parameters = (
                original_apply_device_parameters
            )
        if recursive_apply_calls != [generated_device]:
            raise AssertionError("Recursive device update was not coalesced")
        _assert_close(
            read_device_parameters(generated_device).width_mm,
            141.0,
        )

        selected_before_failures = read_device_parameters(generated_device)
        original_read_device_parameters = (
            device_properties.read_device_parameters
        )

        def fail_device_parameter_read(_screen):
            raise RuntimeError("controlled selected-device read failure")

        device_properties.read_device_parameters = fail_device_parameter_read
        try:
            _assert_close(
                scene.screen_sync_device_width_mm,
                selected_before_failures.width_mm,
            )
            expected_read_message = (
                "Device parameter read failed: controlled selected-device "
                "read failure. Reselect a valid Screen Sync device or restore "
                "the bundled template."
            )
            if scene.screen_sync_last_message != expected_read_message:
                raise AssertionError(
                    "Selected-device read failure did not surface an "
                    "actionable status"
                )
            scene.screen_sync_device_width_mm = 199.0
            scene.screen_sync_device_curve_object = failure_curve
            if scene.screen_sync_device_curve_object is not selected_curve:
                raise AssertionError(
                    "Failed selected-device pointer write was not restored"
                )
        finally:
            device_properties.read_device_parameters = (
                original_read_device_parameters
            )

        original_apply_device_parameters = (
            device_properties.apply_device_parameters
        )

        def fail_device_parameter_apply(_screen, _parameters):
            raise RuntimeError("controlled selected-device apply failure")

        device_properties.apply_device_parameters = fail_device_parameter_apply
        try:
            scene.screen_sync_device_height_mm = 177.0
            scene.screen_sync_device_curve_object = failure_curve
            expected_write_message = (
                "Device parameter update failed: controlled selected-device "
                "apply failure. Reselect a valid Screen Sync device or restore "
                "the bundled template."
            )
            if scene.screen_sync_last_message != expected_write_message:
                raise AssertionError(
                    "Selected-device write failure did not surface an "
                    "actionable status"
                )
            if scene.screen_sync_device_curve_object is not selected_curve:
                raise AssertionError(
                    "Apply failure left the public Curve Object changed"
                )
        finally:
            device_properties.apply_device_parameters = (
                original_apply_device_parameters
            )
        _assert_device_parameters_equal(
            read_device_parameters(generated_device),
            selected_before_failures,
            "Failure injection changed selected-device parameters",
        )

        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = None
        if scene.screen_sync_device_curve_object is not reopened_curve:
            raise AssertionError(
                "Direct Curve Object read did not restore defaults on deselect"
            )
        _assert_device_parameters_equal(
            device_properties.parameters_from_context(bpy.context),
            persisted_parameters,
            "Read/write failures mutated next-device scene defaults",
        )

        _select_object_for_device_property_sync(generated_device)
        if scene.screen_sync_device_curve_object is not selected_curve:
            raise AssertionError(
                "Curve Object did not resynchronize after reselection"
            )
        delete_result = bpy.ops.object.delete()
        if delete_result != {"FINISHED"}:
            raise AssertionError(
                f"Generated-device deletion failed: {delete_result}"
            )
        generated_device = None
        if scene.screen_sync_device_curve_object is not reopened_curve:
            raise AssertionError(
                "Direct Curve Object read did not restore defaults on deletion"
            )
        _assert_device_parameters_equal(
            device_properties.parameters_from_context(bpy.context),
            persisted_parameters,
            "Device deletion did not restore next-device scene defaults",
        )

        bpy.data.objects.remove(reopened_curve, do_unlink=True)
        _assert_device_parameters_equal(
            device_properties.parameters_from_context(bpy.context),
            replace(persisted_parameters, curve_object=None),
            "Deleted curve default did not resolve safely",
        )
    finally:
        if generated_device is not None:
            bpy.data.objects.remove(generated_device, do_unlink=True)
        output_path.unlink(missing_ok=True)
        addon.unregister()


def _assert_device_parameter_round_trip(screen):
    from figma_screen_sync.device_parameters import (
        DeviceParameters,
        apply_device_parameters,
        read_device_parameters,
    )
    from figma_screen_sync.screen_service import ScreenSyncError

    original_parameters = read_device_parameters(screen)
    curve_data = bpy.data.curves.new("Screen Sync Parameter Curve", type="CURVE")
    curve = bpy.data.objects.new("Screen Sync Parameter Curve", curve_data)
    bpy.context.scene.collection.objects.link(curve)
    parameters = DeviceParameters(
        width_mm=120.0,
        height_mm=80.0,
        body_enabled=False,
        screen_bevel_enabled=True,
        screen_bevel_mm=3.5,
        device_thickness_mm=12.0,
        thickness_scale=1.25,
        bevel_amount_mm=0.75,
        bevel_segments=6,
        bevel_shape=0.35,
        curve_vertices=12,
        curve_enabled=True,
        curve_object=curve,
        curve_axis=(0.0, 1.0, 0.0),
    )
    expected_socket_values = {
        "Socket_2": 120.0,
        "Socket_3": 80.0,
        "Socket_17": False,
        "Socket_18": True,
        "Socket_4": 3.5,
        "Socket_5": 12.0,
        "Socket_9": 1.25,
        "Socket_6": 0.75,
        "Socket_7": 6,
        "Socket_8": 0.35,
        "Socket_19": 12,
        "Socket_26": True,
        "Socket_24": curve,
        "Socket_28": (0.0, 1.0, 0.0),
    }

    try:
        apply_device_parameters(screen, parameters)
        inputs = screen.modifiers["ScreenCreation"].properties.inputs
        for socket_id, expected_value in expected_socket_values.items():
            actual_value = getattr(inputs, socket_id).value
            if socket_id == "Socket_24":
                if actual_value is not expected_value:
                    raise AssertionError(f"Parameter socket mismatch: {socket_id}")
            elif socket_id == "Socket_28":
                for actual_component, expected_component in zip(
                    actual_value,
                    expected_value,
                ):
                    _assert_close(actual_component, expected_component)
            elif isinstance(expected_value, float):
                _assert_close(actual_value, expected_value)
            elif actual_value != expected_value:
                raise AssertionError(
                    f"Parameter socket mismatch: {socket_id} "
                    f"expected {expected_value!r}, received {actual_value!r}"
                )

        round_tripped = read_device_parameters(screen)
        for field_name in (
            "width_mm",
            "height_mm",
            "screen_bevel_mm",
            "device_thickness_mm",
            "thickness_scale",
            "bevel_amount_mm",
            "bevel_shape",
        ):
            _assert_close(
                getattr(round_tripped, field_name),
                getattr(parameters, field_name),
            )
        for field_name in (
            "body_enabled",
            "screen_bevel_enabled",
            "bevel_segments",
            "curve_vertices",
            "curve_enabled",
        ):
            if getattr(round_tripped, field_name) != getattr(parameters, field_name):
                raise AssertionError(f"Parameter round-trip mismatch: {field_name}")
        if round_tripped.curve_object is not curve:
            raise AssertionError("Parameter round-trip mismatch: curve_object")
        for actual_component, expected_component in zip(
            round_tripped.curve_axis,
            parameters.curve_axis,
        ):
            _assert_close(actual_component, expected_component)

        invalid_parameters = (
            (replace(parameters, width_mm=0.0), "Width"),
            (replace(parameters, height_mm=-1.0), "Height"),
            (replace(parameters, bevel_segments=0), "Bevel Segments"),
            (replace(parameters, curve_vertices=1), "Curve Vertices"),
            (replace(parameters, bevel_shape=-0.01), "Bevel Shape"),
            (replace(parameters, bevel_shape=1.01), "Bevel Shape"),
        )
        for invalid, message in invalid_parameters:
            _assert_raises(
                lambda invalid=invalid: apply_device_parameters(screen, invalid),
                ScreenSyncError,
                message,
            )
    finally:
        apply_device_parameters(screen, original_parameters)
        bpy.data.objects.remove(curve, do_unlink=True)
        if curve_data.users == 0:
            bpy.data.curves.remove(curve_data)


class _UnreadableParameterSocket:
    @property
    def value(self):
        raise RuntimeError("controlled parameter read failure")


class _UnwritableParameterSocket:
    def __init__(self, value):
        self._value = value

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, _value):
        raise RuntimeError("controlled parameter write failure")


class _FailOnceParameterSocket:
    def __init__(self, value, failure_message):
        self._value = value
        self._failure_message = failure_message
        self._failed = False

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, value):
        if not self._failed:
            self._failed = True
            raise RuntimeError(self._failure_message)
        self._value = value


def _parameter_test_screen(socket_overrides=None, missing_socket=None):
    from figma_screen_sync.device_parameters import DeviceParameters

    sockets = {
        socket_id: SimpleNamespace(value=value)
        for socket_id, value in _parameter_socket_values(
            DeviceParameters()
        ).items()
        if socket_id != missing_socket
    }
    sockets.update(socket_overrides or {})
    modifier = SimpleNamespace(
        properties=SimpleNamespace(inputs=SimpleNamespace(**sockets))
    )
    return SimpleNamespace(modifiers={"ScreenCreation": modifier})


def _parameter_socket_values(parameters):
    return {
        "Socket_2": parameters.width_mm,
        "Socket_3": parameters.height_mm,
        "Socket_17": parameters.body_enabled,
        "Socket_18": parameters.screen_bevel_enabled,
        "Socket_4": parameters.screen_bevel_mm,
        "Socket_5": parameters.device_thickness_mm,
        "Socket_9": parameters.thickness_scale,
        "Socket_6": parameters.bevel_amount_mm,
        "Socket_7": parameters.bevel_segments,
        "Socket_8": parameters.bevel_shape,
        "Socket_19": parameters.curve_vertices,
        "Socket_26": parameters.curve_enabled,
        "Socket_24": parameters.curve_object,
        "Socket_28": parameters.curve_axis,
    }


def _simple_parameter_screen(parameters, failing_socket):
    values = _parameter_socket_values(parameters)
    sockets = {}
    for socket_id, value in values.items():
        if socket_id == failing_socket:
            sockets[socket_id] = _FailOnceParameterSocket(
                value,
                f"controlled transactional failure at {socket_id}",
            )
        else:
            sockets[socket_id] = SimpleNamespace(value=value)
    modifier = SimpleNamespace(
        properties=SimpleNamespace(inputs=SimpleNamespace(**sockets))
    )
    return SimpleNamespace(
        modifiers={"ScreenCreation": modifier},
    ), sockets


def _simple_socket_state(sockets):
    state = {}
    for socket_id, socket in sockets.items():
        value = socket.value
        if socket_id == "Socket_28":
            value = tuple(value)
        state[socket_id] = value
    return state


def _assert_device_parameter_writes_are_transactional():
    from figma_screen_sync.device_parameters import (
        DeviceParameters,
        apply_device_parameters,
    )
    from figma_screen_sync.screen_service import ScreenSyncError

    original_curve = object()
    replacement_curve = object()
    original_parameters = DeviceParameters(
        width_mm=71.0,
        height_mm=43.0,
        body_enabled=True,
        screen_bevel_enabled=False,
        screen_bevel_mm=2.0,
        device_thickness_mm=8.0,
        thickness_scale=0.8,
        bevel_amount_mm=0.15,
        bevel_segments=3,
        bevel_shape=0.65,
        curve_vertices=6,
        curve_enabled=False,
        curve_object=original_curve,
        curve_axis=(1.0, 0.0, 0.0),
    )
    replacement_parameters = DeviceParameters(
        width_mm=130.0,
        height_mm=78.0,
        body_enabled=False,
        screen_bevel_enabled=True,
        screen_bevel_mm=5.0,
        device_thickness_mm=14.0,
        thickness_scale=1.5,
        bevel_amount_mm=0.9,
        bevel_segments=9,
        bevel_shape=0.25,
        curve_vertices=18,
        curve_enabled=True,
        curve_object=replacement_curve,
        curve_axis=(0.0, 1.0, 0.0),
    )
    failure_cases = (
        ("Socket_5", "Device Thickness"),
        ("Socket_24", "Curve Object"),
        ("Socket_28", "Curve Axis"),
    )
    for failing_socket, friendly_name in failure_cases:
        screen, sockets = _simple_parameter_screen(
            original_parameters,
            failing_socket,
        )
        state_before = _simple_socket_state(sockets)
        _assert_raises(
            lambda screen=screen: apply_device_parameters(
                screen,
                replacement_parameters,
            ),
            ScreenSyncError,
            friendly_name,
        )
        if _simple_socket_state(sockets) != state_before:
            raise AssertionError(
                f"{friendly_name} failure did not restore all curated inputs"
            )


def _assert_selected_device_mid_write_failure_is_atomic():
    import figma_screen_sync as addon
    import figma_screen_sync.device_parameters as device_parameters
    from figma_screen_sync.device_parameters import (
        DeviceParameters,
        read_device_parameters,
    )
    from figma_screen_sync.screen_service import spawn_device

    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon.unregister()
    addon.register()
    try:
        scene = bpy.context.scene
        original_curve_data = bpy.data.curves.new(
            "Transactional Original Curve",
            "CURVE",
        )
        original_curve = bpy.data.objects.new(
            "Transactional Original Curve",
            original_curve_data,
        )
        replacement_curve_data = bpy.data.curves.new(
            "Transactional Replacement Curve",
            "CURVE",
        )
        replacement_curve = bpy.data.objects.new(
            "Transactional Replacement Curve",
            replacement_curve_data,
        )
        scene.collection.objects.link(original_curve)
        scene.collection.objects.link(replacement_curve)
        original_parameters = replace(
            DeviceParameters(),
            width_mm=88.0,
            height_mm=49.0,
            curve_object=original_curve,
        )
        screen = spawn_device(original_parameters)
        _select_object_for_device_property_sync(screen)
        original_write = device_parameters._write_modifier_value
        injected = {"value": False}

        def fail_after_curve_object_write(input_socket, value, friendly_name):
            original_write(input_socket, value, friendly_name)
            if friendly_name == "Curve Object" and not injected["value"]:
                injected["value"] = True
                raise RuntimeError(
                    "controlled selected-device mid-write failure"
                )

        device_parameters._write_modifier_value = fail_after_curve_object_write
        try:
            scene.screen_sync_device_curve_object = replacement_curve
        finally:
            device_parameters._write_modifier_value = original_write
        if not injected["value"]:
            raise AssertionError("Selected-device write failure was not injected")
        _assert_device_parameters_equal(
            read_device_parameters(screen),
            original_parameters,
            "Selected-device mid-write failure changed modifier inputs",
        )
        if scene.screen_sync_device_curve_object is not original_curve:
            raise AssertionError(
                "Selected-device mid-write failure left the public pointer changed"
            )
        expected_message = (
            "Device parameter update failed: Curve Object could not be "
            "written. Reselect a valid Screen Sync device or restore the "
            "bundled template."
        )
        if scene.screen_sync_last_message != expected_message:
            raise AssertionError(
                "Selected-device mid-write failure omitted actionable UI status: "
                f"{scene.screen_sync_last_message!r}"
            )
    finally:
        addon.unregister()


def _assert_friendly_parameter_error(
    action,
    error_type,
    friendly_name,
    socket_id,
    cause_type,
):
    try:
        action()
    except error_type as error:
        if friendly_name not in str(error):
            raise AssertionError(
                f"Parameter error omitted {friendly_name!r}: {error!r}"
            ) from error
        if socket_id in str(error):
            raise AssertionError(
                f"Parameter error exposed raw socket id {socket_id!r}: {error!r}"
            ) from error
        if not isinstance(error.__cause__, cause_type):
            raise AssertionError(
                f"Parameter error did not wrap {cause_type.__name__}"
            ) from error
    except Exception as error:
        raise AssertionError(
            f"Parameter error escaped as {type(error).__name__}"
        ) from error
    else:
        raise AssertionError(
            f"Expected parameter error for {friendly_name!r}"
        )


def _assert_device_parameter_socket_errors_are_friendly():
    from figma_screen_sync.device_parameters import (
        DeviceParameters,
        apply_device_parameters,
        read_device_parameters,
    )
    from figma_screen_sync.screen_service import ScreenSyncError

    socket_fields = (
        ("Socket_2", "Width"),
        ("Socket_3", "Height"),
        ("Socket_17", "Body Enabled"),
        ("Socket_18", "Screen Bevel Enabled"),
        ("Socket_4", "Screen Bevel"),
        ("Socket_5", "Device Thickness"),
        ("Socket_9", "Thickness Scale"),
        ("Socket_6", "Bevel Amount"),
        ("Socket_7", "Bevel Segments"),
        ("Socket_8", "Bevel Shape"),
        ("Socket_19", "Curve Vertices"),
        ("Socket_26", "Curve Enabled"),
        ("Socket_24", "Curve Object"),
        ("Socket_28", "Curve Axis"),
    )
    for socket_id, friendly_name in socket_fields:
        _assert_friendly_parameter_error(
            lambda socket_id=socket_id: read_device_parameters(
                _parameter_test_screen(missing_socket=socket_id)
            ),
            ScreenSyncError,
            friendly_name,
            socket_id,
            AttributeError,
        )
        _assert_friendly_parameter_error(
            lambda socket_id=socket_id: read_device_parameters(
                _parameter_test_screen(
                    {socket_id: _UnreadableParameterSocket()}
                )
            ),
            ScreenSyncError,
            friendly_name,
            socket_id,
            RuntimeError,
        )
        _assert_friendly_parameter_error(
            lambda socket_id=socket_id: apply_device_parameters(
                _parameter_test_screen(
                    {
                        socket_id: _UnwritableParameterSocket(
                            _parameter_socket_values(
                                DeviceParameters()
                            )[socket_id]
                        )
                    }
                ),
                DeviceParameters(),
            ),
            ScreenSyncError,
            friendly_name,
            socket_id,
            RuntimeError,
        )


def _assert_screen_service_runtime_annotations(screen_service):
    from typing import get_type_hints

    from figma_screen_sync.device_parameters import DeviceParameters

    create_hints = get_type_hints(screen_service.create_device)
    spawn_hints = get_type_hints(screen_service.spawn_device)
    if create_hints.get("parameters") is not DeviceParameters:
        raise AssertionError("create_device parameters annotation is unresolved")
    if spawn_hints.get("parameters") is not DeviceParameters:
        raise AssertionError("spawn_device parameters annotation is unresolved")


def _remove_generated_device(screen):
    mesh = screen.data
    material = _material(screen)
    bpy.data.objects.remove(screen, do_unlink=True)
    if mesh.users == 0:
        bpy.data.meshes.remove(mesh)
    if material.users == 0:
        bpy.data.materials.remove(material)


def _assert_direct_device_creation(screen_service, source):
    from figma_screen_sync.constants import RESOURCE_COLLECTION_NAME
    from figma_screen_sync.device_parameters import DeviceParameters
    from figma_screen_sync.models import ScreenSource
    from figma_screen_sync.screen_service import (
        ScreenSyncError,
        create_device,
        spawn_device,
    )

    parameters = DeviceParameters(width_mm=120.0, height_mm=80.0)
    source_material = bpy.data.materials["CID_Screen"]
    body_material = bpy.data.materials["CID_Body"]
    screen_bevel_material = bpy.data.materials["CID_ScreenBevel.001"]
    source_image_state = _image_node_state(source_material)
    resource_collection = bpy.data.collections[RESOURCE_COLLECTION_NAME]
    spawned_devices = []
    try:
        first_device = spawn_device(parameters)
        spawned_devices.append(first_device)
        if (
            first_device.hide_viewport
            or first_device.hide_render
            or first_device.hide_get()
            or not first_device.select_get()
            or bpy.context.view_layer.objects.active is not first_device
        ):
            raise AssertionError("First direct device is not visible and selected")

        second_device = spawn_device(parameters)
        spawned_devices.append(second_device)
        if (
            second_device.hide_viewport
            or second_device.hide_render
            or second_device.hide_get()
            or not second_device.select_get()
            or bpy.context.view_layer.objects.active is not second_device
        ):
            raise AssertionError("Second direct device is not visible and selected")

        if first_device.name == second_device.name:
            raise AssertionError("Direct devices reused an object name")
        first_material = _material(first_device)
        second_material = _material(second_device)
        if first_material is second_material:
            raise AssertionError("Direct devices share CID_Screen copies")
        if first_material is source_material or second_material is source_material:
            raise AssertionError("Direct device reused canonical CID_Screen")
        if _image_node_state(first_material) != source_image_state:
            raise AssertionError("First direct device changed default screen appearance")
        if _image_node_state(second_material) != source_image_state:
            raise AssertionError("Second direct device changed default screen appearance")

        for device in spawned_devices:
            inputs = device.modifiers["ScreenCreation"].properties.inputs
            if inputs.Socket_14.value is not screen_bevel_material:
                raise AssertionError("Direct device copied screen-bevel material")
            if inputs.Socket_15.value is not body_material:
                raise AssertionError("Direct device copied body material")
            if device.name not in bpy.context.scene.objects:
                raise AssertionError("Direct device is not in the active scene")
            if resource_collection.objects.get(device.name) is device:
                raise AssertionError("Direct device was placed in template resources")
            if device.get("screen_sync_generated_by") != "figma_screen_sync":
                raise AssertionError("Direct device is missing generated metadata")
            if device.get("screen_sync_source_kind") != "manual":
                raise AssertionError("Direct device is missing manual source metadata")
            if device.get(GENERATED_IMAGE_KEY) is not None:
                raise AssertionError("Direct device requires generated image metadata")
            ownership_id = device.get(OWNERSHIP_KEY)
            if not isinstance(ownership_id, str) or not ownership_id:
                raise AssertionError("Direct device is missing ownership metadata")
            if _material(device).get(OWNERSHIP_KEY) != ownership_id:
                raise AssertionError("Direct device does not own its screen material")
            owned_datablocks = screen_service._resolve_owned_datablocks(device)
            if owned_datablocks.material is not _material(device):
                raise AssertionError("Direct device ownership resolved wrong material")
            if owned_datablocks.image is not None:
                raise AssertionError("Direct device unexpectedly owns an image")
    finally:
        for device in reversed(spawned_devices):
            _remove_generated_device(device)

    failure_stages = (
        ("_copy_device_mesh", "object"),
        ("_link_device_to_active_scene", "mesh"),
        ("_image_node", "material"),
    )
    for attribute_name, stage_name in failure_stages:
        inventory_before = _inventory()
        original = getattr(screen_service, attribute_name)

        def fail_creation_stage(*_args, stage_name=stage_name, **_kwargs):
            raise RuntimeError(f"controlled failure after {stage_name} creation")

        setattr(screen_service, attribute_name, fail_creation_stage)
        try:
            _assert_raises(
                lambda: spawn_device(parameters),
                RuntimeError,
                f"controlled failure after {stage_name} creation",
            )
        finally:
            setattr(screen_service, attribute_name, original)
        inventory_after = _inventory()
        if inventory_after != inventory_before:
            raise AssertionError(
                f"Failure after {stage_name} creation leaked datablocks"
            )

    inventory_before_invalid_image = _inventory()
    invalid_image = bpy.data.images.new("Screen Sync Invalid Device Image", 16, 16)
    _assert_raises(
        lambda: create_device(
            parameters,
            source=ScreenSource(kind="manual", frame_name="Invalid Image Device"),
            image=invalid_image,
        ),
        ScreenSyncError,
        "Pixel Size",
    )
    if _inventory() != inventory_before_invalid_image:
        raise AssertionError("Invalid image metadata left an orphan image")


def _assert_manual_device_rejects_cross_owned_image(screen_service):
    from figma_screen_sync.device_parameters import DeviceParameters
    from figma_screen_sync.models import ScreenSource
    from figma_screen_sync.screen_service import (
        ScreenSyncError,
        create_device,
        spawn_device,
    )

    parameters = DeviceParameters(width_mm=120.0, height_mm=80.0)
    manual_device = None
    image_owner = None
    owned_image = None
    original_manual_image = None
    try:
        manual_device = spawn_device(parameters)
        owned_image = bpy.data.images.new("Screen Sync Cross-Owned Image", 16, 16)
        image_owner = create_device(
            parameters,
            source=ScreenSource(kind="local", frame_name="Cross-Owned Image Owner"),
            image=owned_image,
            pixel_size=(16, 16),
        )
        manual_material = _material(manual_device)
        manual_image_node = manual_material.node_tree.nodes["Image Texture"]
        original_manual_image = manual_image_node.image
        manual_image_node.image = owned_image
        owner_material = _material(image_owner)
        state_before_rejection = {
            "inventory": _inventory(),
            "manual_name": manual_device.name,
            "manual_metadata": _test_id_metadata(manual_device),
            "manual_material_name": manual_material.name,
            "manual_material_metadata": _test_id_metadata(manual_material),
            "manual_image": manual_image_node.image,
            "owner_name": image_owner.name,
            "owner_metadata": _test_id_metadata(image_owner),
            "owner_material_name": owner_material.name,
            "owner_material_metadata": _test_id_metadata(owner_material),
            "owner_image": _image(image_owner),
            "image_name": owned_image.name,
            "image_metadata": _test_id_metadata(owned_image),
        }

        _assert_raises(
            lambda: screen_service._resolve_owned_datablocks(manual_device),
            ScreenSyncError,
            "generated image ownership",
        )

        state_after_rejection = {
            "inventory": _inventory(),
            "manual_name": manual_device.name,
            "manual_metadata": _test_id_metadata(manual_device),
            "manual_material_name": manual_material.name,
            "manual_material_metadata": _test_id_metadata(manual_material),
            "manual_image": manual_image_node.image,
            "owner_name": image_owner.name,
            "owner_metadata": _test_id_metadata(image_owner),
            "owner_material_name": owner_material.name,
            "owner_material_metadata": _test_id_metadata(owner_material),
            "owner_image": _image(image_owner),
            "image_name": owned_image.name,
            "image_metadata": _test_id_metadata(owned_image),
        }
        if state_after_rejection != state_before_rejection:
            differences = {
                key: (
                    state_before_rejection[key],
                    state_after_rejection[key],
                )
                for key in state_before_rejection
                if state_before_rejection[key] != state_after_rejection[key]
            }
            raise AssertionError(
                "Cross-owned image rejection mutated data or leaked datablocks: "
                f"{differences}"
            )
    finally:
        if manual_device is not None:
            _material(manual_device).node_tree.nodes[
                "Image Texture"
            ].image = original_manual_image
            _remove_generated_device(manual_device)
        if image_owner is not None:
            _remove_generated_device(image_owner)
        if owned_image is not None and owned_image.users == 0:
            bpy.data.images.remove(owned_image)


class _PanelLayout:
    def __init__(self):
        self.operations = []
        self.boxes = []
        self.rows = []
        self.labels = []
        self.properties = []
        self.operators = []

    def row(self):
        self.operations.append("row")
        self.rows.append(len(self.operations) - 1)
        return self

    def label(self, **kwargs):
        text = kwargs.get("text")
        self.operations.append(("label", text))
        self.labels.append(text)

    def operator(self, operator_id, **_kwargs):
        self.operations.append(("operator", operator_id))
        self.operators.append(operator_id)

    def separator(self):
        self.operations.append("separator")

    def box(self):
        self.operations.append("box")
        self.boxes.append(len(self.operations) - 1)
        return self

    def prop(self, owner, property_name, **kwargs):
        self.operations.append(("prop", property_name))
        self.properties.append((owner, property_name, kwargs.get("text")))


def _curated_panel_draw_sequence(layout):
    sequence = []
    section_labels = {
        "Device",
        "Device Dimensions (mm)",
        "Edge Bevel",
        "Curve Deform",
    }
    operator_ids = {
        "screen_sync.start_bridge",
        "screen_sync.import_image",
        "screen_sync.spawn_device",
    }
    for operation in layout.operations:
        if (
            isinstance(operation, tuple)
            and operation[0] == "operator"
            and operation[1] in operator_ids
        ):
            sequence.append(operation)
        elif (
            isinstance(operation, tuple)
            and operation[0] == "label"
            and (
                operation[1] in section_labels
                or operation[1].startswith("Selected Device: ")
            )
        ):
            sequence.append(operation)
    return tuple(sequence)


def _assert_spawn_placement_rollback(operators):
    import figma_screen_sync.screen_service as screen_service
    from figma_screen_sync.constants import RESOURCE_COLLECTION_NAME
    from figma_screen_sync.screen_service import ScreenPlacementError

    inventory_before = _inventory()
    canonical_resources = {
        "source": bpy.data.objects["ScreenCreator_Base"],
        "screen": bpy.data.materials["CID_Screen"],
        "body": bpy.data.materials["CID_Body"],
        "screen_bevel": bpy.data.materials["CID_ScreenBevel.001"],
        "collection": bpy.data.collections[RESOURCE_COLLECTION_NAME],
    }
    captured = {}
    original_visibility = screen_service.make_generated_screen_visible

    def fail_active_scene_placement(screen, scene):
        original_visibility(screen, scene)
        material = _material(screen)
        image = bpy.data.images.new("Screen Sync Placement Rollback Image", 16, 16)
        ownership_id = screen[OWNERSHIP_KEY]
        image["screen_sync_generated_by"] = "figma_screen_sync"
        image[OWNERSHIP_KEY] = ownership_id
        material.node_tree.nodes["Image Texture"].image = image
        screen[GENERATED_IMAGE_KEY] = image.name
        captured.update(
            object_name=screen.name,
            mesh_name=screen.data.name,
            material_name=material.name,
            image_name=image.name,
            metadata=_test_id_metadata(screen),
        )
        raise ScreenPlacementError(
            "controlled active-scene placement failure"
        )

    screen_service.make_generated_screen_visible = fail_active_scene_placement
    try:
        try:
            result = bpy.ops.screen_sync.spawn_device()
        except RuntimeError as error:
            expected_message = (
                "Device spawn failed: Check that the active scene collection is "
                "editable, then try again."
            )
            if expected_message not in str(error):
                raise AssertionError(
                    "Placement failure reported the wrong spawn error"
                ) from error
            result = {"CANCELLED"}
    finally:
        screen_service.make_generated_screen_visible = original_visibility

    if result != {"CANCELLED"}:
        raise AssertionError(f"Placement failure did not cancel: {result}")
    if not captured:
        raise AssertionError("Placement failure did not run after spawn_device")
    if _inventory() != inventory_before:
        raise AssertionError("Placement failure leaked generated datablocks")
    if bpy.data.objects.get(captured["object_name"]) is not None:
        raise AssertionError("Placement failure retained the generated object")
    if bpy.data.meshes.get(captured["mesh_name"]) is not None:
        raise AssertionError("Placement failure retained the copied mesh")
    if bpy.data.materials.get(captured["material_name"]) is not None:
        raise AssertionError("Placement failure retained the owned CID_Screen material")
    if bpy.data.images.get(captured["image_name"]) is not None:
        raise AssertionError("Placement failure retained the owned image")
    if any(
        collection.objects.get(captured["object_name"]) is not None
        for collection in bpy.data.collections
    ):
        raise AssertionError("Placement failure retained generated object links")
    if not any(
        key == OWNERSHIP_KEY and value.startswith("'")
        for key, value in captured["metadata"]
    ):
        raise AssertionError("Placement failure fixture did not capture ownership metadata")
    for resource_name, resource in canonical_resources.items():
        current = {
            "source": bpy.data.objects,
            "screen": bpy.data.materials,
            "body": bpy.data.materials,
            "screen_bevel": bpy.data.materials,
            "collection": bpy.data.collections,
        }[resource_name].get(resource.name)
        if current is not resource:
            raise AssertionError(
                f"Placement rollback altered canonical resource: {resource_name}"
            )


def _activate_test_collection(name):
    scene = bpy.context.scene
    collection = bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    layer_collection = bpy.context.view_layer.layer_collection.children.get(
        collection.name
    )
    if layer_collection is None:
        raise AssertionError("Test collection is absent from the active view layer")
    bpy.context.view_layer.active_layer_collection = layer_collection
    return collection


def _assert_exact_device_collection(screen, expected_collection):
    from figma_screen_sync.constants import RESOURCE_COLLECTION_NAME

    actual_collections = tuple(screen.users_collection)
    if actual_collections != (expected_collection,):
        raise AssertionError(
            "Generated device was not placed exactly once in the active "
            f"collection: {[collection.name for collection in actual_collections]}"
        )
    if (
        bpy.context.scene.collection.objects.get(screen.name)
        is screen
        and expected_collection is not bpy.context.scene.collection
    ):
        raise AssertionError("Generated device has duplicate root membership")
    resource_collection = bpy.data.collections.get(RESOURCE_COLLECTION_NAME)
    if (
        resource_collection is not None
        and resource_collection.objects.get(screen.name) is screen
    ):
        raise AssertionError("Generated device was placed in template resources")


def _assert_all_creation_paths_place_exactly_once():
    import figma_screen_sync as addon

    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon.unregister()
    addon.register()
    with tempfile.TemporaryDirectory(
        prefix="screen-sync-placement-"
    ) as directory:
        try:
            project_path = Path(directory) / "Placement.blend"
            bpy.ops.wm.save_as_mainfile(
                filepath=str(project_path),
                check_existing=False,
            )
            target_collection = _activate_test_collection(
                "Screen Sync Output Target"
            )

            spawn_result = bpy.ops.screen_sync.spawn_device()
            if spawn_result != {"FINISHED"}:
                raise AssertionError(f"Direct spawn failed: {spawn_result}")
            _assert_exact_device_collection(
                bpy.context.view_layer.objects.active,
                target_collection,
            )

            import_result = bpy.ops.screen_sync.import_image(
                filepath=str(IMAGE_FIXTURE)
            )
            if import_result != {"FINISHED"}:
                raise AssertionError(f"Local import failed: {import_result}")
            _assert_exact_device_collection(
                bpy.context.view_layer.objects.active,
                target_collection,
            )

            start_result = bpy.ops.screen_sync.start_bridge()
            if start_result != {"FINISHED"}:
                raise AssertionError(f"Bridge start failed: {start_result}")
            controller = addon.get_bridge_controller()
            if not controller._enqueue_payload(
                _payload("placement:bridge", "Placement Bridge")
            ):
                raise AssertionError("Bridge placement payload was not queued")
            addon._main_thread_timer()
            bridge_screen = _screen_for_node("placement:bridge")
            if bridge_screen is None:
                raise AssertionError("Bridge placement did not create a screen")
            _assert_exact_device_collection(
                bridge_screen,
                target_collection,
            )
        finally:
            addon.unregister()


def _assert_creation_failure_is_atomic(path_name, stage_name):
    import figma_screen_sync.screen_service as screen_service
    from figma_screen_sync.device_parameters import DeviceParameters
    from figma_screen_sync.screen_service import (
        create_or_update_screen,
        import_local_image,
        spawn_device,
    )
    from figma_screen_sync.template_resources import ensure_template_resources

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ensure_template_resources()
    _activate_test_collection(
        f"Atomic {path_name} {stage_name} Target"
    )
    temporary_directory = tempfile.TemporaryDirectory(
        prefix=f"screen-sync-atomic-{path_name}-{stage_name}-"
    )
    try:
        project_path = Path(temporary_directory.name) / "Atomic.blend"
        bpy.ops.wm.save_as_mainfile(
            filepath=str(project_path),
            check_existing=False,
        )
        if path_name == "direct":
            action = lambda: spawn_device(DeviceParameters())
        elif path_name == "local":
            action = lambda: import_local_image(str(IMAGE_FIXTURE))
        elif path_name == "bridge":
            action = lambda: create_or_update_screen(
                _payload(
                    f"atomic:{stage_name}",
                    f"Atomic {stage_name}",
                )
            )
        else:
            raise AssertionError(f"Unknown atomic creation path: {path_name}")

        canonical_resources = {
            "source": bpy.data.objects["ScreenCreator_Base"],
            "screen": bpy.data.materials["CID_Screen"],
            "body": bpy.data.materials["CID_Body"],
            "screen_bevel": bpy.data.materials["CID_ScreenBevel.001"],
        }
        inventory_before = _inventory()
        if stage_name == "post-link":
            attribute_name = "_link_device_to_active_scene"
        elif stage_name == "post-create":
            attribute_name = "make_generated_screen_visible"
        else:
            raise AssertionError(f"Unknown atomic creation stage: {stage_name}")
        original = getattr(screen_service, attribute_name)

        def fail_after_stage(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError(
                f"controlled {path_name} {stage_name} failure"
            )

        setattr(screen_service, attribute_name, fail_after_stage)
        try:
            _assert_raises(
                action,
                RuntimeError,
                f"controlled {path_name} {stage_name} failure",
            )
        finally:
            setattr(screen_service, attribute_name, original)
        if _inventory() != inventory_before:
            raise AssertionError(
                f"{path_name} {stage_name} failure leaked owned datablocks"
            )
        current_resources = {
            "source": bpy.data.objects.get("ScreenCreator_Base"),
            "screen": bpy.data.materials.get("CID_Screen"),
            "body": bpy.data.materials.get("CID_Body"),
            "screen_bevel": bpy.data.materials.get("CID_ScreenBevel.001"),
        }
        if current_resources != canonical_resources:
            raise AssertionError(
                f"{path_name} {stage_name} failure changed canonical resources"
            )
    finally:
        temporary_directory.cleanup()


def _assert_all_creation_failures_are_atomic():
    for path_name in ("direct", "local", "bridge"):
        for stage_name in ("post-link", "post-create"):
            _assert_creation_failure_is_atomic(path_name, stage_name)


def _assert_local_import_cleans_image_after_parameter_read_failure():
    import figma_screen_sync.device_parameters as device_parameters
    from figma_screen_sync.screen_service import import_local_image
    from figma_screen_sync.template_resources import ensure_template_resources

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ensure_template_resources()
    images_before = {
        image.as_pointer()
        for image in bpy.data.images
    }
    original_read = device_parameters.read_device_parameters

    def fail_parameter_read(_screen):
        raise RuntimeError("controlled local parameter-read failure")

    device_parameters.read_device_parameters = fail_parameter_read
    try:
        _assert_raises(
            lambda: import_local_image(str(IMAGE_FIXTURE)),
            RuntimeError,
            "controlled local parameter-read failure",
        )
    finally:
        device_parameters.read_device_parameters = original_read
    images_after = {
        image.as_pointer()
        for image in bpy.data.images
    }
    if images_after != images_before:
        raise AssertionError(
            "Local parameter-read failure leaked the loaded image datablock"
        )


def _assert_template_error_guidance_distinguishes_missing_library():
    import figma_screen_sync.operators as operators
    import figma_screen_sync.template_resources as template_resources
    from figma_screen_sync.screen_service import ScreenSyncError

    missing_error = ScreenSyncError(
        "Bundled template resource library is missing. "
        "Reinstall the Screen Sync add-on."
    )
    missing_message = operators._spawn_error_message(
        "template",
        missing_error,
    )
    if missing_message != (
        "Device spawn failed: Reinstall the Screen Sync add-on, then try again."
    ):
        raise AssertionError(
            f"Missing library guidance was incorrect: {missing_message}"
        )
    incompatible_message = operators._spawn_error_message(
        "template",
        ScreenSyncError(
            "ScreenCreator v01d socket contract. "
            "Use Restore Bundled Template."
        ),
    )
    if incompatible_message != (
        "Device spawn failed: Restore Bundled Template, then try again."
    ):
        raise AssertionError(
            f"Incompatible source guidance was incorrect: {incompatible_message}"
        )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    original_library_path = template_resources.resource_library_path
    template_resources.resource_library_path = lambda: Path(
        "/missing/screen_creator_library.blend"
    )
    try:
        _assert_raises(
            template_resources.ensure_template_resources,
            ScreenSyncError,
            "Reinstall the Screen Sync add-on.",
        )
    finally:
        template_resources.resource_library_path = original_library_path


def _assert_missing_library_precedes_incompatible_source_guidance():
    import figma_screen_sync.operators as operators
    import figma_screen_sync.template_resources as template_resources
    from figma_screen_sync.constants import SOURCE_OBJECT_NAME
    from figma_screen_sync.screen_service import ScreenSyncError

    bpy.ops.wm.read_factory_settings(use_empty=True)
    incompatible_mesh = bpy.data.meshes.new(
        "Missing Library Incompatible Source Mesh"
    )
    incompatible_source = bpy.data.objects.new(
        SOURCE_OBJECT_NAME,
        incompatible_mesh,
    )
    bpy.context.scene.collection.objects.link(incompatible_source)
    inventory_before = _resource_inventory()
    original_library_path = template_resources.resource_library_path
    template_resources.resource_library_path = lambda: Path(
        "/missing/screen_creator_library.blend"
    )
    try:
        try:
            template_resources.ensure_template_resources()
        except ScreenSyncError as error:
            if "Reinstall the Screen Sync add-on." not in str(error):
                raise AssertionError(
                    "Missing library did not take priority over incompatible "
                    f"source guidance: {error}"
                ) from error
            if "Restore Bundled Template" in str(error):
                raise AssertionError(
                    "Missing library service guidance still instructed Restore"
                ) from error
            operator_message = operators._spawn_error_message(
                "template",
                error,
            )
        else:
            raise AssertionError(
                "Missing library with incompatible source was not rejected"
            )
    finally:
        template_resources.resource_library_path = original_library_path
    if operator_message != (
        "Device spawn failed: Reinstall the Screen Sync add-on, then try again."
    ):
        raise AssertionError(
            "Operator did not prioritize reinstall guidance: "
            f"{operator_message}"
        )
    if _resource_inventory() != inventory_before:
        raise AssertionError(
            "Missing library precedence check mutated the incompatible source"
        )


def _assert_spawn_operator_and_curated_panel():
    import figma_screen_sync as addon
    import figma_screen_sync.operators as operators
    from figma_screen_sync.device_parameters import (
        DeviceParameters,
        read_device_parameters,
    )
    from figma_screen_sync.device_properties import active_generated_device

    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon.unregister()
    addon.register()
    spawned_device = None
    try:
        scene = bpy.context.scene
        scene.screen_sync_connection_status = "Disconnected"
        scene.screen_sync_last_message = ""
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = None

        scene.screen_sync_device_curve_enabled = True
        scene.screen_sync_device_curve_object = None
        next_device_layout = _PanelLayout()
        addon.SCREEN_SYNC_PT_main.draw(
            SimpleNamespace(layout=next_device_layout),
            bpy.context,
        )
        expected_next_device_sequence = (
            ("operator", "screen_sync.start_bridge"),
            ("operator", "screen_sync.import_image"),
            ("label", "Device"),
            ("label", "Device Dimensions (mm)"),
            ("label", "Edge Bevel"),
            ("label", "Curve Deform"),
            ("operator", "screen_sync.spawn_device"),
        )
        if (
            _curated_panel_draw_sequence(next_device_layout)
            != expected_next_device_sequence
        ):
            raise AssertionError(
                "Panel did not render the approved next-device draw sequence"
            )
        expected_properties = (
            "screen_sync_device_body_enabled",
            "screen_sync_device_screen_bevel_enabled",
            "screen_sync_device_width_mm",
            "screen_sync_device_height_mm",
            "screen_sync_device_screen_bevel_mm",
            "screen_sync_device_device_thickness_mm",
            "screen_sync_device_thickness_scale",
            "screen_sync_device_bevel_amount_mm",
            "screen_sync_device_bevel_segments",
            "screen_sync_device_bevel_shape",
            "screen_sync_device_curve_enabled",
            "screen_sync_device_curve_vertices",
            "screen_sync_device_curve_object",
            "screen_sync_device_curve_axis",
        )
        actual_properties = tuple(
            property_name
            for _owner, property_name, _text in next_device_layout.properties
        )
        if actual_properties != expected_properties:
            raise AssertionError(
                "Panel property mapping is not the approved curated set: "
                f"{actual_properties!r}"
            )
        physical_labels = {
            text
            for _owner, _property_name, text in next_device_layout.properties
        }
        for label in (
            "Width (mm)",
            "Height (mm)",
            "Screen Bevel (mm)",
            "Device Thickness (mm)",
            "Bevel Amount (mm)",
        ):
            if label not in physical_labels:
                raise AssertionError(f"Panel omitted physical label: {label}")
        if any(
            "material" in property_name.lower()
            for property_name in actual_properties
        ):
            raise AssertionError("Panel exposed a managed material socket")
        curve_object_rows = [
            row
            for row in next_device_layout.properties
            if row[1] == "screen_sync_device_curve_object"
        ]
        if curve_object_rows != [
            (scene, "screen_sync_device_curve_object", "Curve Object")
        ]:
            raise AssertionError("Curve Object is not rendered as a scene picker")
        curve_property = bpy.types.Scene.bl_rna.properties[
            "screen_sync_device_curve_object"
        ]
        if curve_property.fixed_type.identifier != "Object":
            raise AssertionError("Curve Object is not an object picker")
        if (
            "Choose a Curve Object to see curve deformation"
            not in next_device_layout.labels
        ):
            raise AssertionError("Panel omitted curve deformation guidance")

        parameters = DeviceParameters(
            width_mm=120.0,
            height_mm=80.0,
            body_enabled=False,
            screen_bevel_enabled=True,
            screen_bevel_mm=3.5,
            device_thickness_mm=12.0,
            thickness_scale=1.25,
            bevel_amount_mm=0.75,
            bevel_segments=6,
            bevel_shape=0.35,
            curve_vertices=12,
            curve_enabled=True,
            curve_object=None,
            curve_axis=(0.0, 1.0, 0.0),
        )
        _set_scene_device_parameters(scene, parameters)
        result = bpy.ops.screen_sync.spawn_device()
        if result != {"FINISHED"}:
            raise AssertionError(f"Spawn Device did not finish: {result}")
        spawned_device = bpy.context.view_layer.objects.active
        if spawned_device is None:
            raise AssertionError("Spawn Device did not activate a generated device")
        _assert_device_parameters_equal(
            read_device_parameters(spawned_device),
            parameters,
            "Spawn Device did not apply every scene parameter",
        )
        if active_generated_device(bpy.context) is not spawned_device:
            raise AssertionError("Spawn Device did not switch to selected-device mode")
        expected_message = (
            f"Spawned {spawned_device.name} (120 x 80 mm)"
        )
        if scene.screen_sync_last_message != expected_message:
            raise AssertionError(
                "Spawn result did not include explicit mm dimensions: "
                f"{scene.screen_sync_last_message!r}"
            )

        selected_device_layout = _PanelLayout()
        addon.SCREEN_SYNC_PT_main.draw(
            SimpleNamespace(layout=selected_device_layout),
            bpy.context,
        )
        if "screen_sync.spawn_device" in selected_device_layout.operators:
            raise AssertionError("Selected-device mode still exposed Spawn Device")
        if f"Selected Device: {spawned_device.name}" not in selected_device_layout.labels:
            raise AssertionError("Selected-device mode omitted the device status")
        if "Source: manual — Device" not in selected_device_layout.labels:
            raise AssertionError("Selected-device mode omitted the source summary")
        expected_selected_device_sequence = (
            ("operator", "screen_sync.start_bridge"),
            ("operator", "screen_sync.import_image"),
            ("label", "Device"),
            ("label", "Device Dimensions (mm)"),
            ("label", "Edge Bevel"),
            ("label", "Curve Deform"),
            ("label", f"Selected Device: {spawned_device.name}"),
        )
        if (
            _curated_panel_draw_sequence(selected_device_layout)
            != expected_selected_device_sequence
        ):
            raise AssertionError(
                "Panel did not render the approved selected-device draw sequence"
            )

        _assert_spawn_placement_rollback(operators)

        inventory_before_invalid_parameters = _inventory()
        original_parameters_from_context = operators.parameters_from_context
        operators.parameters_from_context = lambda _context: DeviceParameters(
            width_mm=0.0,
        )
        invalid_message = (
            "Device spawn failed: Check Width (mm); it must be greater than zero."
        )
        try:
            try:
                invalid_result = bpy.ops.screen_sync.spawn_device()
            except RuntimeError as error:
                if invalid_message not in str(error):
                    raise AssertionError(
                        "Invalid Spawn Device parameters reported the wrong error"
                    ) from error
                invalid_result = {"CANCELLED"}
        finally:
            operators.parameters_from_context = original_parameters_from_context
        if invalid_result != {"CANCELLED"}:
            raise AssertionError(
                f"Invalid Spawn Device parameters did not cancel: {invalid_result}"
            )
        if scene.screen_sync_last_message != invalid_message:
            raise AssertionError(
                "Invalid Spawn Device parameters did not report an actionable "
                "sanitized error"
            )
        if _inventory() != inventory_before_invalid_parameters:
            raise AssertionError("Invalid Spawn Device parameters left partial datablocks")

        inventory_before_template_failure = _inventory()
        original_ensure_template_resources = operators.ensure_template_resources

        def fail_template_initialization():
            raise RuntimeError(
                "  Bundled template resource library is unavailable.\n"
                "Reinstall Figma Screen Sync.  "
            )

        initialization_message = (
            "Device spawn failed: Reinstall the Screen Sync add-on, then try again."
        )
        operators.ensure_template_resources = fail_template_initialization
        try:
            try:
                initialization_result = bpy.ops.screen_sync.spawn_device()
            except RuntimeError as error:
                if initialization_message not in str(error):
                    raise AssertionError(
                        "Failed Spawn Device template initialization reported "
                        "the wrong error"
                    ) from error
                initialization_result = {"CANCELLED"}
        finally:
            operators.ensure_template_resources = original_ensure_template_resources
        if initialization_result != {"CANCELLED"}:
            raise AssertionError(
                "Failed Spawn Device template initialization did not cancel: "
                f"{initialization_result}"
            )
        if scene.screen_sync_last_message != initialization_message:
            raise AssertionError(
                "Failed Spawn Device template initialization did not preserve "
                "its actionable sanitized error"
            )
        if _inventory() != inventory_before_template_failure:
            raise AssertionError(
                "Failed Spawn Device template initialization left partial datablocks"
            )
    finally:
        addon.unregister()


def _assert_unregistered_addon_state(
    addon,
    timer,
    load_handler=None,
    exit_handler=None,
    selection_handler=None,
):
    if bpy.app.timers.is_registered(timer):
        raise AssertionError("Add-on cleanup left a persistent timer registered")
    handler = load_handler or getattr(addon, "_load_pre_handler", None)
    if handler is not None and handler in bpy.app.handlers.load_pre:
        raise AssertionError("Add-on cleanup left a load_pre handler registered")
    handler = exit_handler or getattr(addon, "_exit_pre_handler", None)
    if handler is not None and handler in bpy.app.handlers.exit_pre:
        raise AssertionError("Add-on cleanup left an exit_pre handler registered")
    if selection_handler is None:
        try:
            import figma_screen_sync.device_properties as device_properties

            selection_handler = device_properties._selection_change_handler
        except (AttributeError, ModuleNotFoundError):
            selection_handler = None
    if (
        selection_handler is not None
        and selection_handler in bpy.app.handlers.depsgraph_update_post
    ):
        raise AssertionError(
            "Add-on cleanup left the device selection-change handler registered"
        )
    if getattr(bpy.types, "SCREEN_SYNC_PT_main", None) is not None:
        raise AssertionError("Add-on cleanup left the panel registered")
    if getattr(bpy.types, "SCREEN_SYNC_OT_restore_template", None) is not None:
        raise AssertionError("Add-on cleanup left the restore operator registered")
    if getattr(bpy.types, "SCREEN_SYNC_OT_spawn_device", None) is not None:
        raise AssertionError("Add-on cleanup left the Spawn Device operator registered")
    for property_name in SCENE_PROPERTY_NAMES:
        if hasattr(bpy.types.Scene, property_name):
            raise AssertionError(f"Add-on cleanup left scene property: {property_name}")


def _require_registered_load_handler(addon):
    handler = getattr(addon, "_load_pre_handler", None)
    if not callable(handler):
        raise AssertionError("Add-on is missing its persistent load_pre handler")
    registrations = sum(
        registered_handler is handler
        for registered_handler in bpy.app.handlers.load_pre
    )
    if registrations != 1:
        raise AssertionError(
            f"Expected one Screen Sync load_pre handler, received {registrations}"
        )
    if not hasattr(handler, "_bpy_persistent"):
        raise AssertionError("Screen Sync load_pre handler is not persistent")
    return handler


def _require_registered_exit_handler(addon):
    handler = getattr(addon, "_exit_pre_handler", None)
    if not callable(handler):
        raise AssertionError("Add-on is missing its persistent exit_pre handler")
    registrations = sum(
        registered_handler is handler
        for registered_handler in bpy.app.handlers.exit_pre
    )
    if registrations != 1:
        raise AssertionError(
            f"Expected one Screen Sync exit_pre handler, received {registrations}"
        )
    if not hasattr(handler, "_bpy_persistent"):
        raise AssertionError("Screen Sync exit_pre handler is not persistent")
    return handler


def _assert_endpoint_closed(port):
    try:
        connection = socket.create_connection(("127.0.0.1", port), timeout=0.2)
    except OSError:
        return
    connection.close()
    raise AssertionError("Simulated file load left the bridge endpoint active")


def _assert_partial_register_rolls_back(addon):
    addon.unregister()
    timer = addon._main_thread_timer
    import figma_screen_sync.device_properties as device_properties

    original_register_selection_handler = (
        device_properties._register_selection_change_handler
    )

    def fail_after_registering_selection_handler():
        original_register_selection_handler()
        raise RuntimeError(
            "controlled selection handler registration failure"
        )

    device_properties._register_selection_change_handler = (
        fail_after_registering_selection_handler
    )
    try:
        _assert_raises(
            addon.register,
            RuntimeError,
            "controlled selection handler registration failure",
        )
    finally:
        device_properties._register_selection_change_handler = (
            original_register_selection_handler
        )
    _assert_unregistered_addon_state(addon, timer)

    original_register_timer = addon._register_timer

    def fail_after_registering_timer():
        original_register_timer()
        raise RuntimeError("controlled timer registration failure")

    addon._register_timer = fail_after_registering_timer
    try:
        _assert_raises(addon.register, RuntimeError, "controlled timer registration failure")
    finally:
        addon._register_timer = original_register_timer

    _assert_unregistered_addon_state(addon, timer)


def _assert_panel_draw(addon):
    layout = _PanelLayout()
    addon.SCREEN_SYNC_PT_main.draw(SimpleNamespace(layout=layout), bpy.context)
    if ("operator", "screen_sync.import_image") not in layout.operations:
        raise AssertionError("Panel draw did not expose local image import")
    if ("prop", "screen_sync_lock_physical_size") not in layout.operations:
        raise AssertionError("Panel draw did not expose the active Figma size lock")


def _assert_failed_start_does_not_start_bridge(addon, operators, scene):
    controller = addon.get_bridge_controller()
    original_ensure_template_resources = operators.ensure_template_resources
    original_start = controller.start
    start_calls = []
    expected_message = (
        "Connection failed: Bundled template resource library is unavailable. "
        "Reinstall Figma Screen Sync."
    )

    def fail_template_initialization():
        raise RuntimeError(
            "  Bundled template resource library is unavailable.\n"
            "Reinstall Figma Screen Sync.  "
        )

    def reject_bridge_start():
        start_calls.append(True)
        raise AssertionError(
            "Bridge start ran after template initialization failed"
        )

    operators.ensure_template_resources = fail_template_initialization
    controller.start = reject_bridge_start
    try:
        try:
            result = bpy.ops.screen_sync.start_bridge()
        except RuntimeError as error:
            if expected_message not in str(error):
                raise AssertionError(
                    "Failed start did not report the sanitized initialization error"
                ) from error
        else:
            if "CANCELLED" not in result:
                raise AssertionError(f"Failed start did not cancel: {result}")
    finally:
        operators.ensure_template_resources = original_ensure_template_resources
        controller.start = original_start

    if start_calls:
        raise AssertionError("Failed initialization called the bridge controller")
    if addon.is_bridge_running() or controller._is_running():
        raise AssertionError("Failed initialization left the bridge running")
    if scene.screen_sync_connection_status != "Disconnected":
        raise AssertionError("Failed initialization did not leave the scene disconnected")
    if scene.screen_sync_last_message != expected_message:
        raise AssertionError(
            "Failed initialization did not preserve the actionable error message"
        )


def _assert_start_bridge_initializes_blank_file():
    import figma_screen_sync as addon
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon.unregister()
    addon.register()
    try:
        if bpy.data.objects.get(SOURCE_OBJECT_NAME) is not None:
            raise AssertionError("Blank-file fixture already has a template source")

        result = bpy.ops.screen_sync.start_bridge()
        if "FINISHED" not in result:
            raise AssertionError(
                f"Blank-file Start Figma Connection did not finish: {result}"
            )
        if bpy.data.objects.get(SOURCE_OBJECT_NAME) is None:
            raise AssertionError(
                "Start Figma Connection did not initialize the template source"
            )
        if bpy.data.collections.get(RESOURCE_COLLECTION_NAME) is None:
            raise AssertionError(
                "Start Figma Connection did not initialize the resource collection"
            )
        bridge_directory = tempfile.TemporaryDirectory(
            prefix="screen-sync-blank-bridge-"
        )
        bridge_path = Path(bridge_directory.name) / "BlankBridge.blend"
        bpy.ops.wm.save_as_mainfile(
            filepath=str(bridge_path),
            check_existing=False,
        )
        controller = addon.get_bridge_controller()
        if not controller._enqueue_payload(_payload("blank:bridge", "Blank Bridge")):
            raise AssertionError("Blank-file bridge did not accept its first payload")
        addon._main_thread_timer()
        generated_screen = _screen_for_node("blank:bridge")
        resource_collection = bpy.data.collections[RESOURCE_COLLECTION_NAME]
        if generated_screen is None:
            raise AssertionError("Blank-file bridge did not create a screen")
        if resource_collection.objects.get(generated_screen.name) is generated_screen:
            raise AssertionError("Blank-file bridge placed output in template resources")
    finally:
        addon.unregister()
        if "bridge_directory" in locals():
            bridge_directory.cleanup()


def _assert_restore_operator_lifecycle_and_ui():
    import figma_screen_sync as addon
    from figma_screen_sync.constants import (
        RESOURCE_COLLECTION_NAME,
        SOURCE_OBJECT_NAME,
        TEMPLATE_VERSION,
    )
    from figma_screen_sync.screen_service import validate_source_contract

    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon.register()
    try:
        scene = bpy.context.scene
        if bpy.ops.screen_sync.restore_template.poll():
            raise AssertionError("Restore is available without an incompatible source")
        missing_layout = _PanelLayout()
        addon.SCREEN_SYNC_PT_main.draw(
            SimpleNamespace(layout=missing_layout),
            bpy.context,
        )
        if ("operator", "screen_sync.restore_template") in missing_layout.operations:
            raise AssertionError("Panel showed restore for a missing template")

        resource_collection = bpy.data.collections.new(RESOURCE_COLLECTION_NAME)
        scene.collection.children.link(resource_collection)
        incompatible_source = _create_incompatible_template(resource_collection)
        if not bpy.ops.screen_sync.restore_template.poll():
            raise AssertionError("Restore is unavailable for an incompatible source")
        incompatible_layout = _PanelLayout()
        addon.SCREEN_SYNC_PT_main.draw(
            SimpleNamespace(layout=incompatible_layout),
            bpy.context,
        )
        if (
            "operator",
            "screen_sync.restore_template",
        ) not in incompatible_layout.operations:
            raise AssertionError("Panel did not show restore for an incompatible source")

        controller = addon.get_bridge_controller()
        controller.start()
        addon.mark_bridge_started()
        if not addon.is_bridge_running():
            raise AssertionError("Restore fixture did not start the bridge")

        restore_result = bpy.ops.screen_sync.restore_template()
        if restore_result != {"FINISHED"}:
            raise AssertionError(f"Restore did not finish: {restore_result}")
        if addon.is_bridge_running() or controller._is_running():
            raise AssertionError("Restore did not stop the bridge")
        if controller._session_token is not None or controller.pop_payload() is not None:
            raise AssertionError("Restore did not clear bridge session state")
        restored_source = bpy.data.objects.get(SOURCE_OBJECT_NAME)
        if restored_source is None or restored_source is incompatible_source:
            raise AssertionError("Restore did not install a fresh template source")
        if "__ScreenSyncBackup_" not in incompatible_source.name:
            raise AssertionError("Restore did not preserve a named backup source")
        if (
            incompatible_source.name not in scene.screen_sync_last_message
            or TEMPLATE_VERSION not in scene.screen_sync_last_message
        ):
            raise AssertionError("Restore message omitted its backup or template version")
        validate_source_contract()
        if bpy.ops.screen_sync.restore_template.poll():
            raise AssertionError("Restore remains available after a successful restore")
        restored_layout = _PanelLayout()
        addon.SCREEN_SYNC_PT_main.draw(
            SimpleNamespace(layout=restored_layout),
            bpy.context,
        )
        if ("operator", "screen_sync.restore_template") in restored_layout.operations:
            raise AssertionError("Panel showed restore for a valid template")

        addon._load_pre_handler(None)
        if bpy.data.objects.get(SOURCE_OBJECT_NAME) is not restored_source:
            raise AssertionError("load_pre removed the appended template resources")

        descriptor, output_name = tempfile.mkstemp(
            prefix="screen-sync-task-3-restore-",
            suffix=".blend",
        )
        os.close(descriptor)
        output_path = Path(output_name)
        try:
            save_result = bpy.ops.wm.save_as_mainfile(
                filepath=str(output_path),
                check_existing=False,
            )
            if save_result != {"FINISHED"}:
                raise AssertionError(f"Restore fixture save failed: {save_result}")
            bpy.ops.wm.open_mainfile(filepath=str(output_path))
            reopened_source = bpy.data.objects.get(SOURCE_OBJECT_NAME)
            if reopened_source is None or reopened_source.library is not None:
                raise AssertionError("Reopened restore fixture lost editable resources")
            validate_source_contract()
        finally:
            output_path.unlink(missing_ok=True)
    finally:
        addon.unregister()


def _assert_addon_registration_and_lifecycle():
    import figma_screen_sync as addon
    import figma_screen_sync.bridge as bridge
    import figma_screen_sync.operators as operators

    if "screen_service" in Path(bridge.__file__).read_text(encoding="utf-8"):
        raise AssertionError("The networking module must not import screen_service")

    _assert_partial_register_rolls_back(addon)
    addon.register()
    other_scene = bpy.data.scenes.new("Screen Sync Lifecycle Status")
    try:
        for operator_id in (
            "screen_sync.start_bridge",
            "screen_sync.stop_bridge",
            "screen_sync.import_image",
            "screen_sync.restore_template",
            "screen_sync.spawn_device",
        ):
            category, name = operator_id.split(".", maxsplit=1)
            if not hasattr(getattr(bpy.ops, category), name):
                raise AssertionError(f"Missing registered operator: {operator_id}")
        if getattr(bpy.types, "SCREEN_SYNC_OT_restore_template", None) is None:
            raise AssertionError("Missing registered restore operator class")
        if getattr(bpy.types, "SCREEN_SYNC_OT_spawn_device", None) is None:
            raise AssertionError("Missing registered Spawn Device operator class")
        if getattr(bpy.types, "SCREEN_SYNC_PT_main", None) is None:
            raise AssertionError("Missing registered Screen Sync panel")
        if not bpy.app.timers.is_registered(addon._main_thread_timer):
            raise AssertionError("Missing persistent Screen Sync main-thread timer")
        timer = addon._main_thread_timer
        load_handler = _require_registered_load_handler(addon)
        exit_handler = _require_registered_exit_handler(addon)
        selection_handler = _require_registered_device_selection_handler()
        addon.register()
        if not bpy.app.timers.is_registered(timer):
            raise AssertionError("Repeated registration removed the timer")
        if _require_registered_load_handler(addon) is not load_handler:
            raise AssertionError("Repeated registration replaced the load_pre handler")
        if _require_registered_exit_handler(addon) is not exit_handler:
            raise AssertionError("Repeated registration replaced the exit_pre handler")
        if (
            _require_registered_device_selection_handler()
            is not selection_handler
        ):
            raise AssertionError(
                "Repeated registration replaced the device selection handler"
            )
        import_operator = bpy.ops.screen_sync.import_image.get_rna_type()
        if import_operator.properties["filter_glob"].default != "*.png;*.jpg;*.jpeg":
            raise AssertionError("Local image operator is missing the required file filter")

        scene = bpy.context.scene
        for target_scene in (scene, other_scene):
            for property_name in SCENE_PROPERTY_NAMES:
                if not hasattr(target_scene, property_name):
                    raise AssertionError(
                        f"Missing registered scene property: {property_name}"
                    )

        for operator_class in (
            addon.SCREEN_SYNC_OT_start_bridge,
            addon.SCREEN_SYNC_OT_stop_bridge,
            addon.SCREEN_SYNC_OT_import_image,
            addon.SCREEN_SYNC_OT_spawn_device,
        ):
            if not operator_class.poll(bpy.context) or operator_class.poll(None):
                raise AssertionError(f"Invalid poll guard: {operator_class.bl_idname}")

        _assert_failed_start_does_not_start_bridge(addon, operators, scene)

        result = bpy.ops.screen_sync.start_bridge()
        if "FINISHED" not in result:
            raise AssertionError(f"Start bridge did not finish: {result}")
        if not addon.is_bridge_running():
            raise AssertionError("Start bridge did not start the controller")
        for target_scene in (scene, other_scene):
            if target_scene.screen_sync_connection_status != "Waiting for Figma":
                raise AssertionError("Start bridge did not set every scene waiting")

        original_ensure_template_resources = operators.ensure_template_resources

        def reject_reinitialization():
            raise AssertionError("Repeated start initialized template resources")

        operators.ensure_template_resources = reject_reinitialization
        try:
            result = bpy.ops.screen_sync.start_bridge()
            if "FINISHED" not in result:
                raise AssertionError(f"Repeated start did not finish: {result}")
        finally:
            operators.ensure_template_resources = original_ensure_template_resources
        if scene.screen_sync_connection_status != "Waiting for Figma":
            raise AssertionError("Repeated start changed the connection status")

        controller = addon.get_bridge_controller()
        pending_load_payload = _payload("load:pending", "Pending Before Load")
        if not controller._enqueue_payload(pending_load_payload):
            raise AssertionError("Bridge did not accept pending pre-load work")
        active_port = controller.port
        load_handler(None)
        if addon.is_bridge_running():
            raise AssertionError("load_pre handler left the bridge marked active")
        if controller._is_running():
            raise AssertionError("load_pre handler left the bridge server running")
        if controller._session_token is not None:
            raise AssertionError("load_pre handler retained the bridge session token")
        if controller.pop_payload() is not None:
            raise AssertionError("load_pre handler retained queued screen work")
        for target_scene in (scene, other_scene):
            if target_scene.screen_sync_connection_status != "Disconnected":
                raise AssertionError("load_pre handler did not clear scene status")
        _assert_endpoint_closed(active_port)
        addon._main_thread_timer()
        if _screen_for_node("load:pending") is not None:
            raise AssertionError("load_pre handler allowed queued work after file load")

        restart_after_load = bpy.ops.screen_sync.start_bridge()
        if "FINISHED" not in restart_after_load or not addon.is_bridge_running():
            raise AssertionError("Bridge did not restart after simulated file load")

        server_thread = controller._thread
        exit_handler(None)
        if addon.is_bridge_running() or controller._server is not None:
            raise AssertionError("exit_pre left the bridge running")
        if server_thread is not None and server_thread.is_alive():
            raise AssertionError("exit_pre left the server thread alive")
        if controller._session_token is not None or controller.pop_payload() is not None:
            raise AssertionError("exit_pre retained session or queued work")
        exit_handler(None)
        if addon.is_bridge_running():
            raise AssertionError("Repeated exit_pre changed stopped state")

        original_stop_bridge = addon.stop_bridge
        addon.stop_bridge = lambda: (_ for _ in ()).throw(
            RuntimeError("controlled exit cleanup failure")
        )
        try:
            exit_handler(None)
        finally:
            addon.stop_bridge = original_stop_bridge

        restart_after_exit = bpy.ops.screen_sync.start_bridge()
        if "FINISHED" not in restart_after_exit or not addon.is_bridge_running():
            raise AssertionError("Bridge did not restart after simulated application exit")

        client = socket.create_connection(("127.0.0.1", controller.port), timeout=1)
        try:
            client.sendall(
                b"POST /v1/screens HTTP/1.1\r\n"
                b"Host: 127.0.0.1\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: 1000\r\n"
                b"\r\n"
                b"{"
            )
            deadline = time.monotonic() + 1
            while (
                not controller._active_connections
                and time.monotonic() < deadline
            ):
                time.sleep(0.01)
            if not controller._active_connections:
                raise AssertionError("Incomplete request was not registered")
            exit_handler(None)
            if controller._active_connections:
                raise AssertionError("exit_pre retained an incomplete request")
        finally:
            client.close()

        restart_after_incomplete_request = bpy.ops.screen_sync.start_bridge()
        if (
            "FINISHED" not in restart_after_incomplete_request
            or not addon.is_bridge_running()
        ):
            raise AssertionError(
                "Bridge did not restart after incomplete-request shutdown"
            )

        first_payload = _payload("timer:1", "Timer First")
        second_payload = _payload("timer:2", "Timer Second")
        if not controller._enqueue_payload(first_payload):
            raise AssertionError("Bridge did not accept the first timer payload")
        if not controller._enqueue_payload(second_payload):
            raise AssertionError("Bridge did not accept the second timer payload")
        if addon._main_thread_timer() != 0.2:
            raise AssertionError("Registered timer must run again after 0.2 seconds")

        first_screen = _screen_for_node("timer:1")
        if first_screen is None:
            raise AssertionError("Main-thread timer did not create the first screen")
        if _screen_for_node("timer:2") is not None:
            raise AssertionError("Main-thread timer drained more than one payload")

        bpy.context.view_layer.objects.active = first_screen
        first_screen.select_set(True)
        _assert_panel_draw(addon)
        scene.screen_sync_lock_physical_size = True
        if not first_screen["screen_sync_lock_physical_size"]:
            raise AssertionError("Lock control did not update the active linked screen")
        first_size = _dimensions(first_screen)

        import_result = bpy.ops.screen_sync.import_image(filepath=str(IMAGE_FIXTURE))
        if "FINISHED" not in import_result:
            raise AssertionError(f"Local image import did not finish: {import_result}")
        imported_screen = bpy.context.view_layer.objects.active
        if imported_screen.get("screen_sync_source_kind") != "local":
            raise AssertionError("Local image operator did not create a local screen")
        if imported_screen.get("screen_sync_lock_physical_size"):
            raise AssertionError("Local image import incorrectly applied the active lock")
        if not scene.screen_sync_import_path:
            raise AssertionError("Local image import did not persist its selected path")

        original_import_local_image = operators.import_local_image

        def fail_if_called(_filepath):
            raise AssertionError("Unsupported extension reached screen_service")

        operators.import_local_image = fail_if_called
        try:
            try:
                unsupported_result = bpy.ops.screen_sync.import_image(
                    filepath=str(IMAGE_FIXTURE.with_suffix(".gif"))
                )
            except RuntimeError as error:
                if "Choose a PNG or JPG image to import" not in str(error):
                    raise AssertionError(
                        "Unsupported image extension raised the wrong operator error"
                    ) from error
            else:
                if "CANCELLED" not in unsupported_result:
                    raise AssertionError("Unsupported image extension did not cancel")
        finally:
            operators.import_local_image = original_import_local_image
        if "PNG or JPG" not in scene.screen_sync_last_message:
            raise AssertionError("Unsupported image extension was not reported")

        addon._main_thread_timer()
        if _screen_for_node("timer:2") is None:
            raise AssertionError("Second timer pass did not create the queued screen")

        if not controller._enqueue_payload(
            _payload("timer:1", "Timer First Updated", width_px=640, height_px=360)
        ):
            raise AssertionError("Bridge did not accept the locked update payload")
        addon._main_thread_timer()
        if _dimensions(first_screen) != first_size:
            raise AssertionError("Locked screen changed physical dimensions on update")

        stopped_payload = _payload("timer:stopped", "Stopped Timer")
        if not controller._enqueue_payload(stopped_payload):
            raise AssertionError("Bridge did not accept the pending stop payload")
        result = bpy.ops.screen_sync.stop_bridge()
        if "FINISHED" not in result:
            raise AssertionError(f"Stop bridge did not finish: {result}")
        if addon.is_bridge_running():
            raise AssertionError("Stop bridge did not stop the controller")
        addon._main_thread_timer()
        if _screen_for_node("timer:stopped") is not None:
            raise AssertionError("Stopped bridge timer processed a pending payload")
        if controller.pop_payload() is not None:
            raise AssertionError("Stopped bridge retained a pending payload")
        for target_scene in (scene, other_scene):
            if target_scene.screen_sync_connection_status != "Disconnected":
                raise AssertionError("Stop bridge did not disconnect every scene")

        repeated_stop_result = bpy.ops.screen_sync.stop_bridge()
        if "FINISHED" not in repeated_stop_result:
            raise AssertionError(f"Repeated stop did not finish: {repeated_stop_result}")

        restart_result = bpy.ops.screen_sync.start_bridge()
        if "FINISHED" not in restart_result or not addon.is_bridge_running():
            raise AssertionError("Bridge did not restart before add-on unregister")
        addon._main_thread_timer()
        if _screen_for_node("timer:stopped") is not None:
            raise AssertionError("Restart processed payload queued before disconnect")

        old_timer = addon._main_thread_timer
        old_load_handler = addon._load_pre_handler
        old_exit_handler = addon._exit_pre_handler
        old_selection_handler = selection_handler
        old_controller = addon.get_bridge_controller()
        addon = importlib.reload(addon)
        if old_controller._is_running():
            raise AssertionError("Reload did not stop the prior bridge controller")
        _assert_unregistered_addon_state(
            addon,
            old_timer,
            old_load_handler,
            old_exit_handler,
            old_selection_handler,
        )
        addon.register()
        if not bpy.app.timers.is_registered(addon._main_thread_timer):
            raise AssertionError("Reloaded add-on did not register its timer")
        for property_name in DEVICE_PROPERTY_NAMES:
            if not hasattr(bpy.context.scene, property_name):
                raise AssertionError(
                    f"Reloaded add-on lost scene property: {property_name}"
                )
        _require_registered_load_handler(addon)
        _require_registered_exit_handler(addon)
        _require_registered_device_selection_handler()
        if bpy.app.timers.is_registered(old_timer):
            raise AssertionError("Reload left a duplicate prior timer callback")
        if old_load_handler in bpy.app.handlers.load_pre:
            raise AssertionError("Reload left a duplicate prior load_pre handler")
        if old_exit_handler in bpy.app.handlers.exit_pre:
            raise AssertionError("Reload left a duplicate prior exit_pre handler")
    finally:
        addon.unregister()
        bpy.data.scenes.remove(other_scene, do_unlink=True)

    if addon.is_bridge_running():
        raise AssertionError("Add-on unregister did not stop the bridge")
    _assert_unregistered_addon_state(addon, addon._main_thread_timer)


def main():
    if str(ADDON_ROOT) not in sys.path:
        sys.path.insert(0, str(ADDON_ROOT))

    from figma_screen_sync.device_parameters import DeviceParameters

    if os.environ.get("SCREEN_SYNC_TASK_3_ONLY") == "1":
        _assert_device_property_bridge()
        print("SCREEN_SYNC_TASK_3_FOCUSED_PASS")
        return

    if os.environ.get("SCREEN_SYNC_TASK_4_ONLY") == "1":
        _assert_spawn_operator_and_curated_panel()
        print("SCREEN_SYNC_TASK_4_FOCUSED_PASS")
        return

    if os.environ.get("SCREEN_SYNC_FINAL_FIX_ONLY") == "1":
        _assert_v01c_source_requires_restore()
        _assert_v01c_generated_device_upgrade()
        _assert_device_parameter_writes_are_transactional()
        _assert_selected_device_mid_write_failure_is_atomic()
        _assert_all_creation_paths_place_exactly_once()
        _assert_all_creation_failures_are_atomic()
        _assert_local_import_cleans_image_after_parameter_read_failure()
        _assert_template_error_guidance_distinguishes_missing_library()
        print("SCREEN_SYNC_FINAL_FIX_FOCUSED_PASS")
        return

    if os.environ.get("SCREEN_SYNC_PNG_TRANSACTION_ONLY") == "1":
        _assert_fresh_create_texture_file_rollback()
        _assert_existing_update_texture_file_rollback()
        _assert_v01c_texture_file_rollback()
        _assert_superseded_image_cleanup_is_best_effort()
        _assert_superseded_image_predicate_is_best_effort()
        _assert_rollback_runs_when_new_image_cleanup_fails()
        _assert_missing_library_precedes_incompatible_source_guidance()
        print("SCREEN_SYNC_PNG_TRANSACTION_FOCUSED_PASS")
        return

    _assert_blank_start_initializes_template()
    _assert_template_resource_blank_initialization()
    _assert_template_resource_ensure_edge_cases()
    _assert_template_resource_restore_transactions()
    print(
        "SCREEN_SYNC_TASK_2_PASS "
        "scenarios=32 "
        "failure_injections=16 "
        "save_reopen=3 "
        "repeated_restores=2"
    )

    _assert_start_bridge_initializes_blank_file()
    _assert_blank_import_initializes_template()
    _assert_figma_textures_persist_beside_saved_blend()
    _assert_generated_screen_visibility()
    _assert_restore_operator_lifecycle_and_ui()
    _assert_device_property_bridge()
    _assert_spawn_operator_and_curated_panel()

    fixture_path = Path(os.environ["SCREEN_SYNC_BLEND_FIXTURE"])
    fixture_mtime_ns = fixture_path.stat().st_mtime_ns
    bpy.ops.wm.open_mainfile(filepath=str(fixture_path))
    project_directory = tempfile.TemporaryDirectory(
        prefix="screen-sync-integration-project-"
    )
    integration_project_path = (
        Path(project_directory.name) / "IntegrationProject.blend"
    )
    bpy.ops.wm.save_as_mainfile(
        filepath=str(integration_project_path),
        check_existing=False,
    )

    import figma_screen_sync.screen_service as screen_service
    from figma_screen_sync.naming import build_names
    from figma_screen_sync.screen_service import (
        ScreenSyncError,
        create_or_update_screen,
        import_local_image,
        validate_source_contract,
    )
    from figma_screen_sync.template_resources import restore_bundled_template

    restore_bundled_template()
    _assert_addon_registration_and_lifecycle()

    contract = validate_source_contract()
    source = bpy.data.objects["ScreenCreator_Base"]
    source_material = bpy.data.materials["CID_Screen"]
    if contract.source_object is not source:
        raise AssertionError("Source contract returned the wrong source object")
    if contract.source_material is not source_material:
        raise AssertionError("Source contract returned the wrong source material")
    if contract.modifier != source.modifiers["ScreenCreation"]:
        raise AssertionError("Source contract returned the wrong modifier")
    if contract.image_node.bl_idname != "ShaderNodeTexImage":
        raise AssertionError("Source contract returned the wrong image node")
    if not source_material.use_nodes:
        raise AssertionError("Source fixture material must use nodes")
    _assert_v01d_source_contract(contract)
    _assert_validation_requires_use_nodes(screen_service, ScreenSyncError)
    _assert_device_parameter_socket_errors_are_friendly()
    _assert_screen_service_runtime_annotations(screen_service)
    _assert_device_parameter_round_trip(source)
    _assert_direct_device_creation(screen_service, source)
    _assert_manual_device_rejects_cross_owned_image(screen_service)

    payload_a = _payload("1:2", "Primary Screen")
    payload_b = _payload("1:3", "Secondary Screen")
    screen_a = create_or_update_screen(payload_a)
    screen_b = create_or_update_screen(payload_b)

    if screen_a == screen_b:
        raise AssertionError("Figma identities created the same screen object")
    for screen in (screen_a, screen_b):
        width_mm, height_mm = _dimensions(screen)
        _assert_close(width_mm, 50.8)
        _assert_close(height_mm, 28.575)
    if _material(screen_a) == _material(screen_b):
        raise AssertionError("Generated screens share a material")
    if _image(screen_a) == _image(screen_b):
        raise AssertionError("Generated screens share an image")
    if not _image(screen_a).packed_file or not _image(screen_b).packed_file:
        raise AssertionError("Generated images must be packed")
    if any(slot.material == source_material for slot in screen_a.material_slots):
        raise AssertionError("Generated screen retains the source screen material")
    if not any(slot.material == source_material for slot in source.material_slots):
        raise AssertionError("Source object no longer references CID_Screen")
    if source.modifiers["ScreenCreation"].properties.inputs.Socket_16.value != source_material:
        raise AssertionError("Source modifier no longer references CID_Screen")
    if screen_a["screen_sync_file_key"] != "file-a":
        raise AssertionError("Generated screen is missing its Figma file key")
    if screen_a["screen_sync_node_id"] != "1:2":
        raise AssertionError("Generated screen is missing its Figma node id")
    if screen_a.get("screen_sync_generated_by") != "figma_screen_sync":
        raise AssertionError("Generated screen is missing its add-on marker")
    ownership_ids = set()
    for screen in (screen_a, screen_b):
        ownership_id = screen.get(OWNERSHIP_KEY)
        if not isinstance(ownership_id, str) or not ownership_id:
            raise AssertionError("Generated screen is missing its unique ownership marker")
        ownership_ids.add(ownership_id)
        material = _material(screen)
        image = _image(screen)
        if screen.get(GENERATED_MATERIAL_KEY) != material.name:
            raise AssertionError("Generated screen is missing its material name metadata")
        if screen.get(GENERATED_IMAGE_KEY) != image.name:
            raise AssertionError("Generated screen is missing its image name metadata")
        if material.get(OWNERSHIP_KEY) != ownership_id:
            raise AssertionError("Generated material does not share the screen ownership marker")
        if image.get(OWNERSHIP_KEY) != ownership_id:
            raise AssertionError("Generated image does not share the screen ownership marker")
    if len(ownership_ids) != 2:
        raise AssertionError("Generated screens reused an ownership marker")
    screen_a_ownership_id = screen_a[OWNERSHIP_KEY]

    owned_material_a = _material(screen_a)
    source_material_name = source_material.name
    source_image_before_reassignment = _image(source)
    inventory_before_reassignment = _inventory()
    screen_a.modifiers["ScreenCreation"].properties.inputs.Socket_16.value = source_material
    try:
        _assert_raises(
            lambda: create_or_update_screen(
                _payload("1:2", "Must Not Mutate CID Screen")
            ),
            ScreenSyncError,
            "generated material assignment",
        )
        if source_material.name != source_material_name:
            raise AssertionError("Rejected update renamed CID_Screen")
        if _image(source) != source_image_before_reassignment:
            raise AssertionError("Rejected update changed the CID_Screen image")
        if _inventory() != inventory_before_reassignment:
            raise AssertionError("Rejected CID_Screen update leaked datablocks")
    finally:
        screen_a.modifiers["ScreenCreation"].properties.inputs.Socket_16.value = (
            owned_material_a
        )

    owned_material_b = _material(screen_b)
    owned_image_a = _image(screen_a)
    owned_material_a_name = owned_material_a.name
    owned_image_a_name = owned_image_a.name
    inventory_before_shared_material = _inventory()
    screen_b.modifiers["ScreenCreation"].properties.inputs.Socket_16.value = (
        owned_material_a
    )
    try:
        _assert_raises(
            lambda: create_or_update_screen(
                _payload("1:2", "Must Not Update Shared Material")
            ),
            ScreenSyncError,
            "shared generated material",
        )
        if owned_material_a.name != owned_material_a_name:
            raise AssertionError("Rejected shared-material update renamed the material")
        if owned_image_a.name != owned_image_a_name:
            raise AssertionError("Rejected shared-material update renamed the image")
        if _image(screen_a) != owned_image_a:
            raise AssertionError("Rejected shared-material update replaced the image")
        if _inventory() != inventory_before_shared_material:
            raise AssertionError("Rejected shared-material update leaked datablocks")
    finally:
        screen_b.modifiers["ScreenCreation"].properties.inputs.Socket_16.value = (
            owned_material_b
        )

    generated_image_name = screen_a.pop(GENERATED_IMAGE_KEY)
    try:
        _assert_owned_update_rejected(
            screen_a,
            lambda: create_or_update_screen(
                _payload("1:2", "Must Reject Missing Image Metadata")
            ),
            ScreenSyncError,
            "generated image metadata",
        )
    finally:
        screen_a[GENERATED_IMAGE_KEY] = generated_image_name

    screen_a_ownership = screen_a[OWNERSHIP_KEY]
    screen_a[OWNERSHIP_KEY] = screen_b[OWNERSHIP_KEY]
    try:
        _assert_owned_update_rejected(
            screen_a,
            lambda: create_or_update_screen(
                _payload("1:2", "Must Reject Forged Screen Ownership")
            ),
            ScreenSyncError,
            "generated material ownership",
        )
    finally:
        screen_a[OWNERSHIP_KEY] = screen_a_ownership

    screen_a_image_name = screen_a[GENERATED_IMAGE_KEY]
    screen_a[GENERATED_IMAGE_KEY] = screen_b[GENERATED_IMAGE_KEY]
    try:
        _assert_owned_update_rejected(
            screen_a,
            lambda: create_or_update_screen(
                _payload("1:2", "Must Reject Forged Image Metadata")
            ),
            ScreenSyncError,
            "generated image ownership",
        )
    finally:
        screen_a[GENERATED_IMAGE_KEY] = screen_a_image_name

    screen_a_image = _image(screen_a)
    screen_a_image_ownership = screen_a_image[OWNERSHIP_KEY]
    screen_a_image[OWNERSHIP_KEY] = screen_b[OWNERSHIP_KEY]
    try:
        _assert_owned_update_rejected(
            screen_a,
            lambda: create_or_update_screen(
                _payload("1:2", "Must Reject Forged Image Ownership")
            ),
            ScreenSyncError,
            "generated image ownership",
        )
    finally:
        screen_a_image[OWNERSHIP_KEY] = screen_a_image_ownership

    superseded_image_pointer = _image(screen_a).as_pointer()
    source_image = _image(source)
    source_image_pointer = source_image.as_pointer() if source_image is not None else None
    source_dimensions = _dimensions(source)
    identity_keys = (
        "screen_sync_file_key",
        "screen_sync_node_id",
        "screen_sync_generated_by",
    )
    source_identity = {key: source.get(key) for key in identity_keys}
    unrelated = bpy.data.objects.new("Unrelated Figma Collision", None)
    source.users_collection[0].objects.link(unrelated)
    source["screen_sync_file_key"] = "file-a"
    source["screen_sync_node_id"] = "1:2"
    source["screen_sync_generated_by"] = "figma_screen_sync"
    unrelated["screen_sync_file_key"] = "file-a"
    unrelated["screen_sync_node_id"] = "1:2"
    try:
        collision_updated_screen_a = create_or_update_screen(
            _payload("1:2", "Primary Screen Collision")
        )
    finally:
        _restore_properties(source, source_identity)
        _remove_test_object(unrelated)
    if collision_updated_screen_a != screen_a:
        raise AssertionError("Generated screen lookup selected a template or unrelated object")
    if _dimensions(source) != source_dimensions:
        raise AssertionError("Template dimensions changed during generated screen update")
    source_image = _image(source)
    if (source_image.as_pointer() if source_image is not None else None) != source_image_pointer:
        raise AssertionError("Template image changed during generated screen update")
    if any(image.as_pointer() == superseded_image_pointer for image in bpy.data.images):
        raise AssertionError("Superseded generated image was not removed")

    duplicate_screen = screen_a.copy()
    duplicate_mesh = screen_a.data.copy()
    duplicate_screen.data = duplicate_mesh
    source.users_collection[0].objects.link(duplicate_screen)
    try:
        _assert_raises(
            lambda: create_or_update_screen(_payload("1:2", "Duplicate Identity")),
            ScreenSyncError,
            "duplicate generated Figma identity",
        )
    finally:
        _remove_test_object(duplicate_screen)

    inventory_before_rollback = _inventory()
    original_activate = screen_service._activate

    def fail_after_datablock_creation(_screen):
        raise RuntimeError("controlled activation failure")

    screen_service._activate = fail_after_datablock_creation
    try:
        _assert_raises(
            lambda: create_or_update_screen(_payload("1:4", "Rollback Screen")),
            RuntimeError,
            "controlled activation failure",
        )
    finally:
        screen_service._activate = original_activate
    inventory_after_rollback = _inventory()
    if inventory_after_rollback != inventory_before_rollback:
        differences = {
            kind: {
                "added": [
                    (datablock.name, datablock.users)
                    for datablock in getattr(bpy.data, kind)
                    if datablock.as_pointer()
                    in inventory_after_rollback[kind] - inventory_before_rollback[kind]
                ],
                "removed": sorted(
                    inventory_before_rollback[kind] - inventory_after_rollback[kind]
                ),
            }
            for kind in inventory_before_rollback
            if inventory_after_rollback[kind] != inventory_before_rollback[kind]
        }
        raise AssertionError(f"Failed screen creation leaked datablocks: {differences}")

    screen_a.hide_viewport = True
    screen_a.hide_render = True
    screen_service._activate = fail_after_datablock_creation
    try:
        _assert_raises(
            lambda: create_or_update_screen(
                _payload("1:2", "Visibility Rollback Screen")
            ),
            RuntimeError,
            "controlled activation failure",
        )
    finally:
        screen_service._activate = original_activate
    if not screen_a.hide_viewport or not screen_a.hide_render:
        raise AssertionError(
            "Failed screen update did not restore prior visibility flags"
        )

    resized_payload_a = _payload(
        "1:2",
        "Primary Screen Revised",
        width_px=640,
        height_px=360,
    )
    updated_screen_a = create_or_update_screen(resized_payload_a)
    if updated_screen_a != screen_a:
        raise AssertionError("Figma update did not reuse the existing screen object")
    width_mm, height_mm = _dimensions(screen_a)
    _assert_close(width_mm, 101.6)
    _assert_close(height_mm, 57.15)
    updated_names = build_names("Primary Screen Revised", 640, 360, 101.6, 57.15)
    if screen_a.name != updated_names.object_name:
        raise AssertionError("Updated screen object name is stale")
    if _material(screen_a).name != updated_names.material_name:
        raise AssertionError("Updated screen material name is stale")
    if _image(screen_a).name != updated_names.image_name:
        raise AssertionError("Updated screen image name is stale")
    if screen_a.get(GENERATED_MATERIAL_KEY) != _material(screen_a).name:
        raise AssertionError("Updated material name metadata is stale")
    if screen_a.get(GENERATED_IMAGE_KEY) != _image(screen_a).name:
        raise AssertionError("Updated image name metadata is stale")
    if screen_a.get(OWNERSHIP_KEY) != screen_a_ownership_id:
        raise AssertionError("Normal update changed the screen ownership marker")
    if _material(screen_a).get(OWNERSHIP_KEY) != screen_a_ownership_id:
        raise AssertionError("Normal update changed material ownership")
    if _image(screen_a).get(OWNERSHIP_KEY) != screen_a_ownership_id:
        raise AssertionError("Normal update did not own the replacement image")

    locked_payload_a = _payload(
        "1:2",
        "Primary Screen Locked",
        width_px=1280,
        height_px=720,
    )
    locked_screen_a = create_or_update_screen(locked_payload_a, lock_physical_size=True)
    if locked_screen_a != screen_a:
        raise AssertionError("Locked Figma update did not reuse the existing screen")
    width_mm, height_mm = _dimensions(screen_a)
    _assert_close(width_mm, 101.6)
    _assert_close(height_mm, 57.15)
    if not screen_a["screen_sync_lock_physical_size"]:
        raise AssertionError("Locked Figma screen did not persist its size lock")

    local_screen = import_local_image(str(IMAGE_FIXTURE))
    if local_screen == source:
        raise AssertionError("Local image import returned the source object")
    width_mm, height_mm = _dimensions(local_screen)
    _assert_close(width_mm, 50.8)
    _assert_close(height_mm, 28.575)
    if not _image(local_screen).packed_file:
        raise AssertionError("Imported local image must be packed")

    saved_screen_name = screen_a.name
    descriptor, output_name = tempfile.mkstemp(prefix="screen-sync-task-3-", suffix=".blend")
    os.close(descriptor)
    output_path = Path(output_name)
    try:
        save_result = bpy.ops.wm.save_as_mainfile(
            filepath=str(output_path),
            check_existing=False,
        )
        if "FINISHED" not in save_result:
            raise AssertionError(f"Save operator did not finish: {save_result}")
        if output_path.stat().st_size <= 1024:
            raise AssertionError("Saved blend file is unexpectedly small")
        bpy.ops.wm.open_mainfile(filepath=str(output_path))
        reopened_screen = bpy.data.objects.get(saved_screen_name)
        if reopened_screen is None:
            raise AssertionError("Saved blend file is missing the generated screen")
        reopened_image = _image(reopened_screen)
        if reopened_image is None or not reopened_image.packed_file:
            raise AssertionError("Reopened generated image is not packed")
        if fixture_path.stat().st_mtime_ns != fixture_mtime_ns:
            raise AssertionError("Integration modified the supplied source blend file")
    finally:
        output_path.unlink(missing_ok=True)

    project_directory.cleanup()
    print("SCREEN_SYNC_BLENDER_INTEGRATION_PASS")


if __name__ == "__main__":
    main()
