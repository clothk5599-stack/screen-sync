# Safe Blender Bridge Shutdown Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop and join the Screen Sync bridge before Blender tears down its Python runtime so Blender can quit safely without a manual disconnect.

**Architecture:** Register one persistent `bpy.app.handlers.exit_pre` callback beside the existing `load_pre` callback, and route both through the idempotent `stop_bridge()` entry point. Extend lifecycle integration coverage and add a dedicated Blender subprocess reproduction that starts the bridge and exits normally without calling Disconnect.

**Tech Stack:** Python 3.13, Blender 5.2 `bpy.app.handlers`, existing `BridgeController`, `unittest`, Blender background integration tests, Node.js Figma tests.

## Global Constraints

- Blender 5.2 uses `bpy.app.handlers.exit_pre`; `quit_pre` is not available.
- Figma must not gain recurring health polling, retry loops, background reconnect, or automatic Blender launch.
- Shutdown must be safe when waiting, connected, handling an incomplete request, already stopped, or invoked repeatedly.
- Add-on reload and unregister must remove both Screen Sync lifecycle callbacks.
- Exit cleanup must not raise into Blender's application-quit sequence.
- Shutdown must not modify generated screens, persisted textures, bridge authentication, port `38461`, or the 30-minute inactivity timeout.
- All waits and joins in tests must be bounded.
- No new third-party dependency is introduced.

---

## File Map

- Modify `blender-addon/figma_screen_sync/__init__.py`: add, register, remove, and reload-clean the `exit_pre` lifecycle callback.
- Modify `blender-addon/tests/blender_integration.py`: assert exact handler registration, idempotent exit cleanup, reload cleanup, and ordering.
- Create `blender-addon/tests/blender_exit_shutdown.py`: reproduce natural Blender exit with an active bridge.
- Modify `blender-addon/tests/test_packaging.py`: require README shutdown documentation.
- Modify `README.md`: document automatic bridge shutdown and remove manual-disconnect ambiguity.

### Task 1: Register Safe Application-Exit Cleanup

**Files:**
- Modify: `blender-addon/figma_screen_sync/__init__.py:30-55,83-90,201-251`
- Modify: `blender-addon/tests/blender_integration.py:2548-3055`

**Interfaces:**
- Produces: `_exit_pre_handler(_unused) -> None`.
- Produces: `_register_exit_handler() -> None`.
- Produces: `_unregister_exit_handler() -> None`.
- Consumes: existing `stop_bridge() -> None`.

- [ ] **Step 1: Extend the unregistered-state assertion**

```python
def _assert_unregistered_addon_state(
    addon,
    timer,
    load_handler=None,
    exit_handler=None,
):
    if bpy.app.timers.is_registered(timer):
        raise AssertionError("Add-on cleanup left a persistent timer registered")
    load_handler = load_handler or getattr(addon, "_load_pre_handler", None)
    if load_handler is not None and load_handler in bpy.app.handlers.load_pre:
        raise AssertionError("Add-on cleanup left a load_pre handler registered")
    exit_handler = exit_handler or getattr(addon, "_exit_pre_handler", None)
    if exit_handler is not None and exit_handler in bpy.app.handlers.exit_pre:
        raise AssertionError("Add-on cleanup left an exit_pre handler registered")
```

- [ ] **Step 2: Add a failing exact-registration helper**

```python
def _require_registered_exit_handler(addon):
    handler = getattr(addon, "_exit_pre_handler", None)
    if not callable(handler):
        raise AssertionError("Add-on is missing its persistent exit_pre handler")
    registrations = sum(
        registered_handler is handler
        for registered_handler in bpy.app.handlers.exit_pre
    )
    if registrations != 1:
        raise AssertionError(
            f"Expected one Screen Sync exit_pre handler, received {registrations}"
        )
    if not hasattr(handler, "_bpy_persistent"):
        raise AssertionError("Screen Sync exit_pre handler is not persistent")
    return handler
```

Call this helper beside `_require_registered_load_handler(addon)` after initial
registration and repeated registration. Save the returned callback for reload
and unregister assertions.

- [ ] **Step 3: Run Blender integration and verify failure**

