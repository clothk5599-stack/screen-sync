# Device Spawn and Parameter Panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let users spawn a device without an image and configure every supported `ScreenCreator` v01d parameter directly from the Blender add-on panel.

**Architecture:** Rebuild the embedded template from `ScreenTool_v01d.blend`, define a curated typed parameter contract, and route direct spawn, Figma sync, and local-image import through one transactional creation service. A focused Blender property bridge presents scene defaults in next-device mode and modifier-backed values in selected-device mode, while the panel remains a thin renderer.

**Tech Stack:** Blender 5.2 Python API, Geometry Nodes modifier input properties, Python `unittest`, background Blender integration scripts, deterministic shell/ZIP packaging, Node test runner for the Figma plugin.

## Global Constraints

- `ScreenTool_v01d.blend` is the source of truth for the bundled template.
- All physical dimensions are millimeters and must be explicitly labeled with `mm`.
- Keep `ScreenCreator_Base`, `ScreenCreation`, `ScreenCreator`, `CID_Screen`, `CID_Body`, and `CID_ScreenBevel.001` stable.
- Direct spawn, Figma sync, and local-image import must share one creation service.
- Duplicate only `CID_Screen`; keep `CID_Body` and `CID_ScreenBevel.001` shared.
- A no-image device keeps the bundled default `CID_Screen` appearance.
- Expose the curated v01d sockets, including all Curve Deform controls.
- Preserve the authenticated loopback bridge, project-local packed textures, safe load/exit shutdown, and 160 DPI conversion.
- Preserve valid customized templates; adoption of the updated bundled source in an existing file remains explicit through **Restore Bundled Template**.
- Verification tier: Tier 4 because the embedded template, creation architecture, UI, package, and public release all change.

---

### Task 1: Rebuild and Validate the v01d Template

**Files:**
- Modify: `blender-addon/figma_screen_sync/constants.py`
- Modify: `blender-addon/scripts/build_template_library.py`
- Modify: `blender-addon/tests/template_library_validation.py`
- Modify: `blender-addon/tests/blender_integration.py`
- Rebuild: `blender-addon/figma_screen_sync/resources/screen_creator_library.blend`

**Interfaces:**
- Consumes: `ScreenTool_v01d.blend` at the user-provided absolute path.
- Produces: `TEMPLATE_VERSION = "1.1.0"` and a validated embedded library whose `ScreenCreator` interface contains every curated socket identifier.

- [ ] **Step 1: Add failing v01d interface assertions**

Add exact socket assertions to the Blender validation scripts:

```python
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
```

Assert the modifier defaults are width `65.0`, height `65.0`, screen bevel
`7.0`, device thickness `10.0`, thickness scale `1.0`, bevel amount `0.005`,
segments `10`, shape `0.5`, curve vertices `2`, curve disabled, curve object
`None`, and axis `(-1.0, 0.0, 0.0)`.

- [ ] **Step 2: Run validation to prove the old library fails**

Run:

```bash
SCREEN_SYNC_TEMPLATE_LIBRARY="$PWD/blender-addon/figma_screen_sync/resources/screen_creator_library.blend" \
"/Applications/Blender.app/Contents/MacOS/Blender" --factory-startup -b \
  --python-exit-code 1 --python blender-addon/tests/template_library_validation.py
```

Expected: FAIL because the current bundled group lacks the v01d Curve Deform
interface.

- [ ] **Step 3: Update the template contract and version**

In `constants.py`, add stable socket constants and bump the version:

```python
SCREEN_BEVEL_SOCKET_ID = "Socket_4"
DEVICE_THICKNESS_SOCKET_ID = "Socket_5"
BEVEL_AMOUNT_SOCKET_ID = "Socket_6"
BEVEL_SEGMENTS_SOCKET_ID = "Socket_7"
BEVEL_SHAPE_SOCKET_ID = "Socket_8"
THICKNESS_SCALE_SOCKET_ID = "Socket_9"
SCREEN_BEVEL_MATERIAL_SOCKET_ID = "Socket_14"
BODY_MATERIAL_SOCKET_ID = "Socket_15"
BODY_ENABLED_SOCKET_ID = "Socket_17"
SCREEN_BEVEL_ENABLED_SOCKET_ID = "Socket_18"
CURVE_VERTICES_SOCKET_ID = "Socket_19"
CURVE_OBJECT_SOCKET_ID = "Socket_24"
CURVE_ENABLED_SOCKET_ID = "Socket_26"
CURVE_AXIS_SOCKET_ID = "Socket_28"
TEMPLATE_VERSION = "1.1.0"
```

