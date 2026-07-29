from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
import uuid

import bpy

from .constants import (
    BEVEL_AMOUNT_SOCKET_ID,
    BEVEL_SEGMENTS_SOCKET_ID,
    BEVEL_SHAPE_SOCKET_ID,
    BODY_ENABLED_SOCKET_ID,
    BODY_MATERIAL_SOCKET_ID,
    CURVE_AXIS_SOCKET_ID,
    CURVE_ENABLED_SOCKET_ID,
    CURVE_OBJECT_SOCKET_ID,
    CURVE_VERTICES_SOCKET_ID,
    DEVICE_THICKNESS_SOCKET_ID,
    GEOMETRY_GROUP_NAME,
    GEOMETRY_MODIFIER_NAME,
    HEIGHT_SOCKET_ID,
    IMAGE_NODE_NAME,
    MATERIAL_SOCKET_ID,
    RESOURCE_COLLECTION_NAME,
    SCREEN_BEVEL_ENABLED_SOCKET_ID,
    SCREEN_BEVEL_MATERIAL_SOCKET_ID,
    SCREEN_BEVEL_SOCKET_ID,
    SOURCE_MATERIAL_NAME,
    SOURCE_OBJECT_NAME,
    THICKNESS_SCALE_SOCKET_ID,
    WIDTH_SOCKET_ID,
)
from .conversion import physical_size_mm
from .models import GeneratedNames, ScreenPayload, ScreenSource
from .naming import build_names
from .texture_storage import (
    PngFileTransaction,
    TextureStorageError,
    stage_png,
)


