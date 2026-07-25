from dataclasses import dataclass


@dataclass(frozen=True)
class InterfaceManifestItem:
    item_type: str
    identifier: str | int
    name: str
    socket_type: str | None
    in_out: str | None
    parent_panel_identifier: int | None
    description: str


INTERFACE_MANIFEST = (
    InterfaceManifestItem(
        "SOCKET", "Socket_1", "Geometry", "NodeSocketGeometry", "OUTPUT", None, ""
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_14", "CIDScreenBevel", "NodeSocketMaterial", "INPUT", None, ""
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_15", "CIDBody", "NodeSocketMaterial", "INPUT", None, ""
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_16", "CIDScreen", "NodeSocketMaterial", "INPUT", None, ""
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_17", "Body_On/Off", "NodeSocketBool", "INPUT", None, ""
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_18", "ScreenBevel_On/Off", "NodeSocketBool", "INPUT", None, ""
    ),
    InterfaceManifestItem("PANEL", 12, "Unit_mm", None, None, None, ""),
    InterfaceManifestItem(
        "SOCKET", "Socket_2", "Width", "NodeSocketFloat", "INPUT", 12, "Unit_mm"
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_3", "Height", "NodeSocketFloat", "INPUT", 12, ""
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_4", "ScreenBevel", "NodeSocketFloat", "INPUT", 12, "mm"
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_5", "Device_Tickness", "NodeSocketFloat", "INPUT", 12, ""
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_9", "Device_ThicknessScale", "NodeSocketFloat", "INPUT", 12, ""
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_6", "BevelAmount", "NodeSocketFloat", "INPUT", 12, ""
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_7", "BevelSegments", "NodeSocketInt", "INPUT", 12,
        "How many pieces is an edge beveled into, or, for vertex bevels, how many segments on the arcs between the edges.",
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_8", "BevelShape", "NodeSocketFloat", "INPUT", 12,
        "Superellipse shape parameter, used when there is no Profile, and also used for Arc and Patch miters",
    ),
    InterfaceManifestItem("PANEL", 27, "CurveDeform", None, None, None, "Deform along the Curve "),
    InterfaceManifestItem(
        "SOCKET", "Socket_19", "X/Y Vertices", "NodeSocketInt", "INPUT", 27,
        "Increase vertices to better deform with Curve",
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_26", "CurveDeform/On/Off", "NodeSocketBool", "INPUT", 27, ""
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_24", "CurveDeform", "NodeSocketObject", "INPUT", 27,
        "Choose A curve to follow",
    ),
    InterfaceManifestItem(
        "SOCKET", "Socket_28", "Axis", "NodeSocketVector", "INPUT", 27, ""
    ),
)

MODIFIER_DEFAULTS = (
    ("Socket_2", 65.0),
    ("Socket_3", 65.0),
    ("Socket_4", 7.0),
    ("Socket_5", 10.0),
    ("Socket_6", 0.005),
    ("Socket_7", 10),
    ("Socket_8", 0.5),
    ("Socket_9", 1.0),
    ("Socket_19", 2),
    ("Socket_24", None),
    ("Socket_26", False),
    ("Socket_28", (-1.0, 0.0, 0.0)),
)

MILLIMETER_METADATA = (
    (12, "Unit_mm"),
    ("Socket_2", "Unit_mm"),
    ("Socket_4", "mm"),
)
SCENE_UNIT_SETTINGS = ("METRIC", "METERS", 1.0)

SHIPPED_DATABLOCK_NAMES = {
    "objects": ("ScreenCreator_Base",),
    "collections": ("Screen Sync Resources",),
    "meshes": ("Plane",),
    "materials": ("CID_Body", "CID_Screen", "CID_ScreenBevel.001"),
    "node_groups": (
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
    ),
    "images": ("pixel_LCD.png", "pixel_crt.jpg"),
}

