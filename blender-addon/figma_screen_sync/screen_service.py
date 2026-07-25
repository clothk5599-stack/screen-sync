from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import uuid

import bpy

from .constants import (
    GEOMETRY_GROUP_NAME,
    GEOMETRY_MODIFIER_NAME,
    HEIGHT_SOCKET_ID,
    IMAGE_NODE_NAME,
    MATERIAL_SOCKET_ID,
    RESOURCE_COLLECTION_NAME,
    SOURCE_MATERIAL_NAME,
    SOURCE_OBJECT_NAME,
    WIDTH_SOCKET_ID,
)
from .conversion import physical_size_mm
from .models import GeneratedNames, ScreenPayload, ScreenSource
from .naming import build_names
from .texture_storage import TextureStorageError, persist_png


_GENERATED_BY_KEY = "screen_sync_generated_by"
_GENERATED_BY_VALUE = "figma_screen_sync"
_OWNERSHIP_KEY = "screen_sync_ownership_id"
_GENERATED_MATERIAL_KEY = "screen_sync_generated_material"
_GENERATED_IMAGE_KEY = "screen_sync_generated_image"


class ScreenSyncError(RuntimeError):
    pass


from .device_parameters import DeviceParameters


@dataclass(frozen=True)
class SourceContract:
    source_object: bpy.types.Object
    modifier: bpy.types.NodesModifier
    source_material: bpy.types.Material
    image_node: bpy.types.ShaderNodeTexImage


@dataclass(frozen=True)
class OwnedDatablocks:
    ownership_id: str
    material: bpy.types.Material
    image: bpy.types.Image | None


def validate_source_contract() -> SourceContract:
    source_object = _preferred_exact_datablock(
        bpy.data.objects,
        SOURCE_OBJECT_NAME,
    )
    if source_object is None:
        raise ScreenSyncError(SOURCE_OBJECT_NAME)
    if source_object.type != "MESH":
        raise ScreenSyncError(f"{SOURCE_OBJECT_NAME} mesh")

    modifier = source_object.modifiers.get(GEOMETRY_MODIFIER_NAME)
    if modifier is None:
        raise ScreenSyncError(GEOMETRY_MODIFIER_NAME)
    if modifier.type != "NODES":
        raise ScreenSyncError(f"{GEOMETRY_MODIFIER_NAME} Nodes modifier")
    source_node_group = _preferred_exact_datablock(
        bpy.data.node_groups,
        GEOMETRY_GROUP_NAME,
    )
    if modifier.node_group is None or modifier.node_group is not source_node_group:
        raise ScreenSyncError(GEOMETRY_GROUP_NAME)

    _modifier_input(modifier, WIDTH_SOCKET_ID)
    _modifier_input(modifier, HEIGHT_SOCKET_ID)
    _modifier_input(modifier, MATERIAL_SOCKET_ID)

    source_material = _preferred_exact_datablock(
        bpy.data.materials,
        SOURCE_MATERIAL_NAME,
    )
    if source_material is None:
        raise ScreenSyncError(SOURCE_MATERIAL_NAME)
    if not source_material.use_nodes:
        raise ScreenSyncError(f"{SOURCE_MATERIAL_NAME}.use_nodes")
    if source_material.node_tree is None:
        raise ScreenSyncError(f"{SOURCE_MATERIAL_NAME}.node_tree")

    image_node = source_material.node_tree.nodes.get(IMAGE_NODE_NAME)
    if image_node is None:
        raise ScreenSyncError(IMAGE_NODE_NAME)
    if image_node.bl_idname != "ShaderNodeTexImage":
        raise ScreenSyncError(f"{IMAGE_NODE_NAME} ShaderNodeTexImage")

    return SourceContract(
        source_object=source_object,
        modifier=modifier,
        source_material=source_material,
        image_node=image_node,
    )


def _preferred_exact_datablock(datablocks, canonical_name):
    if hasattr(datablocks, "items"):
        exact_matches = [
            datablock
            for name, datablock in datablocks.items()
            if name == canonical_name
        ]
    else:
        exact_matches = [
            datablock
            for datablock in datablocks
            if datablock.name == canonical_name
        ]
    for datablock in exact_matches:
        if (
            getattr(datablock, "library", None) is None
            and getattr(datablock, "is_editable", True)
        ):
            return datablock
    return exact_matches[0] if exact_matches else None


