from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import bpy

from .constants import (
    RESOURCE_COLLECTION_NAME,
    RESOURCE_LIBRARY_FILENAME,
    SOURCE_OBJECT_NAME,
    TEMPLATE_VERSION,
)
from .screen_service import ScreenSyncError, SourceContract, validate_source_contract


_TEMPLATE_VERSION_KEY = "screen_sync_template_version"
_BACKUP_MARKER = "__ScreenSyncBackup_"
_INVENTORY_NAMES = (
    "objects",
    "meshes",
    "materials",
    "node_groups",
    "images",
    "collections",
)
_ROLLBACK_ORDER = (
    "objects",
    "collections",
    "meshes",
    "materials",
    "node_groups",
    "images",
)
_MISSING = object()


@dataclass(frozen=True)
class RestoreResult:
    template_object_name: str
    backup_object_name: str
    template_version: str


@dataclass(frozen=True)
class _RenameJournalEntry:
    inventory_name: str
    datablock: object
    canonical_name: str
    original_fake_user: bool | None


def resource_library_path() -> Path:
    return Path(__file__).resolve().parent / "resources" / RESOURCE_LIBRARY_FILENAME


def _missing_library_error(library_path: Path) -> ScreenSyncError:
    return ScreenSyncError(
        "Bundled template resource library is missing. "
        "Reinstall the Screen Sync add-on. "
        f"Expected: {library_path}"
    )


def _require_resource_library() -> Path:
    library_path = resource_library_path()
    if not library_path.is_file():
        raise _missing_library_error(library_path)
    return library_path


def ensure_template_resources() -> SourceContract:
    try:
        contract = validate_source_contract()
    except ScreenSyncError as error:
        if _local_exact_datablock("objects", SOURCE_OBJECT_NAME) is not None:
            _require_resource_library()
            raise ScreenSyncError(
                f"{error}. Use Restore Bundled Template."
            ) from error
        return _append_bundled_template()

    if not _contract_graph_is_local_editable(contract):
        if _local_exact_datablock("objects", SOURCE_OBJECT_NAME) is not None:
            _require_resource_library()
            raise ScreenSyncError(
                f"{SOURCE_OBJECT_NAME} local editable graph. "
                "Use Restore Bundled Template."
            )
        return _append_bundled_template()
    resource_collection = _local_exact_datablock(
        "collections",
        RESOURCE_COLLECTION_NAME,
    )
    _normalize_valid_template(contract, resource_collection)
    return contract


def restore_bundled_template() -> RestoreResult:
    source_object = _local_exact_datablock("objects", SOURCE_OBJECT_NAME)
    if source_object is None:
        raise ScreenSyncError(SOURCE_OBJECT_NAME)

    library_path = _require_resource_library()

    inventory_before = _capture_inventory()
    resource_collection = _local_exact_datablock(
        "collections",
        RESOURCE_COLLECTION_NAME,
    )
    collection_state = _capture_collection_state(resource_collection)
    source_state = _capture_object_state(source_object)
    renamed_datablocks = []
    try:
        canonical_names = _read_canonical_names(library_path)
        timestamp = _utc_backup_timestamp()
        renamed_datablocks.extend(
            _rename_canonical_conflicts(canonical_names, timestamp)
        )
        resource_collection = _repair_template_placement(
            source_object,
            hide_object=False,
            fill_missing_metadata=False,
        )
        contract = _append_bundled_template()
        _preserve_successful_backups(renamed_datablocks)
        _repair_template_placement(
            source_object,
            hide_object=False,
            fill_missing_metadata=False,
        )
        return RestoreResult(
            template_object_name=contract.source_object.name,
            backup_object_name=source_object.name,
            template_version=TEMPLATE_VERSION,
        )
    except Exception as error:
        _rollback_transaction(
            inventory_before,
            renamed_datablocks,
            resource_collection,
            collection_state,
            source_object,
            source_state,
            error,
        )
        raise