EXPECTED_COLLECTION_OBJECT_EDGES = (
    ("Screen Sync Resources", "ScreenCreator_Base"),
)
EXPECTED_COLLECTION_CHILD_EDGES = ()
EXPECTED_OBJECT_MESH_EDGES = (("ScreenCreator_Base", "Plane"),)
EXPECTED_OBJECT_MATERIAL_EDGES = (
    ("ScreenCreator_Base", 0, "CID_Body"),
    ("ScreenCreator_Base", 1, "CID_Screen"),
    ("ScreenCreator_Base", 2, "CID_Screen"),
)
EXPECTED_MESH_MATERIAL_EDGES = (
    ("Plane", 0, "CID_Body"),
    ("Plane", 1, "CID_Screen"),
    ("Plane", 2, "CID_Screen"),
)
EXPECTED_OBJECT_MODIFIER_EDGES = (
    ("ScreenCreator_Base", "Bevel", "BEVEL", None),
    ("ScreenCreator_Base", "ScreenCreation", "NODES", "ScreenCreator"),
)
EXPECTED_MODIFIER_ID_EDGES = (
    ("ScreenCreator_Base", "ScreenCreation", "Socket_14", "CID_ScreenBevel.001"),
    ("ScreenCreator_Base", "ScreenCreation", "Socket_15", "CID_Body"),
    ("ScreenCreator_Base", "ScreenCreation", "Socket_16", "CID_Screen"),
)
EXPECTED_NODE_GROUP_EDGES = (
    ("material", "CID_Body", "Group", "ShaderNodeGroup", "brushed_metal"),
    ("material", "CID_Screen", "Group", "ShaderNodeGroup", "Pixelise"),
    ("material", "CID_Screen", "Group.001", "ShaderNodeGroup", "CRT/LCD Shader"),
    ("material", "CID_Screen", "Group.002", "ShaderNodeGroup", "Screen glass"),
    ("material", "CID_ScreenBevel.001", "Group", "ShaderNodeGroup", "wave glass"),
    ("material", "CID_ScreenBevel.001", "Group.001", "ShaderNodeGroup", ".sl_incompatible_render_engine"),
    ("node_group", "ScreenCreator", "Curve Deform", "GeometryNodeGroup", "Curve Deform"),
    ("node_group", "brushed_metal", "Group", "ShaderNodeGroup", "vector_detect.013"),
    ("node_group", "brushed_metal", "Group.001", "ShaderNodeGroup", "normal_bake"),
    ("node_group", "wave glass", "Group", "ShaderNodeGroup", "COORD DETECT.064"),
)
EXPECTED_IMAGE_NODE_EDGES = (
    ("node_group", "CRT/LCD Shader", "Image Texture", "ShaderNodeTexImage", "pixel_crt.jpg"),
    ("node_group", "CRT/LCD Shader", "Image Texture.001", "ShaderNodeTexImage", "pixel_LCD.png"),
)


def _raise(error_type, message: str) -> None:
    raise error_type(message)


def _interface_item_by_identifier(interface_items, identifier):
    for item in interface_items:
        if item.identifier == identifier:
            return item
    return None


def ordered_interface_manifest(node_group) -> tuple[InterfaceManifestItem, ...]:
    manifest = []
    for item in node_group.interface.items_tree:
        parent = getattr(item, "parent", None)
        parent_panel_identifier = getattr(parent, "identifier", 0)
        if (
            getattr(parent, "item_type", None) != "PANEL"
            or parent_panel_identifier == 0
        ):
            parent_panel_identifier = None
        manifest.append(
            InterfaceManifestItem(
                item_type=item.item_type,
                identifier=item.identifier,
                name=item.name,
                socket_type=getattr(item, "socket_type", None),
                in_out=getattr(item, "in_out", None),
                parent_panel_identifier=parent_panel_identifier,
                description=getattr(item, "description", ""),
            )
        )
    return tuple(manifest)


def validate_interface_manifest(node_group, error_type) -> None:
    actual_manifest = ordered_interface_manifest(node_group)
    if actual_manifest != INTERFACE_MANIFEST:
        _raise(
            error_type,
            f"Interface manifest mismatch: expected={INTERFACE_MANIFEST!r} "
            f"actual={actual_manifest!r}",
        )


def validate_modifier_defaults(modifier, error_type) -> None:
    inputs = modifier.properties.inputs
    for socket_id, expected_value in MODIFIER_DEFAULTS:
        try:
            actual_value = getattr(inputs, socket_id).value
        except AttributeError:
            _raise(error_type, f"Missing modifier input default: {socket_id}")
        if isinstance(expected_value, tuple):
            actual_value = tuple(actual_value)
        if isinstance(expected_value, float):
            values_match = abs(actual_value - expected_value) <= 0.00001
        else:
            values_match = actual_value == expected_value
        if not values_match:
            _raise(
                error_type,
                f"Modifier input default: {socket_id}={actual_value!r}",
            )


def _datablock_name(datablock):
    return getattr(datablock, "name", None)


def _node_tree_edges(owner_kind: str, owner_name: str, node_tree):
    group_edges = []
    image_edges = []
    for node in node_tree.nodes:
        nested_group = getattr(node, "node_tree", None)
        if nested_group is not None:
            group_edges.append(
                (
                    owner_kind,
                    owner_name,
                    node.name,
                    node.bl_idname,
                    nested_group.name,
                )
            )
        image = getattr(node, "image", None)
        if image is not None:
            image_edges.append(
                (
                    owner_kind,
                    owner_name,
                    node.name,
                    node.bl_idname,
                    image.name,
                )
            )
    return group_edges, image_edges