def create_or_update_screen(
    payload: ScreenPayload,
    lock_physical_size: bool = False,
) -> bpy.types.Object:
    from .device_parameters import read_device_parameters
    from .template_resources import ensure_template_resources

    contract = ensure_template_resources()
    _validate_figma_identity(payload.source)
    width_mm, height_mm = physical_size_mm(payload.width_px, payload.height_px)
    existing_screen = _find_figma_screen(payload.source)
    owned_datablocks = (
        _resolve_owned_datablocks(existing_screen)
        if existing_screen is not None
        else None
    )

    if existing_screen is not None and _physical_size_is_locked(
        existing_screen,
        lock_physical_size,
    ):
        width_mm, height_mm = _dimensions(existing_screen)

    names = build_names(
        payload.source.frame_name,
        payload.width_px,
        payload.height_px,
        width_mm,
        height_mm,
    )
    image = _persist_payload_image(payload, names.image_name)
    try:
        if existing_screen is None:
            parameters = replace(
                read_device_parameters(contract.source_object),
                width_mm=width_mm,
                height_mm=height_mm,
            )
            return create_device(
                parameters,
                source=payload.source,
                image=image,
                pixel_size=(payload.width_px, payload.height_px),
                export_scale=payload.export_scale,
                lock_physical_size=lock_physical_size,
            )
        return _update_screen(
            existing_screen,
            payload.source,
            payload.width_px,
            payload.height_px,
            payload.export_scale,
            width_mm,
            height_mm,
            names,
            image,
            lock_physical_size,
            owned_datablocks,
        )
    except Exception:
        _remove_image(image)
        raise


def import_local_image(filepath: str) -> bpy.types.Object:
    from .device_parameters import read_device_parameters
    from .template_resources import ensure_template_resources

    contract = ensure_template_resources()
    image, width_px, height_px = _load_local_image(filepath)
    width_mm, height_mm = physical_size_mm(width_px, height_px)
    source = ScreenSource(kind="local", frame_name=Path(filepath).stem)
    parameters = replace(
        read_device_parameters(contract.source_object),
        width_mm=width_mm,
        height_mm=height_mm,
    )
    try:
        image.pack()
        return create_device(
            parameters,
            source=source,
            image=image,
            pixel_size=(width_px, height_px),
        )
    except Exception:
        _remove_image(image)
        raise


def create_device(
    parameters: DeviceParameters,
    *,
    source: ScreenSource,
    image=None,
    pixel_size: tuple[int, int] | None = None,
    export_scale: float = 1.0,
    lock_physical_size: bool = False,
) -> bpy.types.Object:
    from .device_parameters import apply_device_parameters
    from .template_resources import ensure_template_resources

    generated_object = None
    generated_mesh = None
    generated_material = None
    try:
        if image is not None and pixel_size is None:
            raise ScreenSyncError("Pixel Size")
        if pixel_size is not None and (
            len(pixel_size) != 2
            or pixel_size[0] <= 0
            or pixel_size[1] <= 0
        ):
            raise ScreenSyncError("Pixel Size")

        contract = ensure_template_resources()
        width_px, height_px = pixel_size or (0, 0)
        names = build_names(
            source.frame_name,
            width_px,
            height_px,
            parameters.width_mm,
            parameters.height_mm,
        )

        generated_object = contract.source_object.copy()
        generated_mesh = _copy_device_mesh(contract.source_object)
        generated_object.data = generated_mesh
        _link_device_to_active_scene(generated_object)

        generated_material = contract.source_material.copy()
        ownership_id = uuid.uuid4().hex
        generated_object.name = names.object_name
        generated_material.name = names.material_name
        generated_image_node = _image_node(generated_material)
        if image is not None:
            image.name = names.image_name
            generated_image_node.image = image
        _mark_owned_datablock(generated_material, ownership_id)
        if image is not None:
            _mark_owned_datablock(image, ownership_id)

        generated_modifier = generated_object.modifiers.get(GEOMETRY_MODIFIER_NAME)
        if generated_modifier is None:
            raise ScreenSyncError(GEOMETRY_MODIFIER_NAME)
        apply_device_parameters(generated_object, parameters)
        _modifier_input(generated_modifier, MATERIAL_SOCKET_ID).value = generated_material
        _replace_source_material_slots(
            generated_object,
            contract.source_material,
            generated_material,
        )
        _set_metadata(
            generated_object,
            source,
            pixel_size,
            export_scale,
            lock_physical_size,
            generated_material,
            image,
            ownership_id,
        )
        make_generated_screen_visible(generated_object, bpy.context.scene)
        return generated_object
    except Exception:
        _remove_object(generated_object)
        _remove_mesh(generated_mesh)
        _remove_material(generated_material)
        _remove_image(image)
        raise