def _append_bundled_template() -> SourceContract:
    library_path = _require_resource_library()

    inventory_before = _capture_inventory()
    existing_collection = _local_exact_datablock(
        "collections",
        RESOURCE_COLLECTION_NAME,
    )
    existing_collection_state = _capture_collection_state(existing_collection)
    renamed_datablocks = []
    try:
        with _load_resource_library(str(library_path), link=False) as (
            data_from,
            data_to,
        ):
            if RESOURCE_COLLECTION_NAME not in data_from.collections:
                raise ScreenSyncError(
                    f"Missing resource collection: {RESOURCE_COLLECTION_NAME}"
                )
            canonical_names = {
                inventory_name: tuple(getattr(data_from, inventory_name))
                for inventory_name in _INVENTORY_NAMES
            }
            renamed_datablocks.extend(
                _rename_canonical_conflicts(canonical_names)
            )
            data_to.collections = [RESOURCE_COLLECTION_NAME]

        appended_collection = data_to.collections[0]
        if appended_collection is None:
            raise ScreenSyncError(
                f"Failed to append resource collection: {RESOURCE_COLLECTION_NAME}"
            )
        resource_collection = _adopt_resource_collection(
            appended_collection,
            existing_collection,
        )
        _link_resource_collection(resource_collection)
        _configure_template(resource_collection)
        contract = validate_source_contract()
        if not _contract_graph_is_local_editable(contract):
            raise ScreenSyncError(
                f"{SOURCE_OBJECT_NAME} local editable graph"
            )
        _preserve_successful_backups(renamed_datablocks)
        return contract
    except Exception as error:
        _rollback_transaction(
            inventory_before,
            renamed_datablocks,
            existing_collection,
            existing_collection_state,
            original_error=error,
        )
        raise


def _capture_inventory() -> dict[str, set[int]]:
    return {
        inventory_name: {
            datablock.as_pointer()
            for datablock in getattr(bpy.data, inventory_name)
        }
        for inventory_name in _INVENTORY_NAMES
    }


def _exact_datablocks(inventory_name, canonical_name):
    return [
        datablock
        for datablock in getattr(bpy.data, inventory_name)
        if datablock.name == canonical_name
    ]


def _local_exact_datablock(inventory_name, canonical_name):
    for datablock in _exact_datablocks(inventory_name, canonical_name):
        if datablock.library is None and datablock.is_editable:
            return datablock
    return None


def _contract_graph_is_local_editable(contract) -> bool:
    if (
        _local_exact_datablock("objects", SOURCE_OBJECT_NAME)
        is not contract.source_object
        or contract.source_material.library is not None
        or not contract.source_material.is_editable
        or contract.modifier.node_group is None
        or contract.modifier.node_group.library is not None
        or not contract.modifier.node_group.is_editable
    ):
        return False
    return all(
        datablock.library is None
        and getattr(datablock, "is_editable", True)
        for datablock in _reachable_template_datablocks(
            contract.source_object
        )
    )


def _reachable_template_datablocks(source_object):
    pending = [(source_object, True)]
    visited = set()
    expanded = set()
    while pending:
        datablock, expand_collection = pending.pop()
        if datablock is None or not isinstance(datablock, bpy.types.ID):
            continue
        pointer = datablock.as_pointer()
        if pointer not in visited:
            visited.add(pointer)
            yield datablock
        if (
            isinstance(datablock, bpy.types.Collection)
            and not expand_collection
        ):
            continue
        if pointer in expanded:
            continue
        expanded.add(pointer)
        pending.extend(_direct_template_dependencies(datablock))


def _direct_template_dependencies(datablock):
    if isinstance(datablock, bpy.types.Object):
        dependencies = [
            (datablock.data, True),
            (getattr(datablock, "instance_collection", None), True),
            *(
                (resource_collection, False)
                for resource_collection in datablock.users_collection
            ),
            *(
                (material_slot.material, True)
                for material_slot in datablock.material_slots
            ),
        ]
        for modifier in datablock.modifiers:
            dependencies.extend(
                (dependency, True)
                for dependency in _modifier_id_dependencies(modifier)
            )
        return dependencies
    if isinstance(datablock, bpy.types.Mesh):
        return [
            (material, True)
            for material in datablock.materials
        ]
    if isinstance(datablock, bpy.types.Material):
        return [(datablock.node_tree, True)]
    if isinstance(datablock, bpy.types.NodeTree):
        dependencies = []
        for node in datablock.nodes:
            dependencies.extend(
                (dependency, True)
                for dependency in _rna_id_dependencies(node)
            )
            for socket in (*node.inputs, *node.outputs):
                default_value = getattr(socket, "default_value", None)
                if isinstance(default_value, bpy.types.ID):
                    dependencies.append((default_value, True))
        return dependencies
    if isinstance(datablock, bpy.types.Collection):
        return [
            *((source_object, True) for source_object in datablock.objects),
            *((child_collection, True) for child_collection in datablock.children),
        ]
    return []


