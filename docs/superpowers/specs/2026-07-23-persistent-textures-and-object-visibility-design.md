# Persistent Figma Textures and Generated Object Visibility

## Goal

Make **Send to Blender** a fully automatic Figma-to-Blender workflow. Blender
must save the received texture beside the current `.blend` file, apply it to
the generated screen, pack it into the Blender file, and ensure the generated
object is visible.

The existing **Import PNG/JPG** operator remains a separate manual fallback.

## User Experience

When the Blender file is saved and the Screen Sync bridge is running:

1. The user selects one supported node in Figma.
2. The user selects **Send to Blender**.
3. Figma sends the PNG bytes and frame metadata through the existing local
   bridge.
4. Blender creates a `ScreenSync` folder beside the saved `.blend` file when
   the folder does not exist.
5. Blender writes the texture into that folder, loads it, packs it into the
   `.blend` file, and creates or updates the corresponding screen object.
6. The generated object is visible in the viewport and render, selected, and
   active.

This path must not open Blender's image file picker.

If the `.blend` file has not been saved, Blender rejects the queued Figma
payload without writing a texture or creating an object. The Screen Sync panel
shows a clear message instructing the user to save the Blender file and send
the frame again.

## Texture Storage

The texture directory is:

```text
<directory containing the saved .blend file>/ScreenSync/
```

Each Figma-linked screen receives a stable filename derived from its Figma file
key and node ID, with a readable sanitized frame-name prefix. Identity data,
not the display name alone, determines the stable filename so that two frames
with the same name cannot overwrite each other.

Filenames must:

- end in `.png`;
- contain only filesystem-safe characters;
- remain stable when the same Figma node is resent;
- remain unique for different Figma file-key and node-ID pairs;
- have a bounded length suitable for common filesystems.

Writing uses a temporary sibling file followed by an atomic replacement of the
destination PNG. This prevents an interrupted write from leaving a partially
written texture at the stable path.

On first send, Blender creates the texture file and a new screen. On a later
send for the same Figma identity, Blender replaces the stable texture file and
updates the existing screen. A different Figma identity creates an independent
file and screen.

## Blender Image Handling

Blender loads the PNG from its final `ScreenSync` path with
`check_existing=False`, assigns the image to the generated material, and packs
the image into the `.blend` file.

The image datablock retains the final external filepath even after packing.
This provides both:

- an editable PNG in the project-local `ScreenSync` directory; and
- a packed copy that keeps the `.blend` usable if it is moved without the
  directory.

Screen Sync continues to record and validate ownership metadata for generated
objects, materials, and images. Updating a screen must preserve the existing
safety checks against forged metadata, reassigned materials, shared generated
datablocks, and duplicate Figma identities.

If texture persistence, image loading, packing, or screen creation fails,
Blender reports the failure in the existing Screen Sync status area. It must
not leave a partial destination PNG, a half-created screen, or unowned Blender
datablocks. When updating an existing screen, the previous working object,
material, image assignment, and packed image remain usable. A successfully
replaced external PNG may remain as the newest received source even if a later
Blender datablock operation fails; the error message must make the failed
screen update clear.

## Generated Object Visibility

The bundled template source remains hidden in the viewport and renders.

Because generated screens are copied from that hidden source, screen creation
must explicitly override inherited visibility state after copying:

- `hide_viewport` is false;
- `hide_render` is false;
- the object's per-view-layer hidden state is cleared in every scene view
  layer where the object is available;
- the destination collection and its layer-collection path must not prevent
  the generated object from being shown;
- the generated object is selected and made active in the current view layer.

Updating an existing Figma-linked screen applies the same visibility
normalization. This lets a resend recover a screen that inherited or retained
hidden state. Screen Sync does not alter unrelated objects or collections.

Generated screens must remain outside the `Screen Sync Resources` collection,
which continues to contain the hidden editable template source.

## Component Changes

### Texture path service

Add focused helpers responsible for:

- confirming that `bpy.data.filepath` identifies a saved `.blend` file;
- resolving and creating the sibling `ScreenSync` directory;
- producing a stable, safe filename from Figma identity and frame metadata;
- atomically writing PNG bytes.

These helpers perform filesystem work only and expose clear Screen Sync errors
to the calling service.

### Screen service

Change Figma payload handling to load the image from the persisted PNG rather
than a temporary file. Pack the loaded image while retaining its final
filepath. Keep local manual image import behavior separate.

Add a focused visibility-normalization helper and call it for newly created and
updated generated screens before activation.

### Bridge and operators

Keep the existing authenticated loopback transport and queued payload design.
No Figma-side access to the Blender project path is required or allowed. The
Blender process owns path discovery and disk writes because it knows the
current `.blend` filepath.

Continue processing Figma payloads automatically through the existing Blender
timer/operator flow. The manual image-import operator remains unchanged in
purpose and must never be invoked by a bridge payload.

### Figma plugin

The Figma plugin continues exporting PNG bytes and sending them through
`POST /v1/screens`. It does not receive, discover, or write the Blender file
path. User-facing success still means the authenticated payload was accepted
by the local bridge; Blender reports any later persistence or object-creation
error in its Screen Sync panel.

## Testing

Automated tests will verify:

- an unsaved Blender file produces the save-first error and no generated
  screen;
- a saved Blender file creates `ScreenSync` beside the `.blend`;
- unsafe and duplicate frame names produce safe, identity-unique filenames;
- resending the same Figma identity uses the same path and replaces its PNG;
- different Figma identities use different paths;
- the Blender image filepath points to the final PNG and the image is packed;
- Figma bridge processing never invokes the manual image file picker;
- new and updated screens are visible in the viewport and render;
- inherited object hide flags and per-view-layer hidden state are cleared;
- the template source remains hidden;
- generated screens remain outside `Screen Sync Resources`;
- persistence and Blender-operation failures clean up partial state;
- all existing ownership, bridge authentication, template restoration, local
  import, packaging, and Figma protocol tests continue to pass.

The Blender integration test will save a temporary `.blend` fixture, send a
Figma payload through the same processing path used by the add-on, inspect the
created PNG and Blender image datablock, verify visibility across view layers,
resend an update, save and reopen the file, and confirm the packed texture and
screen remain valid.

## Out of Scope

- Allowing Figma to browse or write arbitrary local filesystem paths.
- Changing the bridge host, port, authentication, or session lifecycle.
- Removing the manual **Import PNG/JPG** fallback.
- Automatically saving an unsaved Blender file.
- Synchronizing external edits from the `ScreenSync` folder back into Blender.
- Cleaning up texture PNGs when a generated Blender object is manually deleted.