Extend `validate_source_contract()` coverage in the integration harness so every
socket is required with the expected Blender type.

- [ ] **Step 4: Rebuild from the v01d source**

Run:

```bash
SCREEN_SYNC_SOURCE_BLEND="/Volumes/Work/H_H-Design/Google Drive/Design/42dot/Others/ScreenTool/01-workfiles/ScreenTool_v01d.blend" \
SCREEN_SYNC_TEMPLATE_LIBRARY="$PWD/blender-addon/figma_screen_sync/resources/screen_creator_library.blend" \
"/Applications/Blender.app/Contents/MacOS/Blender" --factory-startup -b \
  --python-exit-code 1 --python blender-addon/scripts/build_template_library.py
```

Expected: `SCREEN_SYNC_TEMPLATE_LIBRARY_BUILT` and unchanged source inode and
timestamp.

- [ ] **Step 5: Run template and source-contract checks**

Run the validation command from Step 2 and the relevant contract scenarios in
`blender_integration.py`.

Expected: `SCREEN_SYNC_TEMPLATE_LIBRARY_PASS` and no contract assertion
failures.

- [ ] **Step 6: Commit**

```bash
git add blender-addon/figma_screen_sync/constants.py \
  blender-addon/figma_screen_sync/resources/screen_creator_library.blend \
  blender-addon/scripts/build_template_library.py \
  blender-addon/tests/template_library_validation.py \
  blender-addon/tests/blender_integration.py
git commit -m "feat: bundle ScreenCreator v01d"
```

---

### Task 2: Add a Typed Device Parameter and Creation Service

**Files:**
- Create: `blender-addon/figma_screen_sync/device_parameters.py`
- Modify: `blender-addon/figma_screen_sync/screen_service.py`
- Modify: `blender-addon/tests/blender_integration.py`
- Modify: `blender-addon/tests/test_packaging.py`
- Modify: `blender-addon/package-addon.sh`

**Interfaces:**
- Consumes: socket constants and the validated `SourceContract`.
- Produces:
  - `DeviceParameters` dataclass
  - `read_device_parameters(screen) -> DeviceParameters`
  - `apply_device_parameters(screen, parameters) -> None`
  - `create_device(parameters, source=None, image=None, image_metadata=None) -> bpy.types.Object`
  - `spawn_device(parameters) -> bpy.types.Object`

- [ ] **Step 1: Write failing parameter round-trip tests**

Add Blender integration scenarios that construct:

```python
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
```

Assert `apply_device_parameters()` writes all curated sockets and
`read_device_parameters()` returns the same values. Add failures for nonpositive
width/height, segments below `1`, curve vertices below `2`, and bevel shape
outside `[0.0, 1.0]`.

- [ ] **Step 2: Run the integration script to prove interfaces are missing**

Run:

```bash
SCREEN_SYNC_BLEND_FIXTURE="/Volumes/Work/H_H-Design/Google Drive/Design/42dot/Others/ScreenTool/01-workfiles/ScreenTool_v01d.blend" \
"/Applications/Blender.app/Contents/MacOS/Blender" --factory-startup -b \
  --python-exit-code 1 --python blender-addon/tests/blender_integration.py
```

Expected: FAIL importing `DeviceParameters`.

- [ ] **Step 3: Implement the focused parameter module**

Create:

```python
@dataclass(frozen=True)
class DeviceParameters:
    width_mm: float = 65.0
    height_mm: float = 65.0
    body_enabled: bool = True
    screen_bevel_enabled: bool = True
    screen_bevel_mm: float = 7.0
    device_thickness_mm: float = 10.0
    thickness_scale: float = 1.0
    bevel_amount_mm: float = 0.005
    bevel_segments: int = 10
    bevel_shape: float = 0.5
    curve_vertices: int = 2
    curve_enabled: bool = False
    curve_object: object | None = None
    curve_axis: tuple[float, float, float] = (-1.0, 0.0, 0.0)
```