_GENERATED_BY_KEY = "screen_sync_generated_by"
_GENERATED_BY_VALUE = "figma_screen_sync"
_OWNERSHIP_KEY = "screen_sync_ownership_id"
_GENERATED_MATERIAL_KEY = "screen_sync_generated_material"
_GENERATED_IMAGE_KEY = "screen_sync_generated_image"
_V01D_INTERFACE_SIGNATURE = (
    ("SOCKET", "Socket_1", "Geometry", "NodeSocketGeometry", "OUTPUT", None),
    ("SOCKET", "Socket_14", "CIDScreenBevel", "NodeSocketMaterial", "INPUT", None),
    ("SOCKET", "Socket_15", "CIDBody", "NodeSocketMaterial", "INPUT", None),
    ("SOCKET", "Socket_16", "CIDScreen", "NodeSocketMaterial", "INPUT", None),
    ("SOCKET", "Socket_17", "Body_On/Off", "NodeSocketBool", "INPUT", None),
    (
        "SOCKET",
        "Socket_18",
        "ScreenBevel_On/Off",
        "NodeSocketBool",
        "INPUT",
        None,
    ),
    ("PANEL", 12, "Unit_mm", None, None, None),
    ("SOCKET", "Socket_2", "Width", "NodeSocketFloat", "INPUT", 12),
    ("SOCKET", "Socket_3", "Height", "NodeSocketFloat", "INPUT", 12),
    ("SOCKET", "Socket_4", "ScreenBevel", "NodeSocketFloat", "INPUT", 12),
    (
        "SOCKET",
        "Socket_5",
        "Device_Tickness",
        "NodeSocketFloat",
        "INPUT",
        12,
    ),
    (
        "SOCKET",
        "Socket_9",
        "Device_ThicknessScale",
        "NodeSocketFloat",
        "INPUT",
        12,
    ),
    ("SOCKET", "Socket_6", "BevelAmount", "NodeSocketFloat", "INPUT", 12),
    ("SOCKET", "Socket_7", "BevelSegments", "NodeSocketInt", "INPUT", 12),
    ("SOCKET", "Socket_8", "BevelShape", "NodeSocketFloat", "INPUT", 12),
    ("PANEL", 27, "CurveDeform", None, None, None),
    (
        "SOCKET",
        "Socket_19",
        "X/Y Vertices",
        "NodeSocketInt",
        "INPUT",
        27,
    ),
    (
        "SOCKET",
        "Socket_26",
        "CurveDeform/On/Off",
        "NodeSocketBool",
        "INPUT",
        27,
    ),
    (
        "SOCKET",
        "Socket_24",
        "CurveDeform",
        "NodeSocketObject",
        "INPUT",
        27,
    ),
    ("SOCKET", "Socket_28", "Axis", "NodeSocketVector", "INPUT", 27),
)
_V01C_INTERFACE_SIGNATURE = (
    ("SOCKET", "Socket_1", "Geometry", "NodeSocketGeometry", "OUTPUT", None),
    ("SOCKET", "Socket_0", "Geometry", "NodeSocketGeometry", "INPUT", None),
    ("SOCKET", "Socket_14", "CIDScreenBevel", "NodeSocketMaterial", "INPUT", None),
    ("SOCKET", "Socket_15", "CIDBody", "NodeSocketMaterial", "INPUT", None),
    ("SOCKET", "Socket_16", "CIDScreen", "NodeSocketMaterial", "INPUT", None),
    ("SOCKET", "Socket_17", "Body_On/Off", "NodeSocketBool", "INPUT", None),
    (
        "SOCKET",
        "Socket_18",
        "ScreenBevel_On/Off",
        "NodeSocketBool",
        "INPUT",
        None,
    ),
    ("PANEL", 12, "Unit_mm", None, None, None),
    ("SOCKET", "Socket_2", "Width", "NodeSocketFloat", "INPUT", 12),
    ("SOCKET", "Socket_3", "Height", "NodeSocketFloat", "INPUT", 12),
    ("SOCKET", "Socket_4", "ScreenBevel", "NodeSocketFloat", "INPUT", 12),
    (
        "SOCKET",
        "Socket_5",
        "Device_Tickness",
        "NodeSocketFloat",
        "INPUT",
        12,
    ),
    (
        "SOCKET",
        "Socket_9",
        "Device_ThicknessScale",
        "NodeSocketFloat",
        "INPUT",
        12,
    ),
    ("SOCKET", "Socket_6", "BevelAmount", "NodeSocketFloat", "INPUT", 12),
    ("SOCKET", "Socket_7", "BevelSegments", "NodeSocketInt", "INPUT", 12),
    ("SOCKET", "Socket_8", "BevelShape", "NodeSocketFloat", "INPUT", 12),
)
_V01D_INPUT_SOCKET_IDS = (
    SCREEN_BEVEL_MATERIAL_SOCKET_ID,
    BODY_MATERIAL_SOCKET_ID,
    MATERIAL_SOCKET_ID,
    BODY_ENABLED_SOCKET_ID,
    SCREEN_BEVEL_ENABLED_SOCKET_ID,
    WIDTH_SOCKET_ID,
    HEIGHT_SOCKET_ID,
    SCREEN_BEVEL_SOCKET_ID,
    DEVICE_THICKNESS_SOCKET_ID,
    THICKNESS_SCALE_SOCKET_ID,
    BEVEL_AMOUNT_SOCKET_ID,
    BEVEL_SEGMENTS_SOCKET_ID,
    BEVEL_SHAPE_SOCKET_ID,
    CURVE_VERTICES_SOCKET_ID,
    CURVE_ENABLED_SOCKET_ID,
    CURVE_OBJECT_SOCKET_ID,
    CURVE_AXIS_SOCKET_ID,
)
_V01C_INPUT_SOCKET_IDS = (
    SCREEN_BEVEL_MATERIAL_SOCKET_ID,
    BODY_MATERIAL_SOCKET_ID,
    MATERIAL_SOCKET_ID,
    BODY_ENABLED_SOCKET_ID,
    SCREEN_BEVEL_ENABLED_SOCKET_ID,
    WIDTH_SOCKET_ID,
    HEIGHT_SOCKET_ID,
    SCREEN_BEVEL_SOCKET_ID,
    DEVICE_THICKNESS_SOCKET_ID,
    THICKNESS_SCALE_SOCKET_ID,
    BEVEL_AMOUNT_SOCKET_ID,
    BEVEL_SEGMENTS_SOCKET_ID,
    BEVEL_SHAPE_SOCKET_ID,
)
_LEGACY_SHARED_PARAMETER_FIELDS = (
    ("width_mm", WIDTH_SOCKET_ID),
    ("height_mm", HEIGHT_SOCKET_ID),
    ("body_enabled", BODY_ENABLED_SOCKET_ID),
    ("screen_bevel_enabled", SCREEN_BEVEL_ENABLED_SOCKET_ID),
    ("screen_bevel_mm", SCREEN_BEVEL_SOCKET_ID),
    ("device_thickness_mm", DEVICE_THICKNESS_SOCKET_ID),
    ("thickness_scale", THICKNESS_SCALE_SOCKET_ID),
    ("bevel_amount_mm", BEVEL_AMOUNT_SOCKET_ID),
    ("bevel_segments", BEVEL_SEGMENTS_SOCKET_ID),
    ("bevel_shape", BEVEL_SHAPE_SOCKET_ID),
)