def _modifier_id_dependencies(modifier):
    dependencies = list(_rna_id_dependencies(modifier))
    modifier_inputs = getattr(
        getattr(modifier, "properties", None),
        "inputs",
        None,
    )
    if modifier_inputs is None:
        return dependencies
    for property_definition in modifier_inputs.bl_rna.properties:
        if property_definition.identifier in {"rna_type", "name"}:
            continue
        input_value = getattr(
            getattr(
                modifier_inputs,
                property_definition.identifier,
                None,
            ),
            "value",
            None,
        )
        if isinstance(input_value, bpy.types.ID):
            dependencies.append(input_value)
    return dependencies


def _rna_id_dependencies(owner):
    dependencies = []
    for property_definition in owner.bl_rna.properties:
        if (
            property_definition.identifier == "rna_type"
            or property_definition.type != "POINTER"
        ):
            continue
        try:
            value = getattr(owner, property_definition.identifier)
        except (AttributeError, RuntimeError):
            continue
        if isinstance(value, bpy.types.ID):
            dependencies.append(value)
    return dependencies


def _ensure_local_resource_collection() -> bpy.types.Collection:
    resource_collection = _local_exact_datablock(
        "collections",
        RESOURCE_COLLECTION_NAME,
    )
    if resource_collection is None:
        resource_collection = bpy.data.collections.new(RESOURCE_COLLECTION_NAME)
    return resource_collection


def _normalize_valid_template(
    contract: SourceContract,
    resource_collection: bpy.types.Collection | None,
) -> None:
    _repair_template_placement(
        contract.source_object,
        hide_object=True,
        fill_missing_metadata=True,
        resource_collection=resource_collection,
    )


def _link_object_to_resource_collection(
    source_object: bpy.types.Object,
    resource_collection: bpy.types.Collection,
) -> None:
    if not any(
        candidate is source_object
        for candidate in resource_collection.objects
    ):
        resource_collection.objects.link(source_object)


def _link_collection_to_active_scene(
    resource_collection: bpy.types.Collection,
) -> None:
    scene_children = bpy.context.scene.collection.children
    if not any(child is resource_collection for child in scene_children):
        scene_children.link(resource_collection)


def _set_placement_visibility(
    source_object: bpy.types.Object,
    resource_collection: bpy.types.Collection,
    hide_object: bool,
) -> None:
    _show_resource_collection(resource_collection)
    source_object.hide_viewport = hide_object
    source_object.hide_render = hide_object
    if not hide_object:
        for view_layer in bpy.context.scene.view_layers:
            source_object.hide_set(False, view_layer=view_layer)


def _set_missing_placement_metadata(
    source_object: bpy.types.Object,
    resource_collection: bpy.types.Collection,
    fill_missing_metadata: bool,
) -> None:
    if not fill_missing_metadata:
        return
    if _TEMPLATE_VERSION_KEY not in source_object:
        source_object[_TEMPLATE_VERSION_KEY] = TEMPLATE_VERSION
    if _TEMPLATE_VERSION_KEY not in resource_collection:
        resource_collection[_TEMPLATE_VERSION_KEY] = TEMPLATE_VERSION


def _remove_new_empty_resource_collection(
    original_collection: bpy.types.Collection | None,
    resource_collection: bpy.types.Collection | None,
) -> None:
    if resource_collection is None:
        resource_collection = _local_exact_datablock(
            "collections",
            RESOURCE_COLLECTION_NAME,
        )
    if (
        original_collection is None
        and resource_collection is not None
        and not resource_collection.objects
        and not resource_collection.children
        and resource_collection.library is None
    ):
        bpy.data.collections.remove(resource_collection, do_unlink=True)


