# Persistent Textures and Object Visibility Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist every Figma-delivered PNG in a project-local `ScreenSync` folder, pack it into the `.blend`, and make every generated or updated screen visible.

**Architecture:** Add a small Blender-independent texture-storage module for safe identity-based paths and atomic PNG writes. Keep the authenticated Figma bridge unchanged; the Blender main-thread screen service will persist received bytes, load the final path, pack the image, and normalize copied-object visibility.

**Tech Stack:** Python 3, Blender 5.2 `bpy`, `pathlib`, `hashlib`, `tempfile`, `os.replace`, `unittest`, existing Blender integration harness.

## Global Constraints

- The texture directory is `<saved .blend directory>/ScreenSync/`.
- Figma continues to send PNG bytes through `POST /v1/screens`; Figma never receives or discovers the Blender project path.
- The manual **Import PNG/JPG** workflow remains separate.
- An unsaved `.blend` rejects a Figma payload with a clear save-first error.
- Persisted filenames are safe, bounded, stable for one Figma identity, and unique across different file-key/node-ID pairs.
- Persisted images retain their external filepath and are also packed into the `.blend`.
- The hidden bundled template remains hidden; generated and updated screens are visible in viewport and render.
- Existing ownership validation, bridge authentication, physical-size locking, template restoration, and local image import behavior must remain intact.
- No new third-party dependency is introduced.

---

## File Map

- Create `blender-addon/figma_screen_sync/texture_storage.py`: resolve saved-project paths, create stable filenames, and atomically persist PNG bytes.
- Create `blender-addon/tests/test_texture_storage.py`: Blender-independent unit coverage for path resolution, naming, replacement, and cleanup.
- Modify `blender-addon/figma_screen_sync/screen_service.py`: use persisted Figma images and normalize generated-object visibility.
- Modify `blender-addon/tests/blender_integration.py`: saved/unsaved Figma workflow, packed filepath, resend, visibility, and rollback coverage.
- Modify `blender-addon/package-addon.sh`: include the new runtime module.
- Modify `blender-addon/tests/test_packaging.py`: enforce the release allowlist and user-facing documentation.
- Modify `README.md`: describe automatic `ScreenSync` persistence and visible-object behavior.

### Task 1: Project-Local Texture Storage

**Files:**
- Create: `blender-addon/figma_screen_sync/texture_storage.py`
- Create: `blender-addon/tests/test_texture_storage.py`

**Interfaces:**
- Consumes: `ScreenSource(kind: str, frame_name: str, file_key: str | None, node_id: str | None)`.
- Produces: `texture_path(blend_filepath: str, source: ScreenSource) -> Path`.
- Produces: `persist_png(blend_filepath: str, source: ScreenSource, image_bytes: bytes) -> Path`.
- Raises: `TextureStorageError` with `"Save the Blender file before sending from Figma"` when `blend_filepath` is empty.

- [ ] **Step 1: Write failing path and filename tests**

```python
class TextureStorageTests(unittest.TestCase):
    def test_unsaved_blend_is_rejected(self):
        with self.assertRaisesRegex(
            TextureStorageError,
            "Save the Blender file before sending from Figma",
        ):
            texture_path("", _source("file-a", "1:2", "Hero / Screen"))

    def test_path_is_safe_stable_and_identity_unique(self):
        blend = str(self.root / "Product.blend")
        first = texture_path(blend, _source("file-a", "1:2", "Hero / Screen"))
        repeat = texture_path(blend, _source("file-a", "1:2", "Renamed Hero"))
        other = texture_path(blend, _source("file-a", "1:3", "Hero / Screen"))

        self.assertEqual(first.parent, self.root / "ScreenSync")
        self.assertEqual(first, repeat)
        self.assertNotEqual(first, other)
        self.assertRegex(first.name, r"^Hero_Screen_[0-9a-f]{16}\.png$")
        self.assertLessEqual(len(first.name), 120)
```

- [ ] **Step 2: Run tests and verify the missing module failure**

Run: `python3 -m unittest blender-addon/tests/test_texture_storage.py -v`

Expected: `ERROR` with `ModuleNotFoundError: No module named 'figma_screen_sync.texture_storage'`.

- [ ] **Step 3: Implement stable path resolution**

```python
class TextureStorageError(RuntimeError):
    pass


def texture_path(blend_filepath: str, source: ScreenSource) -> Path:
    if not blend_filepath:
        raise TextureStorageError(
            "Save the Blender file before sending from Figma"
        )
    if not source.file_key or not source.node_id:
        raise TextureStorageError("Figma texture identity is incomplete")
    identity = f"{source.file_key}\0{source.node_id}".encode("utf-8")
    suffix = hashlib.sha256(identity).hexdigest()[:16]
    readable = sanitize_name(source.frame_name)[:90]
    return Path(blend_filepath).resolve().parent / "ScreenSync" / (
        f"{readable}_{suffix}.png"
    )
```

