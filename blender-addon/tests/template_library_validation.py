from pathlib import Path
from base64 import b64decode
from collections import deque
import importlib.util
import os
import sys
import tempfile

import bpy


ADDON_ROOT = Path(__file__).resolve().parents[1]
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from template_contract_manifest import (
    SHIPPED_DATABLOCK_NAMES,
    validate_dependency_topology,
    validate_interface_manifest,
    validate_modifier_defaults,
    validate_shipped_datablocks_local_editable,
)


REQUIRED_OBJECTS = {"ScreenCreator_Base"}
REQUIRED_MATERIALS = {"CID_Screen", "CID_Body", "CID_ScreenBevel.001"}
REQUIRED_NODE_GROUP = "ScreenCreator"
REQUIRED_COLLECTION = "Screen Sync Resources"
REQUIRED_VERSION = "1.1.0"
VERSION_PROPERTY = "screen_sync_template_version"
TEST_MODE_ENV = "SCREEN_SYNC_TEMPLATE_LIBRARY_TEST_MODE"
EXPECTED_OBJECT_NAMES = set(SHIPPED_DATABLOCK_NAMES["objects"])
EXPECTED_COLLECTION_NAMES = set(SHIPPED_DATABLOCK_NAMES["collections"])
EXPECTED_MESH_NAMES = set(SHIPPED_DATABLOCK_NAMES["meshes"])
EXPECTED_MATERIAL_NAMES = set(SHIPPED_DATABLOCK_NAMES["materials"])
EXPECTED_NODE_GROUP_NAMES = set(SHIPPED_DATABLOCK_NAMES["node_groups"])
EXPECTED_IMAGE_NAMES = set(SHIPPED_DATABLOCK_NAMES["images"])


def _load_builder_module():
    builder_path = Path(__file__).resolve().parents[1] / "scripts" / "build_template_library.py"
    module_spec = importlib.util.spec_from_file_location(
        "screen_sync_template_library_builder", builder_path
    )
    assert module_spec is not None and module_spec.loader is not None
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return module


def _expect_runtime_error(operation) -> None:
    try:
        operation()
    except RuntimeError:
        return
    raise AssertionError("Expected RuntimeError")


def _assert_path_aliases_are_refused() -> None:
    builder = _load_builder_module()
    original_source = os.environ.get("SCREEN_SYNC_SOURCE_BLEND")
    original_output = os.environ.get("SCREEN_SYNC_TEMPLATE_LIBRARY")
    try:
        with tempfile.TemporaryDirectory() as temporary_directory:
            source_path = Path(temporary_directory) / "source.blend"
            hard_link_path = Path(temporary_directory) / "output.blend"
            source_path.write_bytes(b"source")

            os.environ["SCREEN_SYNC_SOURCE_BLEND"] = str(source_path)
            os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"] = str(source_path)
            _expect_runtime_error(builder._configured_paths)

            os.link(source_path, hard_link_path)
            assert os.path.samefile(source_path, hard_link_path)
            os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"] = str(hard_link_path)
            _expect_runtime_error(builder._configured_paths)
    finally:
        if original_source is None:
            os.environ.pop("SCREEN_SYNC_SOURCE_BLEND", None)
        else:
            os.environ["SCREEN_SYNC_SOURCE_BLEND"] = original_source
        if original_output is None:
            os.environ.pop("SCREEN_SYNC_TEMPLATE_LIBRARY", None)
        else:
            os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"] = original_output


def _assert_all_file_backed_images_are_packed() -> None:
    builder = _load_builder_module()
    png_bytes = b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/"
        "fpepkAAAAABJRU5ErkJggg=="
    )
    with tempfile.TemporaryDirectory() as temporary_directory:
        image_path = Path(temporary_directory) / "unreachable.png"
        image_path.write_bytes(png_bytes)
        image = bpy.data.images.load(str(image_path), check_existing=False)
        assert image.source == "FILE"
        assert image.packed_file is None

        pack_all_images = getattr(builder, "_pack_file_backed_images", lambda: None)
        pack_all_images()

        assert image.packed_file is not None, "Unreachable file image was not packed"