def spawn_device(parameters: DeviceParameters) -> bpy.types.Object:
    return create_device(
        parameters,
        source=ScreenSource(kind="manual", frame_name="Device"),
    )


def rollback_generated_device(screen) -> None:
    owned_datablocks = _resolve_owned_datablocks(screen)
    mesh = screen.data
    _remove_object(screen)
    _remove_mesh(mesh)
    _remove_material(owned_datablocks.material)
    _remove_image(owned_datablocks.image)


def _modifier_input(modifier, socket_id):
    try:
        input_socket = getattr(modifier.properties.inputs, socket_id)
        input_socket.value
    except AttributeError as error:
        raise ScreenSyncError(f"{socket_id}.value") from error
    return input_socket


def _validate_figma_identity(source: ScreenSource) -> None:
    if source.kind != "figma":
        raise ScreenSyncError("Figma source")
    if not source.file_key:
        raise ScreenSyncError("screen_sync_file_key")
    if not source.node_id:
        raise ScreenSyncError("screen_sync_node_id")


def _find_figma_screen(source: ScreenSource):
    matches = []
    for screen in bpy.data.objects:
        if screen.name == SOURCE_OBJECT_NAME:
            continue
        if screen.get(_GENERATED_BY_KEY) != _GENERATED_BY_VALUE:
            continue
        if (
            screen.get("screen_sync_file_key") == source.file_key
            and screen.get("screen_sync_node_id") == source.node_id
        ):
            matches.append(screen)
    if len(matches) > 1:
        raise ScreenSyncError("duplicate generated Figma identity")
    return matches[0] if matches else None


def _resolve_owned_datablocks(screen) -> OwnedDatablocks:
    ownership_id = screen.get(_OWNERSHIP_KEY)
    if not isinstance(ownership_id, str) or not ownership_id:
        raise ScreenSyncError("screen ownership metadata")

    material_name = screen.get(_GENERATED_MATERIAL_KEY)
    if not isinstance(material_name, str) or not material_name:
        raise ScreenSyncError("generated material metadata")
    material = bpy.data.materials.get(material_name)
    source_material = bpy.data.materials.get(SOURCE_MATERIAL_NAME)
    if (
        material is None
        or material is source_material
        or material.name == SOURCE_MATERIAL_NAME
    ):
        raise ScreenSyncError("generated material metadata")
    if (
        material.get(_GENERATED_BY_KEY) != _GENERATED_BY_VALUE
        or material.get(_OWNERSHIP_KEY) != ownership_id
    ):
        raise ScreenSyncError("generated material ownership")

    assigned_material = _modifier_input(
        screen.modifiers.get(GEOMETRY_MODIFIER_NAME),
        MATERIAL_SOCKET_ID,
    ).value
    if assigned_material is not material:
        raise ScreenSyncError("generated material assignment")
    if _material_is_shared_with_another_object(screen, material):
        raise ScreenSyncError("shared generated material")

    image_name = screen.get(_GENERATED_IMAGE_KEY)
    if not isinstance(image_name, str) or not image_name:
        assigned_image = _image_node(material).image
        if screen.get("screen_sync_source_kind") != "manual":
            raise ScreenSyncError("generated image metadata")
        if assigned_image is not None and (
            assigned_image.get(_GENERATED_BY_KEY) is not None
            or assigned_image.get(_OWNERSHIP_KEY) is not None
        ):
            if (
                assigned_image.get(_GENERATED_BY_KEY) != _GENERATED_BY_VALUE
                or assigned_image.get(_OWNERSHIP_KEY) != ownership_id
            ):
                raise ScreenSyncError("generated image ownership")
            if _image_is_shared_with_another_material(material, assigned_image):
                raise ScreenSyncError("shared generated image")
            raise ScreenSyncError("generated image metadata")
        return OwnedDatablocks(
            ownership_id=ownership_id,
            material=material,
            image=None,
        )
    image = bpy.data.images.get(image_name)
    if image is None:
        raise ScreenSyncError("generated image metadata")
    if (
        image.get(_GENERATED_BY_KEY) != _GENERATED_BY_VALUE
        or image.get(_OWNERSHIP_KEY) != ownership_id
    ):
        raise ScreenSyncError("generated image ownership")
    if _image_node(material).image is not image:
        raise ScreenSyncError("generated image assignment")
    if _image_is_shared_with_another_material(material, image):
        raise ScreenSyncError("shared generated image")

    return OwnedDatablocks(
        ownership_id=ownership_id,
        material=material,
        image=image,
    )