class ScreenSyncError(RuntimeError):
    pass


class ScreenPlacementError(ScreenSyncError):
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


@dataclass(frozen=True)
class _LegacyMigrationSnapshot:
    screen: bpy.types.Object
    modifier: bpy.types.NodesModifier
    node_group: bpy.types.NodeTree
    input_values: tuple[tuple[str, object], ...]
    object_name: str
    mesh: bpy.types.Mesh
    material: bpy.types.Material
    material_name: str
    image: bpy.types.Image | None
    image_name: str | None
    metadata: dict[str, object]
    material_slots: tuple[bpy.types.Material | None, ...]
    collections: tuple[bpy.types.Collection, ...]
    hide_viewport: bool
    hide_render: bool


def _interface_signature(node_group) -> tuple[tuple[object, ...], ...]:
    signature = []
    for item in node_group.interface.items_tree:
        parent = getattr(item, "parent", None)
        parent_identifier = (
            getattr(parent, "identifier", None)
            if getattr(parent, "item_type", None) == "PANEL"
            else None
        )
        if parent_identifier == 0:
            parent_identifier = None
        signature.append(
            (
                item.item_type,
                item.identifier,
                item.name,
                getattr(item, "socket_type", None),
                getattr(item, "in_out", None),
                parent_identifier,
            )
        )
    return tuple(signature)


def _modifier_matches_contract(
    modifier,
    interface_signature,
    input_socket_ids,
) -> bool:
    if (
        modifier is None
        or modifier.type != "NODES"
        or modifier.node_group is None
    ):
        return False
    try:
        if _interface_signature(modifier.node_group) != interface_signature:
            return False
        for socket_id in input_socket_ids:
            _modifier_input(modifier, socket_id)
    except (AttributeError, ReferenceError, RuntimeError):
        return False
    return True


def _generated_modifier_contract_version(screen) -> str | None:
    try:
        modifier = screen.modifiers.get(GEOMETRY_MODIFIER_NAME)
    except (AttributeError, ReferenceError):
        return None
    if _modifier_matches_contract(
        modifier,
        _V01D_INTERFACE_SIGNATURE,
        _V01D_INPUT_SOCKET_IDS,
    ):
        return "v01d"
    if _modifier_matches_contract(
        modifier,
        _V01C_INTERFACE_SIGNATURE,
        _V01C_INPUT_SOCKET_IDS,
    ):
        return "v01c"
    return None


def is_generated_device_compatible(screen) -> bool:
    try:
        return (
            screen is not None
            and screen.type == "MESH"
            and screen.get(_GENERATED_BY_KEY) == _GENERATED_BY_VALUE
            and _generated_modifier_contract_version(screen) == "v01d"
        )
    except (AttributeError, ReferenceError, RuntimeError):
        return False