Keep socket mapping, validation, modifier reads, and modifier writes in this
module. Raise `ScreenSyncError` with the offending friendly field name.

- [ ] **Step 4: Write failing direct-spawn ownership tests**

Assert two no-image spawns:

- have unique object names;
- have different `CID_Screen` material datablocks;
- do not use the canonical `CID_Screen`;
- share canonical `CID_Body` and `CID_ScreenBevel.001`;
- preserve the copied screen material's default image-node state;
- appear in the active scene and not in `Screen Sync Resources`;
- are visible and selected;
- carry generated ownership metadata without requiring generated image metadata.

Inject failures after object, mesh, and material creation and assert no orphan
datablocks remain.

- [ ] **Step 5: Refactor creation into one transactional service**

Change the private creation boundary to accept optional image ownership:

```python
def create_device(
    parameters: DeviceParameters,
    *,
    source: ScreenSource,
    image=None,
    pixel_size: tuple[int, int] | None = None,
    export_scale: float = 1.0,
    lock_physical_size: bool = False,
) -> bpy.types.Object:
    ...


def spawn_device(parameters: DeviceParameters) -> bpy.types.Object:
    return create_device(
        parameters,
        source=ScreenSource(kind="manual", frame_name="Device"),
    )
```

Always copy and own `CID_Screen`. Only assign and own an image when one is
provided. Update ownership validation and metadata so no-image devices are
valid. Adapt Figma and local-image paths to call `create_device()` with their
image and physical dimensions.

- [ ] **Step 6: Run ownership, rollback, Figma, and local-image scenarios**

Run the Blender integration command from Step 2.

Expected: direct spawn and all existing image-based scenarios pass.

- [ ] **Step 7: Package the new module and commit**

Add `device_parameters.py` to `addon_files` and the exact archive allowlist.
Run:

```bash
PYTHONPATH=blender-addon python3 -m unittest \
  blender-addon/tests/test_packaging.py
```

Expected: PASS with the new module present exactly once.

Commit:

```bash
git add blender-addon/figma_screen_sync/device_parameters.py \
  blender-addon/figma_screen_sync/screen_service.py \
  blender-addon/package-addon.sh \
  blender-addon/tests/blender_integration.py \
  blender-addon/tests/test_packaging.py
git commit -m "feat: add shared device creation service"
```

---

### Task 3: Add Scene Defaults and Selected-Device Property Binding

**Files:**
- Create: `blender-addon/figma_screen_sync/device_properties.py`
- Modify: `blender-addon/figma_screen_sync/__init__.py`
- Modify: `blender-addon/tests/blender_integration.py`
- Modify: `blender-addon/tests/test_packaging.py`
- Modify: `blender-addon/package-addon.sh`

**Interfaces:**
- Consumes: `DeviceParameters`, `read_device_parameters()`, and `apply_device_parameters()`.
- Produces:
  - `active_generated_device(context) -> bpy.types.Object | None`
  - `parameters_from_context(context) -> DeviceParameters`
  - `register_device_properties() -> None`
  - `unregister_device_properties() -> None`
  - scene properties prefixed `screen_sync_device_`

- [ ] **Step 1: Write failing next-device property tests**

Register the add-on in a blank file and assert scene defaults exactly match
v01d. Set every property and assert `parameters_from_context()` returns those
scene values when no generated device is selected. Save and reopen, then assert
the values persist.

- [ ] **Step 2: Write failing selected-device binding tests**

Select a generated device and assert getters read the modifier rather than scene
defaults. Assign every property and assert setters update the selected modifier.
Deselect or delete the object and assert reads safely return to the stored scene
defaults.

- [ ] **Step 3: Implement the property bridge**

Define Blender properties with explicit names and descriptions:

```python
screen_sync_device_width_mm = FloatProperty(
    name="Width (mm)",
    description="Physical device width in millimeters",
    default=65.0,
    min=0.001,
    get=...,
    set=...,
)
```

Use corresponding `FloatProperty`, `IntProperty`, `BoolProperty`,
`PointerProperty(type=bpy.types.Object)`, and `FloatVectorProperty(size=3)`.
Each getter chooses the selected generated device when available; each setter
updates that device or stores a private scene default. Guard recursive updates
and invalid/deleted object references.

