import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { validateSelection } from "../protocol.js";

test("zero selections returns Select one frame", () => {
  assert.throws(
    () => validateSelection([]),
    { message: "Select one frame" },
  );
});

test("multiple selections returns Select exactly one frame", () => {
  assert.throws(
    () => validateSelection([
      { type: "FRAME", id: "1:2", name: "Landing", width: 1920, height: 1080 },
      { type: "FRAME", id: "1:3", name: "Pricing", width: 1440, height: 900 },
    ]),
    { message: "Select exactly one frame" },
  );
});

test("unsupported node returns the supported-node guidance", () => {
  assert.throws(
    () => validateSelection([
      { type: "RECTANGLE", id: "1:2", name: "Background", width: 1920, height: 1080 },
    ]),
    { message: "Select a frame, component, instance, or section" },
  );
});

test("selection metadata keeps original dimensions at export scale 2", () => {
  const metadata = validateSelection([
    { type: "FRAME", id: "12:34", name: "Home", width: 1920, height: 1080 },
  ]);

  assert.deepEqual(metadata, {
    nodeId: "12:34",
    frameName: "Home",
    widthPx: 1920,
    heightPx: 1080,
    logicalWidth: 1920,
    logicalHeight: 1080,
  });
});

test("selection metadata rounds bridge dimensions while preserving logical dimensions", () => {
  const metadata = validateSelection([
    { type: "FRAME", id: "12:34", name: "Home", width: 1920.4, height: 1079.6 },
  ]);

  assert.deepEqual(metadata, {
    nodeId: "12:34",
    frameName: "Home",
    widthPx: 1920,
    heightPx: 1080,
    logicalWidth: 1920.4,
    logicalHeight: 1079.6,
  });
});

test("selection rejects dimensions that round below one pixel", () => {
  assert.throws(
    () => validateSelection([
      { type: "FRAME", id: "12:34", name: "Home", width: 0.4, height: 1080 },
    ]),
    { message: "Selected frame dimensions must round to at least 1 px." },
  );
});

async function createControllerHarness({ fileKey = "file-abc", selection }) {
  const postedMessages = [];
  const listeners = new Map();
  const figmaHarness = {
    fileKey,
    currentPage: { selection },
    showUI() {},
    on(eventName, listener) {
      listeners.set(eventName, listener);
    },
    ui: {
      postMessage(message) {
        postedMessages.push(message);
      },
    },
  };

  globalThis.__html__ = "<html></html>";
  globalThis.figma = figmaHarness;
  await import(`../code.js?test=${Date.now()}-${Math.random()}`);

  return {
    postedMessages,
    setSelection(nextSelection) {
      figmaHarness.currentPage.selection = nextSelection;
      listeners.get("selectionchange")?.();
    },
    async send(message) {
      return figmaHarness.ui.onmessage(message);
    },
    cleanup() {
      delete globalThis.__html__;
      delete globalThis.figma;
    },
  };
}

function createFrame({
  id = "12:34",
  name = "Home",
  width = 1920,
  height = 1080,
  imageBytes = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]),
} = {}) {
  const exportCalls = [];

  return {
    type: "FRAME",
    id,
    name,
    width,
    height,
    exportCalls,
    async exportAsync(settings) {
      exportCalls.push(settings);
      return imageBytes;
    },
  };
}

test("controller echoes inspect request IDs and exports the matching selection snapshot", async () => {
  const imageBytes = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]);
  const node = createFrame({ width: 1920.4, height: 1079.6, imageBytes });
  const harness = await createControllerHarness({ selection: [node] });

  try {
    await harness.send({ type: "inspect-selection", requestId: "inspect-7" });
    assert.deepEqual(harness.postedMessages.shift(), {
      type: "selection-inspected",
      requestId: "inspect-7",
      metadata: {
        fileKey: "file-abc",
        nodeId: "12:34",
        frameName: "Home",
        widthPx: 1920,
        heightPx: 1080,
        logicalWidth: 1920.4,
        logicalHeight: 1079.6,
      },
    });

    await harness.send({
      type: "export-selection",
      requestId: "export-8",
      expectedNodeId: "12:34",
      exportScale: 2,
    });

    assert.deepEqual(node.exportCalls, [{
      format: "PNG",
      constraint: { type: "SCALE", value: 2 },
    }]);
    assert.deepEqual(harness.postedMessages.shift(), {
      type: "selection-exported",
      requestId: "export-8",
      metadata: {
        fileKey: "file-abc",
        nodeId: "12:34",
        frameName: "Home",
        widthPx: 1920,
        heightPx: 1080,
        logicalWidth: 1920.4,
        logicalHeight: 1079.6,
      },
      exportScale: 2,
      imageBytes,
    });
  } finally {
    harness.cleanup();
  }
});

test("controller rejects an export when the selection no longer matches its snapshot", async () => {
  const initialNode = createFrame({ id: "12:34" });
  const selectedNode = createFrame({ id: "56:78" });
  const harness = await createControllerHarness({ selection: [initialNode] });

  try {
    harness.setSelection([selectedNode]);
    harness.postedMessages.length = 0;
    await harness.send({
      type: "export-selection",
      requestId: "export-9",
      expectedNodeId: "12:34",
      exportScale: 1,
    });

    assert.deepEqual(initialNode.exportCalls, []);
    assert.deepEqual(selectedNode.exportCalls, []);
    assert.deepEqual(harness.postedMessages, [{
      type: "selection-error",
      requestId: "export-9",
      message: "Selection changed. Re-select the frame before exporting.",
    }]);
  } finally {
    harness.cleanup();
  }
});

test("controller blocks export without a private-plugin file key", async () => {
  const node = createFrame();
  const harness = await createControllerHarness({ fileKey: null, selection: [node] });

  try {
    await harness.send({
      type: "export-selection",
      requestId: "export-10",
      expectedNodeId: "12:34",
      exportScale: 1,
    });

    assert.deepEqual(node.exportCalls, []);
    assert.deepEqual(harness.postedMessages, [{
      type: "selection-error",
      requestId: "export-10",
      message: "Figma file key unavailable. Install this as a private or development plugin, then reopen the file.",
    }]);
  } finally {
    harness.cleanup();
  }
});

test("manifest limits network access to the local bridge exactly", () => {
  const manifest = JSON.parse(
    readFileSync(new URL("../manifest.json", import.meta.url), "utf8"),
  );

  assert.deepEqual(manifest, {
    name: "Figma Screen Sync",
    id: "figma-screen-sync-local-dev",
    api: "1.0.0",
    main: "code.js",
    ui: "ui.html",
    editorType: ["figma"],
    documentAccess: "dynamic-page",
    enablePrivatePluginApi: true,
    networkAccess: {
      allowedDomains: ["http://localhost:38461"],
      reasoning: "Connects selected frames to the user's local Blender session.",
    },
  });
});
