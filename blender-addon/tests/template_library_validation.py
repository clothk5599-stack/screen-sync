from pathlib import Path
from base64 import b64decode
from collections import deque
import importlib.util
import os
import sys
import tempfile

import bpy


REQUIRED_OBJECTS = {"ScreenCreator_Base"}
REQUIRED_MATERIALS = {"CID_Screen", "CID_Body", "CID_ScreenBevel.001"}
REQUIRED_NODE_GROUP = "ScreenCreator"
REQUIRED_COLLECTION = "Screen Sync Resources"
REQUIRED_VERSION = "1.1.0"
VERSION_PROPERTY = "screen_sync_template_version"
TEST_MODE_ENV = "SCREEN_SYNC_TEMPLATE_LIBRARY_TEST_MODE"
EXPECTED_INPUTS = {
    "Socket_2": ("Width", "NodeSocketFloat"),
    "Socket_3": ("Height", "NodeSocketFloat"),
    "Socket_4": ("ScreenBevel", "NodeSocketFloat"),
    "Socket_5": ("Device_Tickness", "NodeSocketFloat"),
    "Socket_6": ("BevelAmount", "NodeSocketFloat"),
    "Socket_7": ("BevelSegments", "NodeSocketInt"),
    "Socket_8": ("BevelShape", "NodeSocketFloat"),
    "Socket_9": ("Device_ThicknessScale", "NodeSocketFloat"),
    "Socket_14": ("CIDScreenBevel", "NodeSocketMaterial"),
    "Socket_15": ("CIDBody", "NodeSocketMaterial"),
    "Socket_16": ("CIDScreen", "NodeSocketMaterial"),
    "Socket_17": ("Body_On/Off", "NodeSocketBool"),
    "Socket_18": ("ScreenBevel_On/Off", "NodeSocketBool"),
    "Socket_19": ("X/Y Vertices", "NodeSocketInt"),
    "Socket_24": ("CurveDeform", "NodeSocketObject"),
    "Socket_26": ("CurveDeform/On/Off", "NodeSocketBool"),
    "Socket_28": ("Axis", "NodeSocketVector"),
}
EXPECTED_DEFAULTS = {
    "Socket_2": 65.0,
    "Socket_3": 65.0,
    "Socket_4": 7.0,
    "Socket_5": 10.0,
    "Socket_6": 0.005,
    "Socket_7": 10,
    "Socket_8": 0.5,
    "Socket_9": 1.0,
    "Socket_19": 2,
    "Socket_24": None,
    "Socket_26": False,
    "Socket_28": (-1.0, 0.0, 0.0),
}
EXPECTED_OBJECT_NAMES = {"ScreenCreator_Base"}
EXPECTED_COLLECTION_NAMES = {"Screen Sync Resources"}
EXPECTED_MESH_NAMES = {"Plane"}
EXPECTED_MATERIAL_NAMES = {"CID_Body", "CID_Screen", "CID_ScreenBevel.001"}
EXPECTED_NODE_GROUP_NAMES = {
    ".sl_incompatible_render_engine",
    "COORD DETECT.064",
    "CRT/LCD Shader",
    "Curve Deform",
    "Pixelise",
    "Screen glass",
    "ScreenCreator",
    "brushed_metal",
    "normal_bake",
    "vector_detect.013",
    "wave glass",
}
EXPECTED_IMAGE_NAMES = {"pixel_LCD.png", "pixel_crt.jpg"}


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
    addon_root = Path(__file__).resolve().parents[1]
    if str(addon_root) not in sys.path:
        sys.path.insert(0, str(addon_root))

    from figma_screen_sync.screen_service import validate_source_contract

    contract = validate_source_contract()
    assert contract.source_object == template_object
    assert template_object.hide_viewport is True
    assert template_object.hide_render is True


def _assert_v01d_interface(template_object: bpy.types.Object) -> None:
    modifier = template_object.modifiers["ScreenCreation"]
    interface_items = modifier.node_group.interface.items_tree
    for socket_id, (expected_name, expected_type) in EXPECTED_INPUTS.items():
        socket = interface_items.get(socket_id)
        assert socket is not None, f"Missing interface input: {socket_id}"
        assert socket.in_out == "INPUT", socket_id
        assert socket.name == expected_name, socket_id
        assert socket.socket_type == expected_type, socket_id

    inputs = modifier.properties.inputs
    for socket_id, expected_value in EXPECTED_DEFAULTS.items():
        actual_value = getattr(inputs, socket_id).value
        if isinstance(expected_value, tuple):
            actual_value = tuple(actual_value)
        if isinstance(expected_value, float):
            assert abs(actual_value - expected_value) <= 0.00001, socket_id
        else:
            assert actual_value == expected_value, socket_id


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


def _assert_embedded_node_groups() -> None:
    for node_group in bpy.data.node_groups:
        assert node_group.library is None, f"Linked node group: {node_group.name}"
        assert node_group.is_editable, f"Read-only node group: {node_group.name}"


def main() -> None:
    _load_template_library()

    template_object = bpy.data.objects["ScreenCreator_Base"]
    _assert_resource_collection(template_object)
    _assert_template_contract(template_object)
    _assert_v01d_interface(template_object)
    _assert_complete_dependency_graph()
    _assert_embedded_node_groups()
    print("SCREEN_SYNC_TEMPLATE_LIBRARY_PASS")


if __name__ == "__main__":
    if not _run_regression_mode():
        main()
