from collections import deque
from pathlib import Path
import os
import sys
import tempfile

import bpy


ADDON_ROOT = Path(__file__).resolve().parents[1]
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from figma_screen_sync.constants import (
    RESOURCE_COLLECTION_NAME,
    SOURCE_OBJECT_NAME,
    TEMPLATE_VERSION,
)
from figma_screen_sync.screen_service import validate_source_contract
from template_contract_manifest import (
    SHIPPED_DATABLOCK_NAMES,
    validate_dependency_topology,
    validate_interface_manifest,
    validate_millimeter_semantics,
    validate_modifier_defaults,
    validate_shipped_datablocks_local_editable,
)


VERSION_PROPERTY = "screen_sync_template_version"
VIEWER_IMAGE_SOURCE = "VIEWER"
FILE_BACKED_IMAGE_SOURCES = {"FILE", "MOVIE", "SEQUENCE"}
EXPECTED_OBJECT_NAMES = set(SHIPPED_DATABLOCK_NAMES["objects"])
EXPECTED_COLLECTION_NAMES = set(SHIPPED_DATABLOCK_NAMES["collections"])
EXPECTED_MESH_NAMES = set(SHIPPED_DATABLOCK_NAMES["meshes"])
EXPECTED_MATERIAL_NAMES = set(SHIPPED_DATABLOCK_NAMES["materials"])
EXPECTED_NODE_GROUP_NAMES = set(SHIPPED_DATABLOCK_NAMES["node_groups"])
EXPECTED_IMAGE_NAMES = set(SHIPPED_DATABLOCK_NAMES["images"])


def _configured_paths() -> tuple[Path, Path]:
    source_path = Path(os.environ["SCREEN_SYNC_SOURCE_BLEND"]).resolve()
    output_path = Path(os.environ["SCREEN_SYNC_TEMPLATE_LIBRARY"]).resolve()
    if not source_path.is_file():
        raise FileNotFoundError(f"Source blend does not exist: {source_path}")
    if source_path == output_path or (
        output_path.exists() and os.path.samefile(source_path, output_path)
    ):
        raise RuntimeError("Source and template library paths must differ")
    return source_path, output_path


def _source_identity(source_path: Path) -> tuple[int, int, int]:
    source_stat = source_path.stat()
    return source_stat.st_dev, source_stat.st_ino, source_stat.st_mtime_ns


def _assert_source_unchanged(
    source_path: Path, source_identity_before: tuple[int, int, int]
) -> None:
    if _source_identity(source_path) != source_identity_before:
        raise RuntimeError("Source blend inode or timestamp changed during library build")


def _resource_collection(
    source_object: bpy.types.Object,
) -> bpy.types.Collection:
    existing_collection = bpy.data.collections.get(RESOURCE_COLLECTION_NAME)
    if existing_collection is None:
        resource_collection = bpy.data.collections.new(RESOURCE_COLLECTION_NAME)
        resource_collection.objects.link(source_object)
        return resource_collection
    if (
        set(existing_collection.objects.keys()) != EXPECTED_OBJECT_NAMES
        or existing_collection.objects.get(SOURCE_OBJECT_NAME) is not source_object
        or existing_collection.children
    ):
        raise RuntimeError("Conflicting resource collection in source blend")
    return existing_collection


def _pack_file_backed_images() -> None:
    for image in bpy.data.images:
        if image.source not in FILE_BACKED_IMAGE_SOURCES:
            continue
        image.pack()
        if image.packed_file is None:
            raise RuntimeError(f"Image is not packed: {image.name}")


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
        if bpy.data.node_groups.get(node_group.name) is node_group:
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


def _make_reachable_node_groups_local(
    template_object: bpy.types.Object,
) -> None:
    node_groups: deque[bpy.types.NodeTree] = deque()
    seen_node_groups: set[int] = set()

    for modifier in template_object.modifiers:
        _append_node_group(
            getattr(modifier, "node_group", None), node_groups, seen_node_groups
        )
    for material_slot in template_object.material_slots:
        _append_node_group(material_slot.material.node_tree, node_groups, seen_node_groups)

    while node_groups:
        node_group = node_groups.popleft()
        node_group_pointer = node_group.as_pointer()
        if node_group_pointer in seen_node_groups:
            continue
        seen_node_groups.add(node_group_pointer)
        if node_group.library is not None:
            node_group = node_group.make_local()

        for node in node_group.nodes:
            _append_node_group(
                getattr(node, "node_tree", None), node_groups, seen_node_groups
            )