Run:

```bash
env SCREEN_SYNC_BLEND_FIXTURE="$PWD/blender-addon/figma_screen_sync/resources/screen_creator_library.blend" \
  /Applications/Blender.app/Contents/MacOS/Blender \
  --background --factory-startup \
  --python blender-addon/tests/blender_integration.py \
  --python-exit-code 1
```

Expected: failure containing `Add-on is missing its persistent exit_pre handler`.

- [ ] **Step 4: Implement the exit callback**

```python
@persistent
def _exit_pre_handler(_unused) -> None:
    try:
        stop_bridge()
    except Exception:
        pass
```

The callback catches exceptions because Blender is already quitting. Keep
interactive `stop_bridge()` behavior unchanged.

- [ ] **Step 5: Register and unregister the callback**

```python
def _register_exit_handler() -> None:
    if _exit_pre_handler not in bpy.app.handlers.exit_pre:
        bpy.app.handlers.exit_pre.append(_exit_pre_handler)


def _unregister_exit_handler() -> None:
    if bpy is not None and _exit_pre_handler in bpy.app.handlers.exit_pre:
        bpy.app.handlers.exit_pre.remove(_exit_pre_handler)
```

Call `_register_exit_handler()` after `_register_load_handler()` in `register()`.
Call `_unregister_exit_handler()` in registration rollback and in
`unregister()` before removing scene properties and classes.

- [ ] **Step 6: Clean a previous module instance's exit handler**

```python
previous_exit_handler = globals().get("_exit_pre_handler")
if (
    callable(previous_exit_handler)
    and previous_exit_handler in bpy.app.handlers.exit_pre
):
    bpy.app.handlers.exit_pre.remove(previous_exit_handler)
```

Place this in `_teardown_previous_module_instance()` beside previous timer and
`load_pre` cleanup.

- [ ] **Step 7: Add failing lifecycle shutdown assertions**

```python
exit_handler = _require_registered_exit_handler(addon)

start_result = bpy.ops.screen_sync.start_bridge()
if "FINISHED" not in start_result:
    raise AssertionError("Bridge did not start before simulated application exit")
controller = addon.get_bridge_controller()
server_thread = controller._thread
exit_handler(None)
if addon.is_bridge_running() or controller._server is not None:
    raise AssertionError("exit_pre left the bridge running")
if server_thread is not None and server_thread.is_alive():
    raise AssertionError("exit_pre left the server thread alive")
if controller._session_token is not None or controller.pop_payload() is not None:
    raise AssertionError("exit_pre retained session or queued work")

exit_handler(None)
if addon.is_bridge_running():
    raise AssertionError("Repeated exit_pre changed stopped state")
```

- [ ] **Step 8: Add failure-containment assertion**

```python
original_stop_bridge = addon.stop_bridge
addon.stop_bridge = lambda: (_ for _ in ()).throw(
    RuntimeError("controlled exit cleanup failure")
)
try:
    exit_handler(None)
finally:
    addon.stop_bridge = original_stop_bridge
```

The test passes only if `_exit_pre_handler` swallows the controlled exception.

- [ ] **Step 9: Extend reload and partial-registration rollback assertions**

Capture `old_exit_handler` beside `old_load_handler`, then assert:

```python
if old_exit_handler in bpy.app.handlers.exit_pre:
    raise AssertionError("Reload left a duplicate prior exit_pre handler")
_require_registered_exit_handler(addon)
```

Make `_assert_partial_register_rolls_back` verify that neither lifecycle handler
remains after the controlled registration failure.

- [ ] **Step 10: Run Blender integration**

Run the Step 3 command.

Expected: output contains `SCREEN_SYNC_BLENDER_INTEGRATION_PASS`.

- [ ] **Step 11: Commit lifecycle cleanup**

```bash
git add blender-addon/figma_screen_sync/__init__.py blender-addon/tests/blender_integration.py
git commit -m "fix: stop Screen Sync bridge before Blender exits"
```

### Task 2: Reproduce Natural Blender Exit with an Active Bridge