def _repair_template_placement(
    source_object: bpy.types.Object,
    *,
    hide_object: bool,
    fill_missing_metadata: bool,
    resource_collection: bpy.types.Collection | None = None,
) -> bpy.types.Collection:
    original_collection = resource_collection
    if original_collection is None:
        original_collection = _local_exact_datablock(
            "collections",
            RESOURCE_COLLECTION_NAME,
        )
    collection_state = _capture_collection_state(original_collection)
    source_state = _capture_object_state(source_object)
    repaired_collection = original_collection
    try:
        if repaired_collection is None:
            repaired_collection = _ensure_local_resource_collection()
        _link_object_to_resource_collection(
            source_object,
            repaired_collection,
        )
        _link_collection_to_active_scene(repaired_collection)
        _set_placement_visibility(
            source_object,
            repaired_collection,
            hide_object,
        )
        _set_missing_placement_metadata(
            source_object,
            repaired_collection,
            fill_missing_metadata,
        )
        return repaired_collection
    except Exception as error:
        rollback_errors = []
        for rollback_action in (
            lambda: _restore_collection_state(
                original_collection,
                collection_state,
            ),
            lambda: _restore_object_state(source_object, source_state),
            lambda: _remove_new_empty_resource_collection(
                original_collection,
                repaired_collection,
            ),
        ):
            try:
                rollback_action()
            except Exception as rollback_error:
                rollback_errors.append(rollback_error)
        if rollback_errors:
            details = "; ".join(
                str(rollback_error)
                for rollback_error in rollback_errors
            )
            raise ScreenSyncError(
                f"Template placement rollback failed: {details}"
            ) from error
        raise


def _layer_collections_for(
    layer_collection,
    resource_collection: bpy.types.Collection,
):
    matches = (
        [layer_collection]
        if layer_collection.collection is resource_collection
        else []
    )
    for child in layer_collection.children:
        matches.extend(_layer_collections_for(child, resource_collection))
    return matches


def _show_resource_collection(resource_collection: bpy.types.Collection) -> None:
    resource_collection.hide_viewport = False
    resource_collection.hide_render = False
    for view_layer in bpy.context.scene.view_layers:
        for layer_collection in _layer_collections_for(
            view_layer.layer_collection,
            resource_collection,
        ):
            layer_collection.exclude = False
            layer_collection.hide_viewport = False


def _capture_collection_state(
    resource_collection: bpy.types.Collection | None,
):
    if resource_collection is None:
        return None
    scene_children = bpy.context.scene.collection.children
    return {
        "hide_viewport": resource_collection.hide_viewport,
        "hide_render": resource_collection.hide_render,
        "template_version": resource_collection.get(
            _TEMPLATE_VERSION_KEY,
            _MISSING,
        ),
        "linked_to_scene": any(
            child is resource_collection for child in scene_children
        ),
        "layer_states": [
            (
                layer_collection,
                layer_collection.exclude,
                layer_collection.hide_viewport,
            )
            for view_layer in bpy.context.scene.view_layers
            for layer_collection in _layer_collections_for(
                view_layer.layer_collection,
                resource_collection,
            )
        ],
    }


def _capture_object_state(source_object: bpy.types.Object):
    return {
        "hide_viewport": source_object.hide_viewport,
        "hide_render": source_object.hide_render,
        "template_version": source_object.get(
            _TEMPLATE_VERSION_KEY,
            _MISSING,
        ),
        "collections": tuple(source_object.users_collection),
        "view_layer_hidden": [
            (
                view_layer,
                _object_hidden_in_view_layer(source_object, view_layer),
            )
            for view_layer in bpy.context.scene.view_layers
        ],
    }


def _object_hidden_in_view_layer(source_object, view_layer):
    try:
        return source_object.hide_get(view_layer=view_layer)
    except RuntimeError:
        return _MISSING


