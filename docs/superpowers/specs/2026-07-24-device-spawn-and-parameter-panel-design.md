# Device Spawn and Parameter Panel Design

## Goal

Extend Figma Screen Sync so users can create a screen device without importing
an image and can configure the supported `ScreenCreator` Geometry Nodes inputs
directly from the add-on panel.

`ScreenTool_v01d.blend` is the source of truth for the bundled template and its
Geometry Nodes interface.

## Units

All physical dimensions are millimeters.

The panel must state this explicitly through a `Device Dimensions (mm)` section
title and millimeter-aware labels or descriptions. Spawn and import result
messages must display physical dimensions with the `mm` suffix. Dimension values
must continue to map directly to the Geometry Nodes inputs, which already use
millimeters.

Dimension controls are:

- Width
- Height
- Screen Bevel
- Device Thickness
- Bevel Amount

`Thickness Scale`, `Bevel Shape`, vectors, toggles, counts, and material inputs
are not millimeter values.

## Source Contract

The updated bundled template must preserve these stable identifiers:

- source object: `ScreenCreator_Base`
- Geometry Nodes modifier: `ScreenCreation`
- Geometry Nodes group: `ScreenCreator`
- screen material: `CID_Screen`
- body material: `CID_Body`
- screen-bevel material: `CID_ScreenBevel.001`
- screen material socket: `Socket_16`
- width socket: `Socket_2`
- height socket: `Socket_3`

The bundled template version must increase when the v01d template replaces the
current embedded library.

## Operating Modes

### Next-Device Mode

When no Screen Sync-generated device is selected, the panel controls describe
the next device. The user can set parameters and select **Spawn Device** without
choosing a Figma frame or local image.

### Selected-Device Mode

When a Screen Sync-generated device is selected, the same controls read the
device's current Geometry Nodes values and update that device live.

Selection changes must refresh the visible values. Deleting, renaming, or
deselecting a generated device must safely return the panel to next-device
mode.

## Device Creation

All creation paths must use one shared device-creation service:

- direct **Spawn Device**
- Figma bridge payload
- local PNG/JPG import

The service must:

1. ensure the bundled template resources are available;
2. duplicate `ScreenCreator_Base`;
3. apply the requested Geometry Nodes parameters;
4. create a uniquely named generated object;
5. place it in the active scene collection, outside `Screen Sync Resources`;
6. mark it as Screen Sync-generated;
7. duplicate only `CID_Screen`;
8. keep `CID_Body` and `CID_ScreenBevel.001` shared.

Each generated device therefore owns an independent screen material while body
and screen-bevel materials remain shared.

When no image is supplied, the duplicated `CID_Screen` retains the bundled
default appearance from `ScreenTool_v01d.blend`. Figma and local-image paths
replace the image texture inside the duplicated screen material.

## Exposed Controls

The UI uses a curated mapping to the v01d socket identifiers rather than
automatically rendering arbitrary Geometry Nodes sockets.

### Device

- `Body On/Off` — `Socket_17`
- `Screen Bevel On/Off` — `Socket_18`

### Device Dimensions (mm)

- `Width (mm)` — `Socket_2`
- `Height (mm)` — `Socket_3`
- `Screen Bevel (mm)` — `Socket_4`
- `Device Thickness (mm)` — `Socket_5`
- `Thickness Scale` — `Socket_9`

### Edge Bevel

- `Bevel Amount (mm)` — `Socket_6`
- `Bevel Segments` — `Socket_7`
- `Bevel Shape` — `Socket_8`

### Curve Deform

- `Enable` — `Socket_26`
- `X/Y Vertices` — `Socket_19`
- `Curve Object` — `Socket_24`
- `Axis` — `Socket_28`

The material sockets remain managed internally and are not exposed in the
panel.

## Panel Layout

The Screen Sync panel is organized in this order:

1. connection status and Start/Disconnect;
2. Import PNG/JPG;
3. Device;
4. Device Dimensions (mm);
5. Edge Bevel;
6. Curve Deform;
7. Spawn Device action or selected-device status.

Curve-specific controls may remain visible when deformation is disabled, but
the UI must communicate that a curve object is required for visible
deformation.

## State Model

Next-device settings belong to scene-level add-on properties so they persist in
the `.blend` file and can be used when no generated object is selected.

Selected-device values come from the selected object's Geometry Nodes modifier.
Editing a control in selected-device mode writes to that modifier. Editing in
next-device mode writes to the scene defaults used by the next spawn.

The property layer must isolate UI state synchronization from the creation
service so Figma, local-image, and direct-spawn operations share the same
parameter application logic.

## Validation and Errors

- Width and height must be greater than zero.
- Integer controls must respect the node interface minimums.
- Bevel shape must remain between zero and one.
- Curve Deform may be enabled without a selected curve, but the panel displays
  guidance instead of failing device creation.
- Missing or incompatible template resources produce actionable errors.
- Failed creation must not leave partial objects or materials.
- Failed template initialization must not start the bridge.

## Compatibility

Existing customized valid `ScreenCreator_Base` objects remain preserved by the
template-resource service. Users can explicitly select **Restore Bundled
Template** to adopt the new v01d bundled source in an existing file.

Existing Figma and local-image workflows retain:

- 160 DPI physical-size conversion;
- independent designs per generated screen;
- authenticated local bridge behavior;
- project-local packed texture persistence;
- safe bridge shutdown on file load and Blender exit.

## Verification

Automated verification must cover:

- extraction and validation of the v01d bundled dependency graph;
- direct spawn in a blank Blender file;
- every curated socket mapping and default;
- explicit millimeter labels and result messages;
- selected-device live editing;
- next-device scene settings;
- unique object naming;
- independent `CID_Screen` per device;
- shared body and screen-bevel materials;
- default screen appearance without an image;
- Figma and local-image regression paths;
- curve toggle, curve-object assignment, vertices, and axis;
- transactional cleanup after creation failure;
- save/reopen persistence;
- exact deterministic package allowlists;
- Python, Figma plugin, Blender integration, and template-library validation.

The release package and GitHub release must be rebuilt only after the complete
verification matrix passes.