**Files:**
- Create: `blender-addon/tests/blender_exit_shutdown.py`
- Modify: `blender-addon/tests/blender_integration.py`

**Interfaces:**
- Consumes: registered `_exit_pre_handler`.
- Produces: subprocess marker `SCREEN_SYNC_EXIT_BRIDGE_READY`.
- Success criterion: Blender exits with status `0` without an explicit
  `stop_bridge()`, `unregister()`, or **Disconnect** operation in the script.

- [ ] **Step 1: Create the natural-exit reproduction script**

```python
from pathlib import Path
import sys

import bpy


ADDON_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ADDON_ROOT))

import figma_screen_sync as addon


addon.register()
controller = addon.get_bridge_controller()
controller._port = 0
controller.start()
addon.mark_bridge_started()

if controller._thread is None or not controller._thread.is_alive():
    raise AssertionError("Exit reproduction did not start the bridge thread")
if addon._exit_pre_handler not in bpy.app.handlers.exit_pre:
    raise AssertionError("Exit reproduction is missing exit_pre cleanup")

print("SCREEN_SYNC_EXIT_BRIDGE_READY")
```

Do not add cleanup in this script. Returning from the script must allow
Blender's real `exit_pre` lifecycle to stop the active bridge.

- [ ] **Step 2: Run the reproduction before relying on it**

Run:

```bash
/Applications/Blender.app/Contents/MacOS/Blender \
  --background --factory-startup \
  --python blender-addon/tests/blender_exit_shutdown.py \
  --python-exit-code 1
```

Expected: exit status `0`, output contains `SCREEN_SYNC_EXIT_BRIDGE_READY`, and
the process prints `Blender quit` without a crash report.

- [ ] **Step 3: Add bounded incomplete-request coverage to integration**

```python
client = socket.create_connection(("127.0.0.1", controller.port), timeout=1)
try:
    client.sendall(
        b"POST /v1/screens HTTP/1.1\r\n"
        b"Host: 127.0.0.1\r\n"
        b"Content-Type: application/json\r\n"
        b"Content-Length: 1000\r\n"
        b"\r\n"
        b"{"
    )
    deadline = time.monotonic() + 1
    while not controller._active_connections and time.monotonic() < deadline:
        time.sleep(0.01)
    if not controller._active_connections:
        raise AssertionError("Incomplete request was not registered")
    exit_handler(None)
    if controller._active_connections:
        raise AssertionError("exit_pre retained an incomplete request")
finally:
    client.close()
```

- [ ] **Step 4: Run focused bridge and Blender lifecycle tests**

Run:

```bash
/Applications/Blender.app/Contents/MacOS/Blender \
  --background --factory-startup \
  --python-expr "import sys,unittest; sys.path.insert(0, 'blender-addon'); suite=unittest.defaultTestLoader.loadTestsFromName('tests.test_protocol.BridgeControllerTests'); result=unittest.TextTestRunner(verbosity=2).run(suite); raise SystemExit(0 if result.wasSuccessful() else 1)"
```

Expected: all `BridgeControllerTests` pass.

Run the natural-exit command from Step 2.

Expected: exit status `0`.

Run the Task 1 Step 3 integration command.

Expected: output contains `SCREEN_SYNC_BLENDER_INTEGRATION_PASS`.

- [ ] **Step 5: Commit the exit reproduction**

```bash
git add blender-addon/tests/blender_exit_shutdown.py blender-addon/tests/blender_integration.py
git commit -m "test: cover Blender exit with active bridge"
```

### Task 3: Document, Package, and Verify the Shutdown Fix

**Files:**
- Modify: `README.md:110-150,180-205`
- Modify: `blender-addon/tests/test_packaging.py:82-95`

**Interfaces:**
- Produces: updated Blender archive
  `dist/figma-screen-sync-blender-0.1.0.zip`.
- Preserves: exact runtime-module packaging allowlist; no Figma source changes.

- [ ] **Step 1: Add failing README assertions**

```python
def test_readme_documents_automatic_bridge_shutdown(self):
    readme = README.read_text(encoding="utf-8")
    self.assertIn(
        "Closing Blender automatically stops the local Screen Sync bridge",
        readme,
    )
    self.assertIn(
        "You do not need to disconnect before quitting Blender",
        readme,
    )
    self.assertNotIn(
        "To stop the bridge, select **Disconnect** in Blender.",
        readme,
    )
```