def _read_canonical_names(library_path: Path):
    with _load_resource_library(str(library_path), link=False) as (
        data_from,
        _data_to,
    ):
        if RESOURCE_COLLECTION_NAME not in data_from.collections:
            raise ScreenSyncError(
                f"Missing resource collection: {RESOURCE_COLLECTION_NAME}"
            )
        return {
            inventory_name: tuple(getattr(data_from, inventory_name))
            for inventory_name in _INVENTORY_NAMES
        }


def _load_resource_library(path, link=False):
    return bpy.data.libraries.load(path, link=link)


def _utc_backup_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _backup_name(inventory_name, canonical_name, timestamp):
    datablocks = getattr(bpy.data, inventory_name)
    existing_names = {datablock.name for datablock in datablocks}
    base_name = f"{canonical_name}{_BACKUP_MARKER}{timestamp}"
    if base_name not in existing_names:
        return base_name
    suffix = 1
    while f"{base_name}_{suffix:03d}" in existing_names:
        suffix += 1
    return f"{base_name}_{suffix:03d}"


def _rename_canonical_conflicts(canonical_names, timestamp=None):
    if timestamp is None:
        timestamp = _utc_backup_timestamp()
    renamed_datablocks = []
    try:
        for inventory_name in _INVENTORY_NAMES:
            for canonical_name in canonical_names[inventory_name]:
                for conflicting_datablock in _exact_datablocks(
                    inventory_name,
                    canonical_name,
                ):
                    if (
                        inventory_name == "collections"
                        and canonical_name == RESOURCE_COLLECTION_NAME
                    ):
                        continue
                    if (
                        conflicting_datablock.library is not None
                        or not conflicting_datablock.is_editable
                    ):
                        continue
                    original_fake_user = (
                        conflicting_datablock.use_fake_user
                        if hasattr(conflicting_datablock, "use_fake_user")
                        else None
                    )
                    renamed_datablocks.append(
                        _RenameJournalEntry(
                            inventory_name=inventory_name,
                            datablock=conflicting_datablock,
                            canonical_name=canonical_name,
                            original_fake_user=original_fake_user,
                        )
                    )
                    conflicting_datablock.name = _backup_name(
                        inventory_name,
                        canonical_name,
                        timestamp,
                    )
    except Exception:
        _restore_renamed_datablocks(renamed_datablocks)
        raise
    return renamed_datablocks


def _adopt_resource_collection(
    appended_collection: bpy.types.Collection,
    existing_collection: bpy.types.Collection | None,
) -> bpy.types.Collection:
    if existing_collection is None:
        return appended_collection
    for source_object in tuple(appended_collection.objects):
        existing_collection.objects.link(source_object)
        appended_collection.objects.unlink(source_object)
    bpy.data.collections.remove(appended_collection, do_unlink=True)
    return existing_collection


def _link_resource_collection(resource_collection: bpy.types.Collection) -> None:
    _link_collection_to_active_scene(resource_collection)
    _show_resource_collection(resource_collection)


def _configure_template(resource_collection: bpy.types.Collection) -> None:
    source_object = next(
        (
            candidate
            for candidate in resource_collection.objects
            if candidate.name == SOURCE_OBJECT_NAME
            and candidate.library is None
            and candidate.is_editable
        ),
        None,
    )
    if source_object is None:
        raise ScreenSyncError(SOURCE_OBJECT_NAME)
    source_object.hide_viewport = True
    source_object.hide_render = True
    source_object[_TEMPLATE_VERSION_KEY] = TEMPLATE_VERSION
    resource_collection.hide_viewport = False
    resource_collection.hide_render = False
    resource_collection[_TEMPLATE_VERSION_KEY] = TEMPLATE_VERSION


def _remove_datablock(inventory_name, datablock) -> None:
    getattr(bpy.data, inventory_name).remove(datablock, do_unlink=True)