- [ ] **Step 4: Run path tests and verify they pass**

Run: `python3 -m unittest blender-addon/tests/test_texture_storage.py -v`

Expected: path tests `OK`; persistence tests do not exist yet.

- [ ] **Step 5: Add failing atomic persistence tests**

```python
def test_persist_png_creates_folder_and_replaces_same_identity(self):
    blend = str(self.root / "Product.blend")
    source = _source("file-a", "1:2", "Hero")
    path = persist_png(blend, source, b"first")
    self.assertEqual(path.read_bytes(), b"first")
    self.assertEqual(persist_png(blend, source, b"second"), path)
    self.assertEqual(path.read_bytes(), b"second")
    self.assertEqual(list(path.parent.glob(".*.tmp")), [])

def test_failed_replace_removes_temporary_file(self):
    with mock.patch(
        "figma_screen_sync.texture_storage.os.replace",
        side_effect=OSError("controlled replace failure"),
    ):
        with self.assertRaisesRegex(TextureStorageError, "controlled replace failure"):
            persist_png(
                str(self.root / "Product.blend"),
                _source("file-a", "1:2", "Hero"),
                b"png",
            )
    self.assertEqual(list((self.root / "ScreenSync").glob(".*.tmp")), [])
```

- [ ] **Step 6: Implement atomic persistence**

```python
def persist_png(
    blend_filepath: str,
    source: ScreenSource,
    image_bytes: bytes,
) -> Path:
    destination = texture_path(blend_filepath, source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.stem}-",
        suffix=".tmp",
        dir=destination.parent,
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(image_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, destination)
        return destination
    except Exception as error:
        temporary_path.unlink(missing_ok=True)
        raise TextureStorageError(str(error)) from error
```

- [ ] **Step 7: Run storage tests**

Run: `python3 -m unittest blender-addon/tests/test_texture_storage.py -v`

Expected: all texture-storage tests pass.

- [ ] **Step 8: Commit the storage unit**

```bash
git add blender-addon/figma_screen_sync/texture_storage.py blender-addon/tests/test_texture_storage.py
git commit -m "feat: persist Figma textures beside blend files"
```

### Task 2: Load Persisted Images and Preserve Packed Copies

**Files:**
- Modify: `blender-addon/figma_screen_sync/screen_service.py:123-180,329-350`
- Modify: `blender-addon/tests/blender_integration.py`

**Interfaces:**
- Consumes: `persist_png(bpy.data.filepath, payload.source, payload.image_bytes) -> Path`.
- Produces: `_load_persisted_png(filepath: Path, image_name: str) -> bpy.types.Image`.
- Preserves: `create_or_update_screen(payload, lock_physical_size=False) -> bpy.types.Object`.

- [ ] **Step 1: Add failing saved/unsaved integration assertions**

```python
bpy.ops.wm.read_factory_settings(use_empty=True)
ensure_template_resources()
_assert_raises(
    lambda: create_or_update_screen(_payload("persist-unsaved", "Unsaved")),
    ScreenSyncError,
    "Save the Blender file before sending from Figma",
)
if _screen_for_node("persist-unsaved") is not None:
    raise AssertionError("Unsaved Figma send created a screen")

project_path = test_directory / "Project.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(project_path), check_existing=False)
screen = create_or_update_screen(_payload("persist-1", "Hero / Screen"))
image = _image(screen)
texture_path = Path(bpy.path.abspath(image.filepath))
if texture_path.parent != test_directory / "ScreenSync":
    raise AssertionError("Figma texture was not stored beside the blend file")
if not texture_path.is_file() or texture_path.read_bytes() != IMAGE_FIXTURE.read_bytes():
    raise AssertionError("Persisted Figma texture bytes are incorrect")
if image.packed_file is None:
    raise AssertionError("Persisted Figma image is not packed")
```

- [ ] **Step 2: Run Blender integration and verify failure**

Run: `blender --background --factory-startup --python blender-addon/tests/blender_integration.py --python-exit-code 1`

Expected: failure because unsaved payloads still use a temporary file and saved payload images do not point into `ScreenSync`.

- [ ] **Step 3: Replace temporary Figma loading with persisted loading**

```python
from .texture_storage import TextureStorageError, persist_png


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
```