def _require_v01d_modifier_contract(modifier) -> None:
    if not _modifier_matches_contract(
        modifier,
        _V01D_INTERFACE_SIGNATURE,
        _V01D_INPUT_SOCKET_IDS,
    ):
        raise ScreenSyncError(
            f"{GEOMETRY_GROUP_NAME} v01d socket contract"
        )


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

    _require_v01d_modifier_contract(modifier)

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


def _snapshot_input_value(value):
    if isinstance(value, bpy.types.ID):
        return value
    if hasattr(value, "__len__") and not isinstance(value, (str, bytes)):
        try:
            return tuple(value)
        except TypeError:
            pass
    return value


def _input_values_match(actual, expected) -> bool:
    if isinstance(expected, bpy.types.ID):
        return actual is expected
    if isinstance(expected, tuple):
        try:
            return tuple(actual) == expected
        except TypeError:
            return False
    return actual == expected


def _capture_legacy_migration_snapshot(
    screen,
    owned_datablocks: OwnedDatablocks,
) -> _LegacyMigrationSnapshot:
    modifier = screen.modifiers.get(GEOMETRY_MODIFIER_NAME)
    input_values = tuple(
        (
            socket_id,
            _snapshot_input_value(_modifier_input(modifier, socket_id).value),
        )
        for socket_id in _V01C_INPUT_SOCKET_IDS
    )
    image = owned_datablocks.image
    return _LegacyMigrationSnapshot(
        screen=screen,
        modifier=modifier,
        node_group=modifier.node_group,
        input_values=input_values,
        object_name=screen.name,
        mesh=screen.data,
        material=owned_datablocks.material,
        material_name=owned_datablocks.material.name,
        image=image,
        image_name=image.name if image is not None else None,
        metadata=_metadata(screen),
        material_slots=tuple(
            material_slot.material
            for material_slot in screen.material_slots
        ),
        collections=tuple(screen.users_collection),
        hide_viewport=screen.hide_viewport,
        hide_render=screen.hide_render,
    )


def _legacy_parameters(
    snapshot: _LegacyMigrationSnapshot,
) -> DeviceParameters:
    input_values = dict(snapshot.input_values)
    return DeviceParameters(
        **{
            field_name: input_values[socket_id]
            for field_name, socket_id in _LEGACY_SHARED_PARAMETER_FIELDS
        }
    )


def _restore_collection_membership(
    screen,
    expected_collections: tuple[bpy.types.Collection, ...],
) -> None:
    for collection in tuple(screen.users_collection):
        if not any(collection is expected for expected in expected_collections):
            collection.objects.unlink(screen)
    for collection in expected_collections:
        if not any(candidate is screen for candidate in collection.objects):
            collection.objects.link(screen)


def _legacy_snapshot_matches(snapshot: _LegacyMigrationSnapshot) -> bool:
    screen = snapshot.screen
    try:
        if (
            screen.name != snapshot.object_name
            or screen.data is not snapshot.mesh
            or screen.modifiers.get(
                GEOMETRY_MODIFIER_NAME
            ).as_pointer() != snapshot.modifier.as_pointer()
            or snapshot.modifier.node_group is not snapshot.node_group
            or snapshot.material.name != snapshot.material_name
            or tuple(
                material_slot.material for material_slot in screen.material_slots
            )
            != snapshot.material_slots
            or tuple(screen.users_collection) != snapshot.collections
            or screen.hide_viewport != snapshot.hide_viewport
            or screen.hide_render != snapshot.hide_render
            or _metadata(screen) != snapshot.metadata
            or _image_node(snapshot.material).image is not snapshot.image
        ):
            return False
        if (
            snapshot.image is not None
            and snapshot.image.name != snapshot.image_name
        ):
            return False
        for socket_id, expected_value in snapshot.input_values:
            actual_value = _modifier_input(
                snapshot.modifier,
                socket_id,
            ).value
            if not _input_values_match(actual_value, expected_value):
                return False
    except (AttributeError, ReferenceError, RuntimeError):
        return False
    return True


