# Figma Screen Sync

Figma Screen Sync turns a selected Figma frame into a physically sized Blender
screen. It uses a local bridge and a 160 DPI design conversion.

## Requirements

- Blender 5.2. The automated integration test used Blender 5.2.0 LTS.
- Figma desktop with permission to import a development/private plugin.
- No starter Blender file is required: the add-on works in blank Blender files.

## Release artifacts

- `dist/figma-screen-sync-blender-0.2.0.zip` — Blender add-on archive. Its
  archive root is `figma_screen_sync/`.
- `dist/figma-screen-sync-figma-development-source-0.2.0.zip` — Figma
  development/private-plugin source files: `manifest.json`, `code.js`,
  `protocol.js`, and `ui.html`.

Build both archives from the repository root:

```bash
blender-addon/package-addon.sh
```

The packager uses explicit file allowlists, removes Python caches from staging,
normalizes staged timestamps and modes, and writes fixed archive entries.
Re-running it with unchanged inputs produces byte-stable ZIP archives across
different shell umasks.

## Figma plugin ID and distribution sequence

The checked-in `manifest.json` uses `figma-screen-sync-local-dev`, a
local-development-only placeholder ID.

This source bundle is not organization-installable while the placeholder ID remains.

1. For local development, unzip the source bundle and import its manifest only
   if Figma accepts the placeholder ID for a development plugin.
2. For organization distribution, first create or register the plugin in Figma
   for the target organization.
3. Replace the manifest `id` with Figma's organization-assigned plugin ID.
4. Rebuild the source bundle, then import and test that private/development
   build in Figma.
5. Publish it to the organization only after the private test succeeds.

Do not distribute the checked-in placeholder ID as an organization plugin
identity.

## Installation

### Blender add-on

1. In Blender, open **Edit → Preferences → Add-ons**.
2. Use **Install from Disk** and select
   `figma-screen-sync-blender-0.2.0.zip`; do not unpack this archive first.
3. Enable **Figma Screen Sync**.
4. Open any existing or blank Blender file; you do not need `ScreenTool_v01d.blend`.
5. In the 3D Viewport sidebar, open the **Screen Sync** tab.

## Built-in screen template

Bundled template version: `1.1.0`.

The add-on automatically initializes the bundled screen template when you use
**Start Figma Connection or Import PNG/JPG**. This works in a new General file,
an empty file, or an existing scene.

Initialization adds a visible **Screen Sync Resources** collection to the
Outliner. It contains an editable `ScreenCreator_Base` object and its required
materials, geometry nodes, and images. The source object is hidden from the
viewport and renders so it does not appear as a working screen, but it remains
available in the Outliner for users who need to modify it.

If an exact local `ScreenCreator_Base` becomes incompatible with the bundled
template, disconnect the bridge and select **Restore Bundled Template** in the
Screen Sync panel. Restoration replaces the incompatible source with the
bundled template and preserves the previous source as a uniquely named backup
in **Screen Sync Resources**. These backups remain in the saved `.blend` file
so custom work is not silently discarded.

**Restore Bundled Template** adopts the bundled template for existing files
when their exact local source is incompatible. It keeps the prior source as a
backup, so users can continue from an existing `.blend` without rebuilding a
device by hand.

If the bundled library is missing, reinstall the Blender add-on instead of
using Restore. Restore repairs an incompatible source already stored in the
current `.blend`; reinstalling restores files that should ship inside the
add-on. Reinstall guidance takes priority when the bundled library is missing,
even if the current file also contains an incompatible template source.

After the v01d source is restored,
v0.1 Figma-linked devices are upgraded transactionally the next time their
matching Figma frame is sent. The upgrade keeps the generated object, mesh,
owned screen material, ownership metadata, physical size lock, and shared v01c
settings, then applies v01d defaults to the new Curve Deform controls. Old
generated devices are not live-editable until that upgrade succeeds. If the
add-on cannot prove that an old device is safe to upgrade,
delete the incompatible generated device and resend it from Figma; the failed
attempt leaves the existing device unchanged.

### Figma development plugin

1. Unzip `figma-screen-sync-figma-development-source-0.2.0.zip` into a
   persistent local folder.
2. In Figma desktop, use **Plugins → Development → Import plugin from
   manifest…** and choose that folder's `manifest.json`.

This imports development source; it is not an organization installation.

## Connect and send a frame

1. In Blender's **Screen Sync** panel, select **Start Figma Connection**. The
   status changes to **Waiting for Figma**.