Change `create_or_update_screen` to call `_persist_payload_image(payload, names.image_name)`. Delete `_load_png_bytes` and its `tempfile`/temporary-unlink imports. Do not change `_load_local_image`.

- [ ] **Step 4: Add resend filepath and packed-reopen assertions**

```python
first_path = Path(bpy.path.abspath(_image(screen).filepath))
updated = create_or_update_screen(_payload("persist-1", "Renamed Hero", 640, 360))
if updated is not screen:
    raise AssertionError("Resend did not update the existing screen")
if Path(bpy.path.abspath(_image(updated).filepath)) != first_path:
    raise AssertionError("Resend changed the identity-stable texture path")
if first_path.read_bytes() != IMAGE_FIXTURE.read_bytes():
    raise AssertionError("Resend did not replace the persisted PNG")

bpy.ops.wm.save_as_mainfile(filepath=str(project_path), check_existing=False)
bpy.ops.wm.open_mainfile(filepath=str(project_path))
if _image(_screen_for_node("persist-1")).packed_file is None:
    raise AssertionError("Reopened Figma texture is not packed")
```

- [ ] **Step 5: Run unit and Blender integration tests**

Run: `python3 -m unittest discover -s blender-addon/tests -p 'test_*.py' -v`

Expected: all Python tests pass.

Run: `blender --background --factory-startup --python blender-addon/tests/blender_integration.py --python-exit-code 1`

Expected: output contains `SCREEN_SYNC_BLENDER_INTEGRATION_PASS`.

- [ ] **Step 6: Commit persisted Blender loading**

```bash
git add blender-addon/figma_screen_sync/screen_service.py blender-addon/tests/blender_integration.py
git commit -m "feat: load and pack persisted Figma textures"
```

### Task 3: Normalize Generated Screen Visibility

**Files:**
- Modify: `blender-addon/figma_screen_sync/screen_service.py:366-498,591-595`
- Modify: `blender-addon/figma_screen_sync/operators.py:31-40`
- Modify: `blender-addon/tests/blender_integration.py`

**Interfaces:**
- Produces: `make_generated_screen_visible(screen, scene) -> None`.
- Consumes: the generated object after `place_generated_screen_in_active_scene(screen, scene)`.

- [ ] **Step 1: Add failing visibility assertions for creation and update**

```python
def _assert_generated_screen_visible(screen):
    if screen.hide_viewport or screen.hide_render:
        raise AssertionError("Generated screen inherited template hide flags")
    for view_layer in bpy.context.scene.view_layers:
        if screen.name in view_layer.objects and not screen.visible_get(view_layer=view_layer):
            raise AssertionError(f"Generated screen is hidden in {view_layer.name}")

screen = create_or_update_screen(_payload("visible-1", "Visible Screen"))
place_generated_screen_in_active_scene(screen, bpy.context.scene)
_assert_generated_screen_visible(screen)

screen.hide_viewport = True
screen.hide_render = True
screen.hide_set(True, view_layer=bpy.context.view_layer)
updated = create_or_update_screen(_payload("visible-1", "Visible Screen Updated"))
place_generated_screen_in_active_scene(updated, bpy.context.scene)
_assert_generated_screen_visible(updated)
```

- [ ] **Step 2: Run Blender integration and verify inherited-hidden failure**

Run: `blender --background --factory-startup --python blender-addon/tests/blender_integration.py --python-exit-code 1`

Expected: failure containing `Generated screen inherited template hide flags`.

- [ ] **Step 3: Implement visibility normalization**

```python
def make_generated_screen_visible(screen, scene) -> None:
    screen.hide_viewport = False
    screen.hide_render = False
    for view_layer in scene.view_layers:
        if screen.name in view_layer.objects:
            screen.hide_set(False, view_layer=view_layer)
    _activate(screen)
```

Call this helper at the end of `place_generated_screen_in_active_scene`. Keep the
screen-service `_activate` calls for transactional failure behavior, but ensure
`_create_screen` and `_update_screen` also clear `hide_viewport` and
`hide_render` before activation so direct service callers receive a visible
object.

- [ ] **Step 4: Verify template isolation and active selection**

```python
source = bpy.data.objects[SOURCE_OBJECT_NAME]
if not source.hide_viewport or not source.hide_render:
    raise AssertionError("Visibility normalization exposed the template source")
if bpy.context.view_layer.objects.active is not updated or not updated.select_get():
    raise AssertionError("Updated generated screen is not active and selected")
resource_collection = bpy.data.collections[RESOURCE_COLLECTION_NAME]
if resource_collection.objects.get(updated.name) is updated:
    raise AssertionError("Generated screen remains in template resources")
```

