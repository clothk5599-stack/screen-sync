# Safe Blender Bridge Shutdown

## Goal

Prevent Blender from quitting unexpectedly when **Figma Screen Sync** is active
and the user closes Blender without first selecting **Disconnect**.

## Root Cause

The Figma plugin does not continuously poll Blender. It contacts the local
bridge only when the user selects **Connect to Blender**, **Send to Blender**,
or **Disconnect**.

The Blender add-on starts an HTTP server thread and may start request-handler
threads. It explicitly stops those threads when the user disconnects, disables
the add-on, or loads another `.blend` file. It does not currently register an
application-exit handler. Consequently, Blender can begin tearing down its
embedded Python runtime and native resources while Screen Sync threads and
sockets are still active.

Blender 5.2 exposes `bpy.app.handlers.exit_pre`, which runs before application
teardown. Screen Sync will use that lifecycle boundary to complete bridge
shutdown before Blender exits.

## Required Behavior

When the add-on is registered, it registers exactly one persistent
`exit_pre` handler.

When Blender begins quitting, the handler:

1. marks the bridge unavailable for new sessions and uploads;
2. invalidates the current session token;
3. clears queued payloads;
4. stops the HTTP server;
5. closes active client connections, including incomplete request bodies;
6. waits for the server and request-handler threads to finish; and
7. leaves Screen Sync in its disconnected state.

This cleanup must complete without requiring the user to select
**Disconnect** in either Blender or Figma.

Shutdown remains idempotent. Any of these sequences must be safe:

- start the bridge, then quit Blender;
- connect Figma, then quit Blender;
- quit while a client has opened an incomplete request;
- select **Disconnect**, then quit Blender;
- disable or reload the add-on, then quit Blender;
- load another `.blend` file, then quit Blender;
- invoke bridge shutdown more than once.

## Add-on Lifecycle

The add-on registers the same stop operation with both:

- the existing `load_pre` handler; and
- a new `exit_pre` handler.

Both handlers call the existing `stop_bridge()` entry point. The stop operation
continues to own bridge-state synchronization and delegates thread/socket
shutdown to `BridgeController.stop()`.

Registration must not append duplicate handlers. Unregistration and module
reload must remove both lifecycle handlers belonging to the previous module
instance before registered classes or scene properties are torn down.

The exit handler must tolerate partial registration, a bridge that was never
started, a bridge that has already stopped, and exceptions caused by stale
Blender module state. Cleanup errors must not trigger a second application
failure during quit.

## Bridge Shutdown Ordering

`BridgeController.stop()` retains a single, serialized shutdown sequence.
Under its state lock it snapshots the server, server thread, and active
connections; clears the published controller references; invalidates the
session; marks the controller not running; and clears queued work.

Outside the state lock it:

1. requests server shutdown;
2. shuts down and closes every snapshotted client socket;
3. closes the server socket; and
4. joins the server thread when it is not the current thread.

Request handlers observe the cleared running event while reading a request and
exit without enqueueing or responding after shutdown has made the bridge
unavailable.

No Blender `bpy` data access occurs from the server or request-handler threads.
The existing main-thread timer remains the only path that turns queued payloads
into Blender objects.

## Figma Behavior

No recurring health polling, retry loop, background reconnect, or automatic
Blender launch is added to Figma.

When Blender closes, Figma may continue to display its previous connected state
until the next user action. On the next **Send to Blender**, the existing
transport-failure behavior clears the local session and displays the reconnect
guidance. Selecting **Disconnect** after Blender has closed also clears Figma's
local session even though Blender cannot confirm the close request.

This design avoids creating the repeated network activity the user originally
suspected.

## Error Handling

The application-exit callback is best-effort and must never raise into Blender's
quit sequence. It catches cleanup exceptions after attempting to stop the
bridge. Normal interactive **Disconnect** behavior continues to report status
through the panel.

Bridge shutdown does not write files, modify generated screens, or delete
persisted textures. It only ends the local connection and discards payloads
that Blender has not processed.

## Testing

### Controller tests

Automated tests will verify that:

- stopping an unstarted controller is safe;
- repeated stops are safe;
- stopping a waiting bridge terminates its server thread;
- stopping a connected bridge invalidates its session;
- stopping with an incomplete request closes the client and handler thread;
- no payload can be enqueued after shutdown begins;
- a stopped controller can be started again in the same Blender process.

All thread assertions use bounded waits. A test failure must time out with a
clear message rather than hanging the suite.

### Blender lifecycle tests

The Blender integration harness will verify that:

- registration adds exactly one `load_pre` and one `exit_pre` callback;
- repeated registration or module reload does not duplicate either callback;
- invoking the exit callback stops a waiting bridge;
- invoking it stops a connected bridge;
- invoking it after interactive disconnect remains safe;
- unregistration removes both callbacks;
- handler cleanup occurs before scene properties and registered classes are
  removed.

A dedicated background Blender subprocess will register the add-on, start the
bridge, and terminate normally without explicitly disconnecting. The subprocess
must exit with status zero and print a shutdown-pass marker. This reproduces the
reported lifecycle sequence without relying on a graphical confirmation dialog.

### Regression verification

The complete Python, Blender template, Blender integration, Figma, packaging,
and ZIP-integrity checks must pass. The packaged add-on must include the updated
lifecycle code.

## Documentation

The README will state that closing Blender automatically stops the local Screen
Sync bridge and invalidates the session. Users may still select **Disconnect**
to close only the current bridge session while Blender remains open, but manual
disconnect is not required before quitting Blender.

## Out of Scope

- Automatically launching or reopening Blender from Figma.
- Recurring Figma health checks or reconnect attempts.
- Keeping a Screen Sync session alive after Blender quits.
- Changing the bridge host, port, authentication, or inactivity timeout.
- Changing texture persistence, object creation, or visibility behavior.
- Diagnosing unrelated Blender native crashes that occur when Screen Sync was
  never started.