def _restore_legacy_migration(
    snapshot: _LegacyMigrationSnapshot,
    original_error,
) -> None:
    rollback_errors = []
    try:
        snapshot.modifier.node_group = snapshot.node_group
    except Exception as error:
        rollback_errors.append(error)
    for socket_id, value in snapshot.input_values:
        try:
            _modifier_input(snapshot.modifier, socket_id).value = value
        except Exception as error:
            rollback_errors.append(error)
    for material_slot, material in zip(
        snapshot.screen.material_slots,
        snapshot.material_slots,
    ):
        try:
            material_slot.material = material
        except Exception as error:
            rollback_errors.append(error)
    for rollback_action in (
        lambda: setattr(snapshot.screen, "name", snapshot.object_name),
        lambda: setattr(snapshot.screen, "data", snapshot.mesh),
        lambda: setattr(snapshot.material, "name", snapshot.material_name),
        lambda: (
            setattr(snapshot.image, "name", snapshot.image_name)
            if snapshot.image is not None and snapshot.image_name is not None
            else None
        ),
        lambda: setattr(
            _image_node(snapshot.material),
            "image",
            snapshot.image,
        ),
        lambda: _restore_metadata(snapshot.screen, snapshot.metadata),
        lambda: _restore_collection_membership(
            snapshot.screen,
            snapshot.collections,
        ),
        lambda: setattr(
            snapshot.screen,
            "hide_viewport",
            snapshot.hide_viewport,
        ),
        lambda: setattr(
            snapshot.screen,
            "hide_render",
            snapshot.hide_render,
        ),
    ):
        try:
            rollback_action()
        except Exception as error:
            rollback_errors.append(error)
    if rollback_errors or not _legacy_snapshot_matches(snapshot):
        details = "; ".join(str(error) for error in rollback_errors)
        raise ScreenSyncError(
            "Existing Figma device upgrade rollback failed. "
            "Close the Blender file without saving, reopen it, then delete "
            f"the incompatible device before resending. {details}"
        ) from original_error


def _unsafe_figma_device_error():
    return ScreenSyncError(
        "Existing Figma device is incompatible and cannot be safely upgraded. "
        "Delete the incompatible Screen Sync device, then resend it from Figma."
    )


def _device_parameters_match(actual, expected) -> bool:
    float_fields = (
        "width_mm",
        "height_mm",
        "screen_bevel_mm",
        "device_thickness_mm",
        "thickness_scale",
        "bevel_amount_mm",
        "bevel_shape",
    )
    if any(
        abs(getattr(actual, field_name) - getattr(expected, field_name))
        > 0.00001
        for field_name in float_fields
    ):
        return False
    for field_name in (
        "body_enabled",
        "screen_bevel_enabled",
        "bevel_segments",
        "curve_vertices",
        "curve_enabled",
    ):
        if getattr(actual, field_name) != getattr(expected, field_name):
            return False
    return (
        actual.curve_object is expected.curve_object
        and tuple(actual.curve_axis) == tuple(expected.curve_axis)
    )


def _write_migration_material_input(modifier, socket_id, material) -> None:
    _modifier_input(modifier, socket_id).value = material