2. In Figma, run the imported development plugin and select exactly one frame,
   component, instance, or section.
3. Select **Connect to Blender**. The plugin and Blender should show a
   connected state.
4. Choose an export scale of **1x**, **2x**, or **4x**, then select **Send to
   Blender**.

The add-on creates or updates the screen identified by the Figma file and node
ID. Sending a different frame creates a separate screen. Each generated screen
has its own material and image datablock, so changes to one screen do not change
another. **Send to Blender** automatically writes the received PNG into a
`ScreenSync` folder beside the saved `.blend` file, loads it without opening a
file picker, and ensures the generated screen is visible in the viewport and
render. The external texture is also packed into the `.blend` file for
portability. Re-sending the same frame updates that screen, replaces the PNG at
its stable project-local path, and refreshes the packed image. The object
records the generated material name, generated image name, and one unique
ownership marker shared by those owned datablocks. Updates stop safely if
metadata is missing or forged, if `CID_Screen` has been reassigned, or if the
generated material is shared with another object.

Project PNG writes share the Blender create/update transaction. If a later
create, update, or v0.1 migration step fails, Screen Sync removes a newly
created project PNG or restores the prior project PNG byte-for-byte and leaves
no staging files.

Every successful bridge start creates a fresh temporary session token. A
session expires after 30 minutes without a successful handshake or authenticated
screen upload. Figma **Disconnect** sends authenticated
`POST /v1/session/close` with the current token. Blender revokes that token,
returns to **Waiting for Figma**, and clears queued work while leaving the
loopback endpoint available for a new connection.
Figma clears its local connection state even when Blender cannot be reached
and warns that Blender may retain the session until it expires or the bridge
stops.

Blender **Disconnect**, disabling/reloading the add-on, or loading another
`.blend` file invalidates the token, closes the endpoint, and clears queued work.
Closing Blender automatically stops the local Screen Sync bridge and
invalidates its session. You do not need to disconnect before quitting Blender.

## Local image import

Use **Import PNG/JPG** in Blender's **Screen Sync** panel, then choose a local
`.png`, `.jpg`, or `.jpeg` file. The image is packed into the generated
Blender file. Local images create independent screens; the Figma physical-size
lock does not apply to them. Importing also automatically initializes the
built-in template when the current file does not yet contain it.

## Direct device workflow

**Spawn Device** creates a device without importing an image. Use it in a
blank or existing Blender file when you want a configured ScreenCreator device
before artwork is available.

With no generated Screen Sync device selected, the panel is in **Next Device**
mode: its values become the defaults for the next device created with
**Spawn Device**. Select a generated Screen Sync device to enter **Selected
Device** mode; the same panel edits that selected device live without changing
the defaults for the next device.

The **Device Dimensions (mm)** section uses explicit millimeter labels. All
device measurements are millimeters (`mm`), including Width and Height, so a
`120 mm × 80 mm` device has those physical dimensions in Blender.

Each generated device gets an independent screen material: only `CID_Screen`
is duplicated. `CID_Body` and `CID_ScreenBevel.001` remain shared, so body and
bevel edits stay consistent while each screen can display independent artwork.
The **Curve Deform** selector chooses a curve object for the selected or next
device; enable it only after choosing the curve that should drive the bend.

## Maintainer template rebuild

`ScreenTool_v01d.blend` is a maintainer rebuild source, not an end-user
requirement. End users install the bundled add-on archive; maintainers rebuild
the bundled `1.1.0` template only when updating the curated source contract.

From the repository root, rebuild the bundled library with:

```bash
SCREEN_SYNC_SOURCE_BLEND="/Volumes/Work/H_H-Design/Google Drive/Design/42dot/Others/ScreenTool/01-workfiles/ScreenTool_v01d.blend" \
SCREEN_SYNC_TEMPLATE_LIBRARY="$PWD/blender-addon/figma_screen_sync/resources/screen_creator_library.blend" \
"/Applications/Blender.app/Contents/MacOS/Blender" --factory-startup -b \
  --python-exit-code 1 --python blender-addon/scripts/build_template_library.py
```

Validate the rebuilt library before packaging:

```bash
SCREEN_SYNC_TEMPLATE_LIBRARY="$PWD/blender-addon/figma_screen_sync/resources/screen_creator_library.blend" \
"/Applications/Blender.app/Contents/MacOS/Blender" --factory-startup -b \
  --python-exit-code 1 --python blender-addon/tests/template_library_validation.py
```