- [ ] **Step 2: Run the packaging test and verify failure**

Run:

```bash
/Applications/Blender.app/Contents/MacOS/Blender \
  --background --factory-startup \
  --python-expr "import sys,unittest; sys.path.insert(0, 'blender-addon'); suite=unittest.defaultTestLoader.loadTestsFromName('tests.test_packaging'); result=unittest.TextTestRunner(verbosity=2).run(suite); raise SystemExit(0 if result.wasSuccessful() else 1)"
```

Expected: failure in
`test_readme_documents_automatic_bridge_shutdown`.

- [ ] **Step 3: Update README connection and troubleshooting text**

Add these exact user-facing statements:

```text
Closing Blender automatically stops the local Screen Sync bridge and
invalidates its session. You do not need to disconnect before quitting Blender.
```

Keep **Disconnect** documented as the way to stop the bridge while Blender
remains open. Do not claim that Figma polls or automatically reconnects.

- [ ] **Step 4: Run complete verification**

Run:

```bash
/Applications/Blender.app/Contents/MacOS/Blender \
  --background --factory-startup \
  --python-expr "import sys,unittest; sys.path.insert(0, 'blender-addon'); suite=unittest.defaultTestLoader.discover('blender-addon/tests', pattern='test_*.py'); result=unittest.TextTestRunner(verbosity=2).run(suite); raise SystemExit(0 if result.wasSuccessful() else 1)"
```

Expected: all Python add-on tests pass.

Run:

```bash
/Users/hung/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node \
  --test figma-plugin/tests/*.test.js
```

Expected: 21 Figma tests execute. The two pre-existing
`selection.test.js` harness failures may remain; no Figma runtime source changes
are authorized by this plan. All other Figma tests must pass.

Run:

```bash
/Applications/Blender.app/Contents/MacOS/Blender \
  --background --factory-startup \
  --python blender-addon/tests/template_library_validation.py \
  --python-exit-code 1
```

Expected: output contains `SCREEN_SYNC_TEMPLATE_LIBRARY_PASS`.

Run the Task 1 Step 3 integration command and Task 2 Step 2 natural-exit
command.

Expected: both exit with status `0`; integration prints
`SCREEN_SYNC_BLENDER_INTEGRATION_PASS`.

- [ ] **Step 5: Build and inspect release archives**

Run:

```bash
./blender-addon/package-addon.sh
unzip -t dist/figma-screen-sync-blender-0.1.0.zip
unzip -t dist/figma-screen-sync-figma-development-source-0.1.0.zip
```

Expected: both archives are created and both integrity checks report
`No errors detected in compressed data`.

Run:

```bash
unzip -p dist/figma-screen-sync-blender-0.1.0.zip \
  figma_screen_sync/__init__.py | rg "_exit_pre_handler|exit_pre"
```

Expected: packaged source contains the exit callback and registration code.

- [ ] **Step 6: Update the documented Blender ZIP SHA-256**

Run:

```bash
shasum -a 256 dist/figma-screen-sync-blender-0.1.0.zip
```

Replace the Blender archive hash in README's verification record with the exact
command output. Do not change the Figma archive hash unless its bytes changed.

- [ ] **Step 7: Rerun packaging tests and diff checks**

Run the Step 2 packaging-test command.

Expected: all packaging tests pass.

Run:

```bash
git diff --check
git status --short --branch
```

Expected: no whitespace errors; only README and packaging-test changes are
uncommitted for this task, while `dist` remains ignored.

- [ ] **Step 8: Commit documentation and release metadata**

```bash
git add README.md blender-addon/tests/test_packaging.py
git commit -m "docs: explain automatic bridge shutdown"
```

- [ ] **Step 9: Final history and worktree check**

Run:

```bash
git log --oneline -6
git status --short --branch
```

Expected: lifecycle cleanup, natural-exit reproduction, documentation, plan,
and design commits are present; the tracked worktree is clean.