def _assert_exact_artifact_names(
    artifact_type: str, actual_names: set[str], expected_names: set[str]
) -> None:
    if actual_names == expected_names:
        return
    missing_names = sorted(expected_names - actual_names)
    unexpected_names = sorted(actual_names - expected_names)
    raise RuntimeError(
        f"Unexpected {artifact_type}: "
        f"missing={missing_names} unexpected={unexpected_names}"
    )


def _temporary_library_path(output_path: Path) -> Path:
    file_descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{output_path.stem}.", suffix=".blend", dir=output_path.parent
    )
    os.close(file_descriptor)
    temporary_path = Path(temporary_name)
    temporary_path.unlink()
    return temporary_path


def _validate_written_library(output_path: Path) -> tuple[str, ...]:
    bpy.ops.wm.open_mainfile(filepath=str(output_path), load_ui=False)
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
    validate_shipped_datablocks_local_editable(bpy, RuntimeError)

    resource_collection = bpy.data.collections[RESOURCE_COLLECTION_NAME]
    if resource_collection.get(VERSION_PROPERTY) != TEMPLATE_VERSION:
        raise RuntimeError("Template library version is missing")
    if set(resource_collection.objects.keys()) != EXPECTED_OBJECT_NAMES:
        raise RuntimeError("Resource collection does not contain only the source object")
    if any(
        collection.children.get(RESOURCE_COLLECTION_NAME) is resource_collection
        for collection in bpy.data.collections
    ):
        raise RuntimeError("Resource collection is not a root collection")

    source_object = bpy.data.objects[SOURCE_OBJECT_NAME]
    if source_object.get(VERSION_PROPERTY) != TEMPLATE_VERSION:
        raise RuntimeError("Template object version is missing")
    if {
        collection.name for collection in source_object.users_collection
    } != EXPECTED_COLLECTION_NAMES:
        raise RuntimeError("Template object is not owned by the resource collection")
    if not source_object.hide_viewport or not source_object.hide_render:
        raise RuntimeError("Template object is not hidden")

    validate_source_contract()
    modifier = source_object.modifiers["ScreenCreation"]
    validate_interface_manifest(modifier.node_group, RuntimeError)
    validate_modifier_defaults(modifier, RuntimeError)
    validate_dependency_topology(bpy, RuntimeError)
    dependency_names = _transitive_dependency_names(source_object)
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

    packed_image_names = []
    for image in bpy.data.images:
        if image.source == VIEWER_IMAGE_SOURCE:
            raise RuntimeError(f"Unexpected viewer image: {image.name}")
        if image.packed_file is None:
            raise RuntimeError(f"Written library contains unpacked image: {image.name}")
        packed_image_names.append(image.name)
    return tuple(sorted(packed_image_names))


def main() -> None:
    source_path, output_path = _configured_paths()
    source_identity_before = _source_identity(source_path)

    bpy.ops.wm.open_mainfile(filepath=str(source_path), load_ui=False)
    source_object = bpy.data.objects[SOURCE_OBJECT_NAME]
    validate_millimeter_semantics(
        bpy.context.scene,
        source_object.modifiers["ScreenCreation"].node_group,
        RuntimeError,
    )
    _make_reachable_node_groups_local(source_object)
    resource_collection = _resource_collection(source_object)
    source_object.hide_viewport = True
    source_object.hide_render = True
    resource_collection[VERSION_PROPERTY] = TEMPLATE_VERSION
    source_object[VERSION_PROPERTY] = TEMPLATE_VERSION

    _pack_file_backed_images()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = _temporary_library_path(output_path)
    try:
        bpy.data.libraries.write(
            str(temporary_path),
            {resource_collection},
            path_remap="RELATIVE_ALL",
            fake_user=True,
            compress=True,
        )
        _assert_source_unchanged(source_path, source_identity_before)
        packed_image_names = _validate_written_library(temporary_path)
        _assert_source_unchanged(source_path, source_identity_before)
        os.replace(temporary_path, output_path)
    except BaseException:
        if temporary_path.exists():
            temporary_path.unlink()
        raise

    print(
        "SCREEN_SYNC_TEMPLATE_LIBRARY_BUILT "
        f"source_inode={source_identity_before[1]} "
        f"source_mtime_ns={source_identity_before[2]} "
        f"packed_images={','.join(packed_image_names)} "
        f"output={output_path}"
    )


if __name__ == "__main__":
    main()