- [ ] **Step 4: Integrate transactional registration**

Call `register_device_properties()` from `_register_scene_properties()` and
`unregister_device_properties()` from `_unregister_scene_properties()`. Include
every new property in partial-registration rollback and repeated reload tests.

- [ ] **Step 5: Run registration, persistence, and binding checks**

Run the Blender integration command.

Expected: property defaults, selected-object writes, deselection fallback,
save/reopen, repeated register/unregister, and partial failure rollback pass.

- [ ] **Step 6: Package and commit**

Add `device_properties.py` to packaging and exact archive tests, run packaging
tests, then:

```bash
git add blender-addon/figma_screen_sync/device_properties.py \
  blender-addon/figma_screen_sync/__init__.py \
  blender-addon/package-addon.sh \
  blender-addon/tests/blender_integration.py \
  blender-addon/tests/test_packaging.py
git commit -m "feat: bind device parameters to Blender UI state"
```

---

### Task 4: Add Spawn Operator and Curated Panel

**Files:**
- Modify: `blender-addon/figma_screen_sync/operators.py`
- Modify: `blender-addon/figma_screen_sync/panel.py`
- Modify: `blender-addon/figma_screen_sync/__init__.py`
- Modify: `blender-addon/tests/blender_integration.py`

**Interfaces:**
- Consumes: `parameters_from_context()`, `active_generated_device()`, `spawn_device()`, and `place_generated_screen_in_active_scene()`.
- Produces: `SCREEN_SYNC_OT_spawn_device` with `bl_idname = "screen_sync.spawn_device"` and the approved panel layout.

- [ ] **Step 1: Write failing spawn-operator tests**

In blank Blender:

1. register the add-on;
2. set width `120.0` and height `80.0`;
3. invoke `bpy.ops.screen_sync.spawn_device()`;
4. assert `FINISHED`;
5. assert the message includes `120 x 80 mm`;
6. assert the generated device uses every scene parameter;
7. assert the new device is active and switches the panel into selected-device
   mode.

Add failure tests for invalid parameters and failed template initialization,
asserting `CANCELLED`, actionable sanitized messages, and no partial datablocks.

- [ ] **Step 2: Implement and register the spawn operator**

Add:

```python
class SCREEN_SYNC_OT_spawn_device(bpy.types.Operator):
    bl_idname = "screen_sync.spawn_device"
    bl_label = "Spawn Device"

    def execute(self, context):
        try:
            ensure_template_resources()
            parameters = parameters_from_context(context)
            screen = spawn_device(parameters)
            place_generated_screen_in_active_scene(screen, context.scene)
        except Exception as error:
            ...
        message = (
            f"Spawned {screen.name} "
            f"({_millimeters(parameters.width_mm)} x "
            f"{_millimeters(parameters.height_mm)} mm)"
        )
        ...
```

Register it with the existing operators and preserve reload/unregister behavior.

- [ ] **Step 3: Write failing panel-layout assertions**

Extend `_PanelLayout` to capture boxes, rows, labels, properties, and operators.
Assert this order:

1. connection controls;
2. Import PNG/JPG;
3. Device;
4. Device Dimensions (mm);
5. Edge Bevel;
6. Curve Deform;
7. Spawn Device when no generated device is active, otherwise selected-device
   status.

Assert labels include `Width (mm)`, `Height (mm)`, `Screen Bevel (mm)`,
`Device Thickness (mm)`, and `Bevel Amount (mm)`. Assert material sockets are
absent. Assert Curve Object uses an object picker and guidance appears when the
curve toggle is enabled without a curve.

- [ ] **Step 4: Implement the thin curated panel**

Render properties in approved sections using only scene properties:

```python
box = layout.box()
box.label(text="Device Dimensions (mm)")
box.prop(scene, "screen_sync_device_width_mm", text="Width (mm)")
box.prop(scene, "screen_sync_device_height_mm", text="Height (mm)")
```

When `active_generated_device(context)` is `None`, render
`screen_sync.spawn_device`. Otherwise render the selected device name and source
summary. Preserve Figma physical-size lock for Figma-generated devices.