def _remove_new_datablocks(inventory_before) -> None:
    for inventory_name in _ROLLBACK_ORDER:
        datablocks = getattr(bpy.data, inventory_name)
        stagnant_passes = 0
        removal_errors = []
        while True:
            newly_added = [
                datablock
                for datablock in datablocks
                if datablock.as_pointer() not in inventory_before[inventory_name]
            ]
            if not newly_added:
                break
            count_before = len(newly_added)
            for datablock in newly_added:
                try:
                    _remove_datablock(inventory_name, datablock)
                except Exception as error:
                    removal_errors.append((datablock.name, error))
            remaining = [
                datablock
                for datablock in datablocks
                if datablock.as_pointer() not in inventory_before[inventory_name]
            ]
            if len(remaining) < count_before:
                stagnant_passes = 0
            else:
                stagnant_passes += 1
            if stagnant_passes >= 2:
                details = ", ".join(
                    f"{name}: {error}"
                    for name, error in removal_errors
                )
                raise ScreenSyncError(
                    f"Failed to clean up new {inventory_name}: {details}"
                )


def _restore_renamed_datablocks(renamed_datablocks) -> None:
    for journal_entry in reversed(renamed_datablocks):
        journal_entry.datablock.name = journal_entry.canonical_name
        if journal_entry.original_fake_user is not None:
            journal_entry.datablock.use_fake_user = (
                journal_entry.original_fake_user
            )


def _preserve_successful_backups(renamed_datablocks) -> None:
    durable_inventory_names = {
        "meshes",
        "materials",
        "node_groups",
        "images",
        "collections",
    }
    for journal_entry in renamed_datablocks:
        if (
            journal_entry.inventory_name in durable_inventory_names
            and journal_entry.original_fake_user is not None
        ):
            journal_entry.datablock.use_fake_user = True


def _restore_collection_state(resource_collection, collection_state) -> None:
    if resource_collection is None or collection_state is None:
        return
    resource_collection.hide_viewport = collection_state["hide_viewport"]
    resource_collection.hide_render = collection_state["hide_render"]
    template_version = collection_state["template_version"]
    if template_version is _MISSING:
        resource_collection.pop(_TEMPLATE_VERSION_KEY, None)
    else:
        resource_collection[_TEMPLATE_VERSION_KEY] = template_version

    scene_children = bpy.context.scene.collection.children
    linked_to_scene = any(child is resource_collection for child in scene_children)
    if collection_state["linked_to_scene"] and not linked_to_scene:
        scene_children.link(resource_collection)
    elif not collection_state["linked_to_scene"] and linked_to_scene:
        scene_children.unlink(resource_collection)
    for layer_collection, exclude, hide_viewport in collection_state[
        "layer_states"
    ]:
        layer_collection.exclude = exclude
        layer_collection.hide_viewport = hide_viewport


def _restore_object_state(source_object, source_state) -> None:
    original_collections = source_state["collections"]
    for resource_collection in tuple(source_object.users_collection):
        if not any(
            resource_collection is original_collection
            for original_collection in original_collections
        ):
            resource_collection.objects.unlink(source_object)
    for original_collection in original_collections:
        if not any(
            candidate is source_object
            for candidate in original_collection.objects
        ):
            original_collection.objects.link(source_object)
    source_object.hide_viewport = source_state["hide_viewport"]
    source_object.hide_render = source_state["hide_render"]
    template_version = source_state["template_version"]
    if template_version is _MISSING:
        source_object.pop(_TEMPLATE_VERSION_KEY, None)
    else:
        source_object[_TEMPLATE_VERSION_KEY] = template_version
    for view_layer, hidden in source_state["view_layer_hidden"]:
        if hidden is not _MISSING:
            source_object.hide_set(hidden, view_layer=view_layer)


def _rollback_transaction(
    inventory_before,
    renamed_datablocks,
    resource_collection,
    collection_state,
    source_object=None,
    source_state=None,
    original_error=None,
) -> None:
    rollback_errors = []
    for rollback_action in (
        lambda: _remove_new_datablocks(inventory_before),
        lambda: _restore_renamed_datablocks(renamed_datablocks),
        lambda: _restore_collection_state(resource_collection, collection_state),
        lambda: (
            _restore_object_state(source_object, source_state)
            if source_object is not None and source_state is not None
            else None
        ),
    ):
        try:
            rollback_action()
        except Exception as error:
            rollback_errors.append(error)
    if rollback_errors:
        details = "; ".join(str(error) for error in rollback_errors)
        raise ScreenSyncError(
            f"Template resource rollback failed: {details}"
        ) from original_error