def dependency_topology(bpy):
    collection_object_edges = []
    collection_child_edges = []
    object_mesh_edges = []
    object_material_edges = []
    mesh_material_edges = []
    object_modifier_edges = []
    modifier_id_edges = []
    node_group_edges = []
    image_node_edges = []

    for collection in bpy.data.collections:
        collection_object_edges.extend(
            (collection.name, source_object.name)
            for source_object in collection.objects
        )
        collection_child_edges.extend(
            (collection.name, child_collection.name)
            for child_collection in collection.children
        )

    for source_object in bpy.data.objects:
        object_mesh_edges.append((source_object.name, _datablock_name(source_object.data)))
        object_material_edges.extend(
            (source_object.name, index, _datablock_name(material_slot.material))
            for index, material_slot in enumerate(source_object.material_slots)
        )
        for modifier in source_object.modifiers:
            object_modifier_edges.append(
                (
                    source_object.name,
                    modifier.name,
                    modifier.type,
                    _datablock_name(getattr(modifier, "node_group", None)),
                )
            )
            if modifier.type != "NODES":
                continue
            for property_definition in modifier.properties.inputs.bl_rna.properties:
                if property_definition.identifier in {"rna_type", "name"}:
                    continue
                input_value = getattr(
                    getattr(
                        modifier.properties.inputs,
                        property_definition.identifier,
                        None,
                    ),
                    "value",
                    None,
                )
                if isinstance(input_value, bpy.types.ID):
                    modifier_id_edges.append(
                        (
                            source_object.name,
                            modifier.name,
                            property_definition.identifier,
                            input_value.name,
                        )
                    )

    for mesh in bpy.data.meshes:
        mesh_material_edges.extend(
            (mesh.name, index, _datablock_name(material))
            for index, material in enumerate(mesh.materials)
        )

    for material in bpy.data.materials:
        group_edges, image_edges = _node_tree_edges(
            "material", material.name, material.node_tree
        )
        node_group_edges.extend(group_edges)
        image_node_edges.extend(image_edges)

    for node_group in bpy.data.node_groups:
        group_edges, image_edges = _node_tree_edges(
            "node_group", node_group.name, node_group
        )
        node_group_edges.extend(group_edges)
        image_node_edges.extend(image_edges)

    return {
        "collection object": tuple(sorted(collection_object_edges)),
        "collection child": tuple(sorted(collection_child_edges)),
        "object mesh": tuple(sorted(object_mesh_edges)),
        "object material": tuple(sorted(object_material_edges)),
        "mesh material": tuple(sorted(mesh_material_edges)),
        "object modifier": tuple(sorted(object_modifier_edges)),
        "modifier ID": tuple(sorted(modifier_id_edges)),
        "node group": tuple(sorted(node_group_edges)),
        "image node": tuple(sorted(image_node_edges)),
    }


def validate_dependency_topology(bpy, error_type) -> None:
    expected_topology = {
        "collection object": EXPECTED_COLLECTION_OBJECT_EDGES,
        "collection child": EXPECTED_COLLECTION_CHILD_EDGES,
        "object mesh": EXPECTED_OBJECT_MESH_EDGES,
        "object material": EXPECTED_OBJECT_MATERIAL_EDGES,
        "mesh material": EXPECTED_MESH_MATERIAL_EDGES,
        "object modifier": EXPECTED_OBJECT_MODIFIER_EDGES,
        "modifier ID": EXPECTED_MODIFIER_ID_EDGES,
        "node group": EXPECTED_NODE_GROUP_EDGES,
        "image node": EXPECTED_IMAGE_NODE_EDGES,
    }
    actual_topology = dependency_topology(bpy)
    for edge_type, expected_edges in expected_topology.items():
        actual_edges = actual_topology[edge_type]
        if actual_edges != expected_edges:
            _raise(
                error_type,
                f"Dependency topology mismatch for {edge_type}: "
                f"expected={expected_edges!r} actual={actual_edges!r}",
            )


def validate_shipped_datablocks_local_editable(bpy, error_type) -> None:
    for inventory_name in SHIPPED_DATABLOCK_NAMES:
        for datablock in getattr(bpy.data, inventory_name):
            if datablock.library is not None:
                _raise(
                    error_type,
                    f"Linked shipped {inventory_name}: {datablock.name}",
                )
            if not getattr(datablock, "is_editable", True):
                _raise(
                    error_type,
                    f"Read-only shipped {inventory_name}: {datablock.name}",
                )
    for material in bpy.data.materials:
        node_tree = material.node_tree
        if node_tree is None:
            continue
        if getattr(node_tree, "library", None) is not None:
            _raise(error_type, f"Linked material node tree: {material.name}")
        if not getattr(node_tree, "is_editable", True):
            _raise(error_type, f"Read-only material node tree: {material.name}")


def validate_millimeter_semantics(scene, node_group, error_type) -> None:
    unit_settings = scene.unit_settings
    actual_units = (
        unit_settings.system,
        unit_settings.length_unit,
        unit_settings.scale_length,
    )
    if actual_units != SCENE_UNIT_SETTINGS:
        _raise(
            error_type,
            f"Scene unit settings: expected={SCENE_UNIT_SETTINGS!r} "
            f"actual={actual_units!r}",
        )
    interface_items = node_group.interface.items_tree
    for identifier, expected_value in MILLIMETER_METADATA:
        item = _interface_item_by_identifier(interface_items, identifier)
        if item is None:
            _raise(error_type, f"Missing millimeter metadata: {identifier}")
        actual_value = item.name if isinstance(identifier, int) else item.description
        if actual_value != expected_value:
            _raise(
                error_type,
                f"Millimeter metadata: {identifier}={actual_value!r}",
            )