- [ ] **Step 5: Run operator, panel, and lifecycle integration checks**

Run the Blender integration command.

Expected: the spawn operator, every panel field, mode switching, registration,
load handler, exit handler, and bridge lifecycle scenarios pass.

- [ ] **Step 6: Commit**

```bash
git add blender-addon/figma_screen_sync/operators.py \
  blender-addon/figma_screen_sync/panel.py \
  blender-addon/figma_screen_sync/__init__.py \
  blender-addon/tests/blender_integration.py
git commit -m "feat: expose device controls and direct spawn"
```

---

### Task 5: Document, Package, Verify, and Publish

**Files:**
- Modify: `README.md`
- Modify: `blender-addon/tests/test_packaging.py`
- Rebuild: `dist/figma-screen-sync-blender-0.1.0.zip`
- Rebuild: `dist/figma-screen-sync-figma-development-source-0.1.0.zip`

**Interfaces:**
- Consumes: completed add-on, embedded v01d library, package allowlists.
- Produces: deterministic install archives and a new public GitHub release.

- [ ] **Step 1: Write failing documentation assertions**

Require README text covering:

- direct **Spawn Device** without an image;
- next-device and selected-device modes;
- `Device Dimensions (mm)` and explicit millimeter labels;
- independent `CID_Screen` per generated device;
- shared body and screen-bevel materials;
- Curve Deform object selection;
- bundled template version `1.1.0`;
- `ScreenTool_v01d.blend` as maintainer source, not an end-user requirement;
- explicit Restore Bundled Template adoption for existing files.

- [ ] **Step 2: Update README and add maintainer rebuild instructions**

Document the exact v01d rebuild command, validation command, package command,
and user workflow. Do not claim live Figma desktop acceptance unless performed.

- [ ] **Step 3: Run the complete test matrix**

Run:

```bash
PYTHONPATH=blender-addon python3 -m unittest discover \
  -s blender-addon/tests -p 'test_*.py'

/Users/hht/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node \
  --test figma-plugin/tests/*.test.js

SCREEN_SYNC_BLEND_FIXTURE="/Volumes/Work/H_H-Design/Google Drive/Design/42dot/Others/ScreenTool/01-workfiles/ScreenTool_v01d.blend" \
"/Applications/Blender.app/Contents/MacOS/Blender" --factory-startup -b \
  --python-exit-code 1 --python blender-addon/tests/blender_integration.py

SCREEN_SYNC_TEMPLATE_LIBRARY="$PWD/blender-addon/figma_screen_sync/resources/screen_creator_library.blend" \
"/Applications/Blender.app/Contents/MacOS/Blender" --factory-startup -b \
  --python-exit-code 1 --python blender-addon/tests/template_library_validation.py
```

Expected: all Python and Node tests pass, followed by
`SCREEN_SYNC_BLENDER_INTEGRATION_PASS` and
`SCREEN_SYNC_TEMPLATE_LIBRARY_PASS`.

- [ ] **Step 4: Verify deterministic release archives**

Build under `umask 022` and `077`, compare SHA-256 values, run `unzip -t`, and
assert exact safe archive paths. Confirm the Figma source archive is byte-stable
when its inputs are unchanged.

- [ ] **Step 5: Perform Blender manual acceptance**

In Blender 5.2:

1. install the rebuilt add-on in a blank General file;
2. set `120 mm × 80 mm`;
3. enable Curve Deform and choose a curve;
4. click **Spawn Device**;
5. confirm the object appears and the panel edits it live;
6. spawn a second device and confirm only `CID_Screen` is independent;
7. save and reopen, then confirm objects and scene defaults persist;
8. import a local image and confirm its dimensions remain 160 DPI-derived.

Record this gate as performed only if each observation is made.

- [ ] **Step 6: Commit the release changes**

```bash
git add README.md blender-addon/tests/test_packaging.py \
  blender-addon/figma_screen_sync/resources/screen_creator_library.blend
git commit -m "docs: document direct device workflow"
```

- [ ] **Step 7: Push and publish**

Push `main`, create the next semantic release tag after confirming the desired
version, and attach both deterministic ZIP archives. Verify the public release
assets and repository status through GitHub CLI.