def _material_is_shared_with_another_object(screen, material) -> bool:
    for candidate in bpy.data.objects:
        if candidate is screen:
            continue
        modifier = candidate.modifiers.get(GEOMETRY_MODIFIER_NAME)
        if modifier is not None:
            try:
                assigned_material = _modifier_input(modifier, MATERIAL_SOCKET_ID).value
            except ScreenSyncError:
                assigned_material = None
            if assigned_material is material:
                return True
        if any(slot.material is material for slot in candidate.material_slots):
            return True
    return False


def _image_is_shared_with_another_material(material, image) -> bool:
    for candidate in bpy.data.materials:
        if candidate is material or candidate.node_tree is None:
            continue
        image_node = candidate.node_tree.nodes.get(IMAGE_NODE_NAME)
        if (
            image_node is not None
            and image_node.bl_idname == "ShaderNodeTexImage"
            and image_node.image is image
        ):
            return True
    return False


def _load_persisted_png(filepath: Path, image_name: str):
    image = None
    try:
        image = bpy.data.images.load(str(filepath), check_existing=False)
        image.name = image_name
        image.pack()
        image["screen_sync_generated"] = True
        return image
    except Exception:
        _remove_image(image)
        raise


def _persist_payload_image(payload: ScreenPayload, image_name: str):
    try:
        filepath = persist_png(
            bpy.data.filepath,
            payload.source,
            payload.image_bytes,
        )
    except TextureStorageError as error:
        raise ScreenSyncError(str(error)) from error
    return _load_persisted_png(filepath, image_name)


def _load_local_image(filepath: str):
    image = None
    try:
        image = bpy.data.images.load(filepath, check_existing=False)
        width_px, height_px = image.size
        if width_px <= 0 or height_px <= 0:
            raise ScreenSyncError("decoded image dimensions")
        image["screen_sync_generated"] = True
        return image, width_px, height_px
    except Exception:
        _remove_image(image)
        raise


def _update_screen(
    screen,
    source: ScreenSource,
    width_px: int,
    height_px: int,
    export_scale: float,
    width_mm: float,
    height_mm: float,
    names: GeneratedNames,
    image,
    lock_physical_size: bool,
    owned_datablocks: OwnedDatablocks,
) -> bpy.types.Object:
    from .device_parameters import apply_device_parameters, read_device_parameters

    material = owned_datablocks.material
    image_node = _image_node(material)
    old_image = owned_datablocks.image
    previous_object_name = screen.name
    previous_material_name = material.name
    previous_image_name = old_image.name if old_image is not None else None
    previous_parameters = read_device_parameters(screen)
    previous_metadata = _metadata(screen)
    previous_hide_viewport = screen.hide_viewport
    previous_hide_render = screen.hide_render
    ownership_id = owned_datablocks.ownership_id

    try:
        screen.name = names.object_name
        material.name = names.material_name
        image.name = names.image_name
        _mark_owned_datablock(image, ownership_id)
        image_node.image = image
        if not _physical_size_is_locked(screen, lock_physical_size):
            apply_device_parameters(
                screen,
                replace(
                    previous_parameters,
                    width_mm=width_mm,
                    height_mm=height_mm,
                ),
            )
        _set_metadata(
            screen,
            source,
            (width_px, height_px),
            export_scale,
            lock_physical_size or bool(screen.get("screen_sync_lock_physical_size")),
            material,
            image,
            ownership_id,
        )
        screen.hide_viewport = False
        screen.hide_render = False
        _activate(screen)
    except Exception:
        screen.name = previous_object_name
        material.name = previous_material_name
        image_node.image = old_image
        if old_image is not None and previous_image_name is not None:
            old_image.name = previous_image_name
        apply_device_parameters(screen, previous_parameters)
        _restore_metadata(screen, previous_metadata)
        screen.hide_viewport = previous_hide_viewport
        screen.hide_render = previous_hide_render
        raise

    if (
        old_image is not None
        and old_image != image
        and old_image.get("screen_sync_generated")
        and old_image.users == 0
    ):
        _remove_image(old_image)
    return screen


def _copy_device_mesh(source_object):
    return source_object.data.copy()


def _link_device_to_active_scene(screen) -> None:
    active_collection = bpy.context.collection
    resource_collection = bpy.data.collections.get(RESOURCE_COLLECTION_NAME)
    if active_collection is None or active_collection is resource_collection:
        active_collection = bpy.context.scene.collection
    active_collection.objects.link(screen)