def _assert_validation_rejects_unreachable_material() -> None:
    library_path = Path(os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"]).resolve()
    assert library_path.is_file(), library_path
    original_output = os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"]
    try:
        with tempfile.TemporaryDirectory() as temporary_directory:
            invalid_library_path = Path(temporary_directory) / "invalid_library.blend"
            bpy.ops.wm.open_mainfile(filepath=str(library_path), load_ui=False)
            unexpected_material = bpy.data.materials.new("Unexpected Material")
            unexpected_material.use_fake_user = True
            bpy.ops.wm.save_as_mainfile(
                filepath=str(invalid_library_path), check_existing=False
            )

            os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"] = str(invalid_library_path)
            try:
                main()
            except AssertionError as error:
                assert "materials" in str(error).lower()
            else:
                raise AssertionError("Validation accepted an unreachable material")
    finally:
        os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"] = original_output


def _assert_late_validation_preserves_final_library() -> None:
    builder = _load_builder_module()
    source_path = Path(os.environ["SCREEN_SYNC_SOURCE_BLEND"]).resolve()
    source_before = source_path.stat()
    original_source = os.environ.get("SCREEN_SYNC_SOURCE_BLEND")
    original_output = os.environ.get("SCREEN_SYNC_TEMPLATE_LIBRARY")
    original_validator = builder._validate_written_library

    def fail_late_validation(_output_path: Path) -> tuple[str, ...]:
        raise RuntimeError("Forced late validation failure")

    try:
        with tempfile.TemporaryDirectory() as temporary_directory:
            final_path = Path(temporary_directory) / "screen_creator_library.blend"
            previous_bytes = b"previous final library bytes"
            final_path.write_bytes(previous_bytes)
            os.environ["SCREEN_SYNC_SOURCE_BLEND"] = str(source_path)
            os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"] = str(final_path)
            builder._validate_written_library = fail_late_validation

            _expect_runtime_error(builder.main)

            source_after = source_path.stat()
            assert source_after.st_ino == source_before.st_ino
            assert source_after.st_mtime_ns == source_before.st_mtime_ns
            assert final_path.read_bytes() == previous_bytes, (
                "Late validation replaced the previous final library"
            )
            assert not list(temporary_directory_path for temporary_directory_path in Path(
                temporary_directory
            ).glob(".screen_creator_library.*.blend"))
    finally:
        builder._validate_written_library = original_validator
        if original_source is None:
            os.environ.pop("SCREEN_SYNC_SOURCE_BLEND", None)
        else:
            os.environ["SCREEN_SYNC_SOURCE_BLEND"] = original_source
        if original_output is None:
            os.environ.pop("SCREEN_SYNC_TEMPLATE_LIBRARY", None)
        else:
            os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"] = original_output


def _write_source_copy_with_resource_collection(
    source_path: Path, destination_path: Path, include_template_object: bool
) -> None:
    bpy.ops.wm.open_mainfile(filepath=str(source_path), load_ui=False)
    template_object = bpy.data.objects["ScreenCreator_Base"]
    resource_collection = bpy.data.collections.new(REQUIRED_COLLECTION)
    bpy.context.scene.collection.children.link(resource_collection)
    if include_template_object:
        resource_collection.objects.link(template_object)
    bpy.ops.wm.save_as_mainfile(filepath=str(destination_path), check_existing=False)


def _assert_source_collection_is_refused_or_reused_cleanly() -> None:
    builder = _load_builder_module()
    source_path = Path(os.environ["SCREEN_SYNC_SOURCE_BLEND"]).resolve()
    original_source = os.environ.get("SCREEN_SYNC_SOURCE_BLEND")
    original_output = os.environ.get("SCREEN_SYNC_TEMPLATE_LIBRARY")
    try:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            conflicting_source_path = temporary_root / "conflicting_source.blend"
            conflicting_output_path = temporary_root / "conflicting_output.blend"
            conflicting_output_path.write_bytes(b"previous final library bytes")
            _write_source_copy_with_resource_collection(
                source_path, conflicting_source_path, include_template_object=False
            )
            os.environ["SCREEN_SYNC_SOURCE_BLEND"] = str(conflicting_source_path)
            os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"] = str(conflicting_output_path)
            try:
                builder.main()
            except RuntimeError as error:
                assert "conflicting resource collection" in str(error).lower()
            else:
                raise AssertionError("Builder accepted a conflicting source collection")
            assert conflicting_output_path.read_bytes() == b"previous final library bytes"

            clean_source_path = temporary_root / "clean_source.blend"
            clean_output_path = temporary_root / "clean_output.blend"
            _write_source_copy_with_resource_collection(
                source_path, clean_source_path, include_template_object=True
            )
            os.environ["SCREEN_SYNC_SOURCE_BLEND"] = str(clean_source_path)
            os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"] = str(clean_output_path)
            builder.main()
            assert clean_output_path.is_file()
    finally:
        if original_source is None:
            os.environ.pop("SCREEN_SYNC_SOURCE_BLEND", None)
        else:
            os.environ["SCREEN_SYNC_SOURCE_BLEND"] = original_source
        if original_output is None:
            os.environ.pop("SCREEN_SYNC_TEMPLATE_LIBRARY", None)
        else:
            os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"] = original_output


def _assert_builder_rejects_mutated_library(
    builder, library_path: Path, mutate_library
) -> None:
    with tempfile.TemporaryDirectory() as temporary_directory:
        invalid_library_path = Path(temporary_directory) / "invalid_library.blend"
        bpy.ops.wm.open_mainfile(filepath=str(library_path), load_ui=False)
        mutate_library()
        bpy.ops.wm.save_as_mainfile(
            filepath=str(invalid_library_path), check_existing=False
        )
        _expect_runtime_error(
            lambda: builder._validate_written_library(invalid_library_path)
        )


def _assert_builder_rejects_complete_interface_drift() -> None:
    builder = _load_builder_module()
    library_path = Path(os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"]).resolve()

    def add_extra_socket() -> None:
        bpy.data.node_groups[REQUIRED_NODE_GROUP].interface.new_socket(
            name="Unexpected Input",
            in_out="INPUT",
            socket_type="NodeSocketFloat",
        )

    def add_extra_panel() -> None:
        bpy.data.node_groups[REQUIRED_NODE_GROUP].interface.new_panel(
            name="Unexpected Panel"
        )

    def reorder_width() -> None:
        interface = bpy.data.node_groups[REQUIRED_NODE_GROUP].interface
        interface.move(interface.items_tree["Socket_2"], len(interface.items_tree) - 1)

    def remove_geometry_output() -> None:
        interface = bpy.data.node_groups[REQUIRED_NODE_GROUP].interface
        interface.remove(interface.items_tree["Socket_1"])

    for mutate_library in (
        add_extra_socket,
        add_extra_panel,
        reorder_width,
        remove_geometry_output,
    ):
        _assert_builder_rejects_mutated_library(
            builder, library_path, mutate_library
        )


def _assert_builder_rejects_dependency_topology_drift() -> None:
    builder = _load_builder_module()
    library_path = Path(os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"]).resolve()

    def swap_modifier_material_assignments() -> None:
        inputs = bpy.data.objects["ScreenCreator_Base"].modifiers[
            "ScreenCreation"
        ].properties.inputs
        screen_bevel = inputs.Socket_14.value
        inputs.Socket_14.value = inputs.Socket_15.value
        inputs.Socket_15.value = screen_bevel

    def swap_image_node_assignments() -> None:
        nodes = bpy.data.node_groups["CRT/LCD Shader"].nodes
        crt_image = nodes["Image Texture"].image
        nodes["Image Texture"].image = nodes["Image Texture.001"].image
        nodes["Image Texture.001"].image = crt_image

    def swap_material_group_assignments() -> None:
        body_group = bpy.data.materials["CID_Body"].node_tree.nodes["Group"]
        screen_group = bpy.data.materials["CID_Screen"].node_tree.nodes["Group"]
        body_node_tree = body_group.node_tree
        body_group.node_tree = screen_group.node_tree
        screen_group.node_tree = body_node_tree

    for mutate_library in (
        swap_modifier_material_assignments,
        swap_image_node_assignments,
        swap_material_group_assignments,
    ):
        _assert_builder_rejects_mutated_library(
            builder, library_path, mutate_library
        )


def _assert_builder_rejects_non_metric_source() -> None:
    builder = _load_builder_module()
    source_path = Path(os.environ["SCREEN_SYNC_SOURCE_BLEND"]).resolve()
    original_source = os.environ.get("SCREEN_SYNC_SOURCE_BLEND")
    original_output = os.environ.get("SCREEN_SYNC_TEMPLATE_LIBRARY")
    try:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            invalid_source_path = temporary_root / "non_metric_source.blend"
            output_path = temporary_root / "output.blend"
            bpy.ops.wm.open_mainfile(filepath=str(source_path), load_ui=False)
            bpy.context.scene.unit_settings.system = "NONE"
            bpy.ops.wm.save_as_mainfile(
                filepath=str(invalid_source_path), check_existing=False
            )
            os.environ["SCREEN_SYNC_SOURCE_BLEND"] = str(invalid_source_path)
            os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"] = str(output_path)
            _expect_runtime_error(builder.main)
    finally:
        if original_source is None:
            os.environ.pop("SCREEN_SYNC_SOURCE_BLEND", None)
        else:
            os.environ["SCREEN_SYNC_SOURCE_BLEND"] = original_source
        if original_output is None:
            os.environ.pop("SCREEN_SYNC_TEMPLATE_LIBRARY", None)
        else:
            os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"] = original_output


def _run_regression_mode() -> bool:
    if os.environ.get(TEST_MODE_ENV) == "path-aliases":
        _assert_path_aliases_are_refused()
        print("SCREEN_SYNC_TEMPLATE_LIBRARY_PATH_ALIASES_PASS")
        return True
    if os.environ.get(TEST_MODE_ENV) == "pack-all-images":
        _assert_all_file_backed_images_are_packed()
        print("SCREEN_SYNC_TEMPLATE_LIBRARY_PACK_ALL_IMAGES_PASS")
        return True
    if os.environ.get(TEST_MODE_ENV) == "strict-validation":
        _assert_validation_rejects_unreachable_material()
        print("SCREEN_SYNC_TEMPLATE_LIBRARY_STRICT_VALIDATION_PASS")
        return True
    if os.environ.get(TEST_MODE_ENV) == "late-validation":
        _assert_late_validation_preserves_final_library()
        print("SCREEN_SYNC_TEMPLATE_LIBRARY_LATE_VALIDATION_PASS")
        return True
    if os.environ.get(TEST_MODE_ENV) == "source-collection":
        _assert_source_collection_is_refused_or_reused_cleanly()
        print("SCREEN_SYNC_TEMPLATE_LIBRARY_SOURCE_COLLECTION_PASS")
        return True
    if os.environ.get(TEST_MODE_ENV) == "full-interface":
        _assert_builder_rejects_complete_interface_drift()
        print("SCREEN_SYNC_TEMPLATE_LIBRARY_FULL_INTERFACE_PASS")
        return True
    if os.environ.get(TEST_MODE_ENV) == "dependency-topology":
        _assert_builder_rejects_dependency_topology_drift()
        print("SCREEN_SYNC_TEMPLATE_LIBRARY_DEPENDENCY_TOPOLOGY_PASS")
        return True
    if os.environ.get(TEST_MODE_ENV) == "source-units":
        _assert_builder_rejects_non_metric_source()
        print("SCREEN_SYNC_TEMPLATE_LIBRARY_SOURCE_UNITS_PASS")
        return True
    return False


def _load_template_library() -> Path:
    library_path = Path(os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"]).resolve()
    assert library_path.is_file(), f"Template library does not exist: {library_path}"
    bpy.ops.wm.open_mainfile(filepath=str(library_path), load_ui=False)
    return library_path


def _assert_resource_collection(template_object: bpy.types.Object) -> None:
    resource_collection = bpy.data.collections.get(REQUIRED_COLLECTION)
    assert resource_collection is not None, REQUIRED_COLLECTION
    assert resource_collection.get(VERSION_PROPERTY) == REQUIRED_VERSION
    assert set(resource_collection.objects.keys()) == EXPECTED_OBJECT_NAMES
    assert not any(
        collection.children.get(REQUIRED_COLLECTION) is resource_collection
        for collection in bpy.data.collections
    ), "Resource collection is not a root collection"
    assert template_object.get(VERSION_PROPERTY) == REQUIRED_VERSION
    assert {
        collection.name for collection in template_object.users_collection
    } == EXPECTED_COLLECTION_NAMES


def _assert_template_contract(template_object: bpy.types.Object) -> None:
    from figma_screen_sync.screen_service import validate_source_contract

    contract = validate_source_contract()
    assert contract.source_object == template_object
    assert template_object.hide_viewport is True
    assert template_object.hide_render is True


def _assert_v01d_interface(template_object: bpy.types.Object) -> None:
    modifier = template_object.modifiers["ScreenCreation"]
    validate_interface_manifest(modifier.node_group, AssertionError)
    validate_modifier_defaults(modifier, AssertionError)


def _assert_exact_artifact_names(
    artifact_type: str, actual_names: set[str], expected_names: set[str]
) -> None:
    if actual_names == expected_names:
        return
    missing_names = sorted(expected_names - actual_names)
    unexpected_names = sorted(actual_names - expected_names)
    raise AssertionError(
        f"Unexpected {artifact_type}: "
        f"missing={missing_names} unexpected={unexpected_names}"
    )


def _append_material(
    material: bpy.types.Material | None,
    materials: deque[bpy.types.Material],
    seen_materials: set[int],
) -> None:
    if material is not None and material.as_pointer() not in seen_materials:
        materials.append(material)


def _append_node_group(
    node_group: bpy.types.NodeTree | None,
    node_groups: deque[bpy.types.NodeTree],
    seen_node_groups: set[int],
) -> None:
    if node_group is not None and node_group.as_pointer() not in seen_node_groups:
        node_groups.append(node_group)


def _transitive_dependency_names(
    template_object: bpy.types.Object,
) -> dict[str, set[str]]:
    materials: deque[bpy.types.Material] = deque()
    node_groups: deque[bpy.types.NodeTree] = deque()
    seen_materials: set[int] = set()
    seen_node_groups: set[int] = set()
    material_names: set[str] = set()
    node_group_names: set[str] = set()
    image_names: set[str] = set()

    for material_slot in template_object.material_slots:
        _append_material(material_slot.material, materials, seen_materials)
    for modifier in template_object.modifiers:
        _append_node_group(
            getattr(modifier, "node_group", None), node_groups, seen_node_groups
        )

    while materials or node_groups:
        while materials:
            material = materials.popleft()
            material_pointer = material.as_pointer()
            if material_pointer in seen_materials:
                continue
            seen_materials.add(material_pointer)
            material_names.add(material.name)
            _append_node_group(material.node_tree, node_groups, seen_node_groups)

        node_group = node_groups.popleft()
        node_group_pointer = node_group.as_pointer()
        if node_group_pointer in seen_node_groups:
            continue
        seen_node_groups.add(node_group_pointer)
        if node_group.name in bpy.data.node_groups:
            node_group_names.add(node_group.name)

        for node in node_group.nodes:
            _append_node_group(
                getattr(node, "node_tree", None), node_groups, seen_node_groups
            )
            image = getattr(node, "image", None)
            if image is not None:
                image_names.add(image.name)
            for socket in node.inputs:
                material = getattr(socket, "default_value", None)
                if isinstance(material, bpy.types.Material):
                    _append_material(material, materials, seen_materials)

    return {
        "objects": {template_object.name},
        "meshes": {template_object.data.name},
        "materials": material_names,
        "node groups": node_group_names,
        "images": image_names,
    }


def _assert_complete_dependency_graph() -> None:
    _assert_exact_artifact_names(
        "objects", set(bpy.data.objects.keys()), EXPECTED_OBJECT_NAMES
    )
    _assert_exact_artifact_names(
        "collections", set(bpy.data.collections.keys()), EXPECTED_COLLECTION_NAMES
    )
    _assert_exact_artifact_names(
        "meshes", set(bpy.data.meshes.keys()), EXPECTED_MESH_NAMES
    )
    _assert_exact_artifact_names(
        "materials", set(bpy.data.materials.keys()), EXPECTED_MATERIAL_NAMES
    )
    _assert_exact_artifact_names(
        "node groups", set(bpy.data.node_groups.keys()), EXPECTED_NODE_GROUP_NAMES
    )
    _assert_exact_artifact_names(
        "images", set(bpy.data.images.keys()), EXPECTED_IMAGE_NAMES
    )

    template_object = bpy.data.objects["ScreenCreator_Base"]
    dependency_names = _transitive_dependency_names(template_object)
    _assert_exact_artifact_names(
        "reachable objects", dependency_names["objects"], EXPECTED_OBJECT_NAMES
    )
    _assert_exact_artifact_names(
        "reachable meshes", dependency_names["meshes"], EXPECTED_MESH_NAMES
    )
    _assert_exact_artifact_names(
        "reachable materials", dependency_names["materials"], EXPECTED_MATERIAL_NAMES
    )
    _assert_exact_artifact_names(
        "reachable node groups",
        dependency_names["node groups"],
        EXPECTED_NODE_GROUP_NAMES,
    )
    _assert_exact_artifact_names(
        "reachable images", dependency_names["images"], EXPECTED_IMAGE_NAMES
    )

    for image in bpy.data.images:
        assert image.source != "VIEWER", f"Unexpected viewer image: {image.name}"
        assert image.packed_file is not None, f"Unpacked image: {image.name}"
    validate_shipped_datablocks_local_editable(bpy, AssertionError)
    validate_dependency_topology(bpy, AssertionError)


def main() -> None:
    _load_template_library()

    template_object = bpy.data.objects["ScreenCreator_Base"]
    _assert_resource_collection(template_object)
    _assert_template_contract(template_object)
    _assert_v01d_interface(template_object)
    _assert_complete_dependency_graph()
    print("SCREEN_SYNC_TEMPLATE_LIBRARY_PASS")


if __name__ == "__main__":
    if not _run_regression_mode():
        main()