def _begin_legacy_figma_migration(
    screen,
    contract: SourceContract,
    owned_datablocks: OwnedDatablocks,
) -> _LegacyMigrationSnapshot:
    from .device_parameters import (
        apply_device_parameters,
        read_device_parameters,
    )

    snapshot = _capture_legacy_migration_snapshot(
        screen,
        owned_datablocks,
    )
    migrated_parameters = _legacy_parameters(snapshot)
    input_values = dict(snapshot.input_values)
    try:
        snapshot.modifier.node_group = contract.modifier.node_group
        apply_device_parameters(screen, migrated_parameters)
        _write_migration_material_input(
            snapshot.modifier,
            SCREEN_BEVEL_MATERIAL_SOCKET_ID,
            input_values[SCREEN_BEVEL_MATERIAL_SOCKET_ID],
        )
        _write_migration_material_input(
            snapshot.modifier,
            BODY_MATERIAL_SOCKET_ID,
            input_values[BODY_MATERIAL_SOCKET_ID],
        )
        _write_migration_material_input(
            snapshot.modifier,
            MATERIAL_SOCKET_ID,
            snapshot.material,
        )
        if not is_generated_device_compatible(screen):
            raise ScreenSyncError("migrated v01d modifier contract")
        if not _device_parameters_match(
            read_device_parameters(screen),
            migrated_parameters,
        ):
            raise ScreenSyncError("migrated v01d parameter values")
        migrated_owned_datablocks = _resolve_owned_datablocks(screen)
        if (
            migrated_owned_datablocks.ownership_id
            != owned_datablocks.ownership_id
            or migrated_owned_datablocks.material is not snapshot.material
            or migrated_owned_datablocks.image is not snapshot.image
            or screen.data is not snapshot.mesh
            or screen.modifiers.get(
                GEOMETRY_MODIFIER_NAME
            ).as_pointer() != snapshot.modifier.as_pointer()
            or screen.name != snapshot.object_name
            or snapshot.material.name != snapshot.material_name
            or _metadata(screen) != snapshot.metadata
            or tuple(screen.users_collection) != snapshot.collections
        ):
            raise ScreenSyncError("migrated generated-device identity")
    except Exception as error:
        _restore_legacy_migration(snapshot, error)
        raise _unsafe_figma_device_error() from error
    return snapshot


def create_or_update_screen(
    payload: ScreenPayload,
    lock_physical_size: bool = False,
) -> bpy.types.Object:
    from .device_parameters import read_device_parameters
    from .template_resources import ensure_template_resources

    contract = ensure_template_resources()
    _validate_figma_identity(payload.source)
    existing_screen = _find_figma_screen(payload.source)
    owned_datablocks = None
    migration_snapshot = None
    file_transaction = None
    image = None
    try:
        file_transaction = _stage_payload_png(payload)
        file_transaction.replace()
        if existing_screen is not None:
            contract_version = _generated_modifier_contract_version(
                existing_screen
            )
            if contract_version is None:
                raise _unsafe_figma_device_error()
            try:
                owned_datablocks = _resolve_owned_datablocks(existing_screen)
            except Exception as error:
                if contract_version == "v01c":
                    raise _unsafe_figma_device_error() from error
                raise
            if contract_version == "v01c":
                migration_snapshot = _begin_legacy_figma_migration(
                    existing_screen,
                    contract,
                    owned_datablocks,
                )

        width_mm, height_mm = physical_size_mm(
            payload.width_px,
            payload.height_px,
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
        image = _load_persisted_png(
            file_transaction.destination,
            names.image_name,
        )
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
                commit_callback=file_transaction.commit,
            )
        updated_screen = _update_screen(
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
            commit_callback=file_transaction.commit,
        )
        return updated_screen
    except Exception as error:
        _remove_image_best_effort(image)
        _rollback_figma_transaction(
            file_transaction,
            migration_snapshot,
            error,
        )
        raise