def _image_node(material):
    if material is None or material.node_tree is None:
        raise ScreenSyncError(SOURCE_MATERIAL_NAME)
    image_node = material.node_tree.nodes.get(IMAGE_NODE_NAME)
    if image_node is None or image_node.bl_idname != "ShaderNodeTexImage":
        raise ScreenSyncError(IMAGE_NODE_NAME)
    return image_node


def _dimensions(screen) -> tuple[float, float]:
    from .device_parameters import read_device_parameters

    parameters = read_device_parameters(screen)
    return parameters.width_mm, parameters.height_mm


def _physical_size_is_locked(screen, requested_lock: bool) -> bool:
    return requested_lock or bool(screen.get("screen_sync_lock_physical_size"))


def _replace_source_material_slots(screen, source_material, generated_material) -> None:
    for slot in screen.material_slots:
        if slot.material == source_material:
            slot.material = generated_material


def _mark_owned_datablock(datablock, ownership_id: str) -> None:
    datablock[_GENERATED_BY_KEY] = _GENERATED_BY_VALUE
    datablock[_OWNERSHIP_KEY] = ownership_id


def _set_metadata(
    screen,
    source: ScreenSource,
    pixel_size: tuple[int, int] | None,
    export_scale: float,
    lock_physical_size: bool,
    material,
    image,
    ownership_id: str,
) -> None:
    screen[_GENERATED_BY_KEY] = _GENERATED_BY_VALUE
    screen[_OWNERSHIP_KEY] = ownership_id
    screen[_GENERATED_MATERIAL_KEY] = material.name
    screen["screen_sync_source_kind"] = source.kind
    screen["screen_sync_frame_name"] = source.frame_name
    screen["screen_sync_export_scale"] = export_scale
    screen["screen_sync_lock_physical_size"] = lock_physical_size
    if image is None:
        screen.pop(_GENERATED_IMAGE_KEY, None)
    else:
        screen[_GENERATED_IMAGE_KEY] = image.name
    if pixel_size is None:
        screen.pop("screen_sync_width_px", None)
        screen.pop("screen_sync_height_px", None)
    else:
        screen["screen_sync_width_px"] = pixel_size[0]
        screen["screen_sync_height_px"] = pixel_size[1]
    if source.file_key is not None:
        screen["screen_sync_file_key"] = source.file_key
    else:
        screen.pop("screen_sync_file_key", None)
    if source.node_id is not None:
        screen["screen_sync_node_id"] = source.node_id
    else:
        screen.pop("screen_sync_node_id", None)


def _metadata(screen) -> dict[str, object]:
    keys = (
        _GENERATED_BY_KEY,
        "screen_sync_source_kind",
        "screen_sync_frame_name",
        "screen_sync_width_px",
        "screen_sync_height_px",
        "screen_sync_export_scale",
        "screen_sync_lock_physical_size",
        "screen_sync_file_key",
        "screen_sync_node_id",
        _OWNERSHIP_KEY,
        _GENERATED_MATERIAL_KEY,
        _GENERATED_IMAGE_KEY,
    )
    return {key: screen.get(key) for key in keys}


def _restore_metadata(screen, metadata: dict[str, object]) -> None:
    for key, value in metadata.items():
        if value is None:
            screen.pop(key, None)
        else:
            screen[key] = value


def _activate(screen) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    screen.select_set(True)
    bpy.context.view_layer.objects.active = screen


def make_generated_screen_visible(screen, scene) -> None:
    screen.hide_viewport = False
    screen.hide_render = False
    for view_layer in scene.view_layers:
        if screen.name in view_layer.objects:
            screen.hide_set(False, view_layer=view_layer)
    _activate(screen)


def _remove_object(screen) -> None:
    try:
        if screen is not None:
            bpy.data.objects.remove(screen, do_unlink=True)
    except ReferenceError:
        pass


def _remove_material(material) -> None:
    try:
        if material is not None and material.users == 0:
            bpy.data.materials.remove(material, do_unlink=True)
    except ReferenceError:
        pass


def _remove_mesh(mesh) -> None:
    try:
        if mesh is not None and mesh.users == 0:
            bpy.data.meshes.remove(mesh, do_unlink=True)
    except ReferenceError:
        pass


def _remove_image(image) -> None:
    try:
        if image is not None and image.users == 0:
            bpy.data.images.remove(image, do_unlink=True)
    except ReferenceError:
        pass