- [ ] **Step 5: Run Blender integration and all Python tests**

Run: `blender --background --factory-startup --python blender-addon/tests/blender_integration.py --python-exit-code 1`

Expected: output contains `SCREEN_SYNC_BLENDER_INTEGRATION_PASS`.

Run: `python3 -m unittest discover -s blender-addon/tests -p 'test_*.py' -v`

Expected: all tests pass.

- [ ] **Step 6: Commit visibility normalization**

```bash
git add blender-addon/figma_screen_sync/screen_service.py blender-addon/figma_screen_sync/operators.py blender-addon/tests/blender_integration.py
git commit -m "fix: show generated Screen Sync objects"
```

### Task 4: Package, Document, and Verify the Release

**Files:**
- Modify: `blender-addon/package-addon.sh:10-22`
- Modify: `blender-addon/tests/test_packaging.py:14-31`
- Modify: `README.md:39-84,124-139`

**Interfaces:**
- Consumes: `texture_storage.py` as a required runtime module.
- Produces: Blender-ready `dist/figma-screen-sync-blender-0.1.0.zip`.

- [ ] **Step 1: Add failing packaging and README expectations**

```python
EXPECTED_BLENDER_ADDON_ARCHIVE = [
    "figma_screen_sync/__init__.py",
    "figma_screen_sync/bridge.py",
    "figma_screen_sync/constants.py",
    "figma_screen_sync/conversion.py",
    "figma_screen_sync/models.py",
    "figma_screen_sync/naming.py",
    "figma_screen_sync/operators.py",
    "figma_screen_sync/panel.py",
    "figma_screen_sync/protocol.py",
    "figma_screen_sync/resources/screen_creator_library.blend",
    "figma_screen_sync/screen_service.py",
    "figma_screen_sync/template_resources.py",
    "figma_screen_sync/texture_storage.py",
]

def test_readme_documents_automatic_project_texture_storage(self):
    readme = README.read_text(encoding="utf-8")
    self.assertIn("`ScreenSync` folder beside the saved `.blend` file", readme)
    self.assertIn("also packed into the `.blend` file", readme)
    self.assertIn("Save the Blender file before sending from Figma", readme)
    self.assertIn("generated screen is visible", readme)
```

- [ ] **Step 2: Run packaging tests and verify failure**

Run: `python3 -m unittest blender-addon/tests/test_packaging.py -v`

Expected: failure because `texture_storage.py` is absent from the archive allowlist and the README lacks the new workflow.

- [ ] **Step 3: Update the package allowlist**

Add `texture_storage.py` to `addon_files` in
`blender-addon/package-addon.sh`, preserving the explicit allowlist and sorted
ZIP entry generation.

- [ ] **Step 4: Update README workflow and troubleshooting**

Document that **Send to Blender** automatically writes the received PNG into
`ScreenSync` beside the saved `.blend`, loads it without a picker, packs it,
and shows the generated object. Add the exact unsaved-file recovery instruction:
`Save the Blender file before sending from Figma`.

- [ ] **Step 5: Run the complete verification suite**

Run: `python3 -m unittest discover -s blender-addon/tests -p 'test_*.py' -v`

Expected: all Python add-on tests pass.

Run: `node --test figma-plugin/tests/*.test.js`

Expected: all Figma plugin tests pass.

Run: `blender --background --factory-startup --python blender-addon/tests/template_library_validation.py --python-exit-code 1`

Expected: output contains `SCREEN_SYNC_TEMPLATE_LIBRARY_PASS`.

Run: `blender --background --factory-startup --python blender-addon/tests/blender_integration.py --python-exit-code 1`

Expected: output contains `SCREEN_SYNC_BLENDER_INTEGRATION_PASS`.

Run: `./blender-addon/package-addon.sh`

Expected: both release archives are created.

Run: `unzip -t dist/figma-screen-sync-blender-0.1.0.zip`

Expected: `No errors detected in compressed data`.

- [ ] **Step 6: Confirm only intentional changes remain**

Run: `git status --short`

Expected: only the README, package allowlist, packaging test, and generated
ignored `dist` artifacts are uncommitted for this task; no temporary texture or
`.blend` fixture remains.

- [ ] **Step 7: Commit packaging and documentation**

```bash
git add README.md blender-addon/package-addon.sh blender-addon/tests/test_packaging.py
git commit -m "docs: explain automatic Screen Sync textures"
```

- [ ] **Step 8: Final history and worktree check**

Run: `git log --oneline -5 && git status --short --branch`

Expected: the design, storage, Blender loading, visibility, and documentation
commits are present; the tracked worktree is clean.