def import_local_image(filepath: str) -> bpy.types.Object:
    from .device_parameters import read_device_parameters
    from .template_resources import ensure_template_resources

    contract = ensure_template_resources()
    image, width_px, height_px = _load_local_image(filepath)
    try:
        width_mm, height_mm = physical_size_mm(width_px, height_px)
        source = ScreenSource(kind="local", frame_name=Path(filepath).stem)
        parameters = replace(
            read_device_parameters(contract.source_object),
            width_mm=width_mm,
            height_mm=height_mm,
        )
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
    commit_callback: Callable[[], None] | None = None,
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
        try:
            _link_device_to_active_scene(generated_object)
        except Exception as error:
            raise ScreenPlacementError(
                "Could not place the generated device in the active scene "
                f"collection: {error}"
            ) from error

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
        if commit_callback is not None:
            commit_callback()
        return generated_object
    except Exception:
        cleanup_images = [image] if image is not None else []
        try:
            assigned_image = _image_node(generated_material).image
            ownership_id = generated_object.get(_OWNERSHIP_KEY)
            if (
                assigned_image is not None
                and assigned_image.get(_GENERATED_BY_KEY)
                == _GENERATED_BY_VALUE
                and assigned_image.get(_OWNERSHIP_KEY) == ownership_id
                and not any(
                    candidate is assigned_image
                    for candidate in cleanup_images
                )
            ):
                cleanup_images.append(assigned_image)
        except Exception:
            pass
        _remove_object(generated_object)
        _remove_mesh(generated_mesh)
        _remove_material(generated_material)
        for cleanup_image in cleanup_images:
            _remove_image(cleanup_image)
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


def _stage_payload_png(payload: ScreenPayload) -> PngFileTransaction:
    try:
        return stage_png(
            bpy.data.filepath,
            payload.source,
            payload.image_bytes,
        )
    except TextureStorageError as error:
        raise ScreenSyncError(str(error)) from error


def _rollback_figma_transaction(
    file_transaction: PngFileTransaction | None,
    migration_snapshot: _LegacyMigrationSnapshot | None,
    original_error,
) -> None:
    rollback_errors = []
    if file_transaction is not None:
        try:
            file_transaction.rollback()
        except Exception as error:
            rollback_errors.append(("project PNG", error))
    if migration_snapshot is not None:
        try:
            _restore_legacy_migration(
                migration_snapshot,
                original_error,
            )
        except Exception as error:
            rollback_errors.append(("v01c device", error))
    if rollback_errors:
        details = "; ".join(
            f"{label}: {error}"
            for label, error in rollback_errors
        )
        raise ScreenSyncError(
            f"Figma update rollback failed ({details}). "
            "Close the Blender file without saving, then reopen it."
        ) from original_error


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
    commit_callback: Callable[[], None] | None = None,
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
        if commit_callback is not None:
            commit_callback()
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

    _remove_superseded_image_best_effort(old_image, image)
    return screen


def _copy_device_mesh(source_object):
    return source_object.data.copy()


def _collection_contains(root_collection, target_collection) -> bool:
    if root_collection is target_collection:
        return True
    return any(
        _collection_contains(child_collection, target_collection)
        for child_collection in root_collection.children
    )


def _active_output_collection():
    scene_collection = bpy.context.scene.collection
    active_collection = bpy.context.collection
    resource_collection = bpy.data.collections.get(RESOURCE_COLLECTION_NAME)
    if (
        active_collection is None
        or not _collection_contains(scene_collection, active_collection)
        or (
            resource_collection is not None
            and _collection_contains(resource_collection, active_collection)
        )
    ):
        return scene_collection
    return active_collection


def _link_device_to_active_scene(screen) -> None:
    if screen.users_collection:
        raise ScreenPlacementError(
            "Generated device already belongs to a collection"
        )
    active_collection = _active_output_collection()
    active_collection.objects.link(screen)
    if tuple(screen.users_collection) != (active_collection,):
        raise ScreenPlacementError(
            "Generated device collection membership is not unique"
        )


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


def _remove_image_best_effort(image) -> None:
    try:
        _remove_image(image)
    except Exception:
        try:
            if image is not None and image.users == 0:
                bpy.data.images.remove(image, do_unlink=True)
        except Exception:
            pass


def _superseded_image_is_removable(old_image, new_image) -> bool:
    return bool(
        old_image is not None
        and old_image != new_image
        and old_image.get("screen_sync_generated")
        and old_image.users == 0
    )


def _remove_superseded_image_best_effort(old_image, new_image) -> None:
    try:
        if _superseded_image_is_removable(old_image, new_image):
            _remove_image_best_effort(old_image)
    except Exception:
        pass