Then create both release archives:

```bash
blender-addon/package-addon.sh
```

## Physical sizing and export scale

Screen dimensions use this conversion:

```text
millimeters = pixels × 25.4 / 160
```

Examples:

| Pixel dimensions | Physical dimensions at 160 DPI |
| --- | --- |
| 1920 × 1080 | 304.8 × 171.45 mm |
| 640 × 360 | 101.6 × 57.15 mm |
| 320 × 180 | 50.8 × 28.575 mm |

Figma export scale changes the texture resolution only. A 1920 × 1080 frame
sent at 1x or 2x stays 304.8 × 171.45 mm in Blender.

## Updating and locking size

Re-send a resized Figma frame to update both its artwork and its physical size.
To retain the existing physical dimensions while accepting new artwork, select
the linked Figma screen in Blender, enable **Lock Physical Size**, and re-send
the frame. The lock persists on that Figma-linked screen. Disable it before a
future send to resume size updates.

## Troubleshooting

- **Cannot connect:** Start the Blender connection first. The bridge listens
  only on `127.0.0.1:38461`; Blender and Figma must run on the same computer.
- **Figma reports a network or CSP failure:** Import the manifest that contains
  `networkAccess.allowedDomains` for `http://localhost:38461`. Re-import the
  development plugin after changing its manifest or assigned ID. Confirm that
  `localhost` resolves to the local machine and that another application is not
  using port `38461`.
- **Figma cannot send the selection:** Select exactly one supported node and
  reconnect. A stale or 30-minute-inactive session is rejected with 401. Any
  transport failure or 401 resets the plugin to **Disconnected**; start the
  Blender bridge if needed, select **Connect to Blender**, then resend.
- **Blender asks for a saved project when sending from Figma:** Choose
  **File → Save** and then resend. **Save the Blender file before sending from Figma**
  so the add-on can create the project-local `ScreenSync` texture folder.
- **Figma disconnect warns that Blender was unreachable:** The plugin is
  disconnected locally, but Blender may retain the session until its 30-minute
  inactivity limit or until the bridge stops. Reconnect when Blender is
  reachable to establish a fresh token.
- **Blender connection fails:** The template normally initializes automatically
  in any file. If an existing exact `ScreenCreator_Base` is incompatible,
  disconnect and select **Restore Bundled Template** to create a fresh source
  while keeping a backup.
- **Local import fails:** Choose a readable PNG, JPG, or JPEG with non-zero
  pixel dimensions.

To close only the current Figma session, select **Disconnect** in Figma. While
Blender remains open, select **Disconnect** in Blender to stop the bridge.
Blender disconnect closes the local endpoint, invalidates its session token,
and clears pending bridge work. Opening another `.blend` file performs the same
cleanup before the new file loads.

## Verification record

### Automated checks

| Check | Result |
| --- | --- |
| Python add-on tests | Passed: `42` tests (`OK`), including the release package and README assertions. |
| Blender fixture integration | Passed with Blender 5.2.0 LTS; output included `SCREEN_SYNC_BLENDER_INTEGRATION_PASS` for automated device acceptance. |
| Bundled template library | Passed with bundled template version `1.1.0`; output included `SCREEN_SYNC_TEMPLATE_LIBRARY_PASS`. |
| Package build and ZIP integrity | Passed under `umask 022` and `umask 077` with byte-identical archives, safe allowlisted paths, `unzip -t` success, and `SCREEN_SYNC_ARCHIVE_MATRIX_PASS`. |
| Figma plugin Node tests | Passed: `21/21`; live Figma desktop acceptance remains pending and unclaimed. |

Final archive SHA-256 values:

```text
33890d15ea166df3a7107971469ddeb86e1886a0cd7ac508891d338b33489e78  figma-screen-sync-blender-0.2.0.zip
ce4dcd9ec5ec9549ffd1fc6d6bd469f8837a0c71294a8f2360430336a7be0b42  figma-screen-sync-figma-development-source-0.2.0.zip
```

### Manual status and limitations

- Live Figma desktop acceptance: pending and unclaimed.
- Live Figma browser acceptance: pending and unclaimed.
- The organization-assigned Figma plugin ID is still a distribution
  prerequisite; the checked-in manifest ID remains local-development-only.
- The bridge is intentionally local-only, so Figma and Blender must share the
  same computer and port `38461` must be available.
