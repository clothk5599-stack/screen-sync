import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

function readInlineUiScript() {
  const html = readFileSync(new URL("../ui.html", import.meta.url), "utf8");
  const start = html.indexOf("<script>");
  const end = html.indexOf("</script>", start);

  return html.slice(start + "<script>".length, end);
}

function createElement(dataset = {}) {
  const listeners = new Map();
  const attributes = new Map();

  return {
    dataset,
    disabled: false,
    textContent: "",
    className: "",
    addEventListener(eventName, listener) {
      listeners.set(eventName, listener);
    },
    setAttribute(name, value) {
      attributes.set(name, value);
    },
    getAttribute(name) {
      return attributes.get(name);
    },
    click() {
      if (!this.disabled) {
        listeners.get("click")?.();
      }
    },
  };
}

function createResponse(status, payload) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async json() {
      return payload;
    },
  };
}

function createUiHarness({ fetchHandler, failEncoding = false } = {}) {
  const postedMessages = [];
  const fetchCalls = [];
  const timers = [];
  const elements = {
    "connection-status": createElement(),
    "frame-name": createElement(),
    "frame-dimensions": createElement(),
    "connect-button": createElement(),
    "disconnect-button": createElement(),
    "send-button": createElement(),
    feedback: createElement(),
  };
  const scaleButtons = [
    createElement({ scale: "1" }),
    createElement({ scale: "2" }),
    createElement({ scale: "4" }),
  ];
  const document = {
    getElementById(id) {
      return elements[id];
    },
    querySelectorAll(selector) {
      return selector === ".scale-button" ? scaleButtons : [];
    },
  };
  const window = {
    setTimeout(callback, milliseconds) {
      const timer = { callback, milliseconds, cleared: false };
      timers.push(timer);
      return timer;
    },
    clearTimeout(timer) {
      timer.cleared = true;
    },
  };
  const parent = {
    postMessage(message) {
      postedMessages.push(message.pluginMessage);
    },
  };

  class TestAbortController {
    constructor() {
      this.signal = { aborted: false, listeners: [] };
    }

    abort() {
      this.signal.aborted = true;
      for (const listener of this.signal.listeners) {
        listener();
      }
    }
  }

  class TestBlob {
    constructor(parts, options) {
      this.bytes = Buffer.concat(parts.map((part) => Buffer.from(part)));
      this.type = options.type;
    }
  }

  class TestFileReader {
    readAsDataURL(blob) {
      if (failEncoding) {
        this.onerror();
        return;
      }

      this.result = `data:${blob.type};base64,${blob.bytes.toString("base64")}`;
      this.onload();
    }
  }

  const fetch = async (url, options) => {
    fetchCalls.push({ url, options });
    return fetchHandler?.(url, options) ?? createResponse(200, {});
  };
  const executeUi = new Function(
    "window",
    "document",
    "parent",
    "fetch",
    "AbortController",
    "Blob",
    "FileReader",
    readInlineUiScript(),
  );

  executeUi(
    window,
    document,
    parent,
    fetch,
    TestAbortController,
    TestBlob,
    TestFileReader,
  );

  return {
    postedMessages,
    fetchCalls,
    timers,
    elements,
    receive(pluginMessage) {
      window.onmessage({ data: { pluginMessage } });
    },
  };
}

async function flush() {
  await new Promise((resolve) => setImmediate(resolve));
  await new Promise((resolve) => setImmediate(resolve));
}

function metadata(nodeId = "12:34") {
  return {
    fileKey: "file-abc",
    nodeId,
    frameName: "Home",
    widthPx: 1920,
    heightPx: 1080,
    logicalWidth: 1920,
    logicalHeight: 1080,
  };
}

async function connectHarness(harness) {
  harness.elements["connect-button"].click();
  await flush();
}

test("inline UI runtime correlates requests, ignores stale responses, and sends bridge JSON", async () => {
  const responses = [
    createResponse(200, { status: "waiting" }),
    createResponse(200, { sessionToken: "session-token" }),
    createResponse(202, { status: "queued" }),
  ];
  const harness = createUiHarness({
    fetchHandler: async () => responses.shift(),
  });

  assert.deepEqual(harness.postedMessages, [{
    type: "inspect-selection",
    requestId: "request-1",
  }]);
  harness.receive({
    type: "selection-inspected",
    requestId: "request-0",
    metadata: metadata("stale"),
  });
  assert.equal(harness.elements["frame-name"].textContent, "No supported frame selected");

  harness.receive({
    type: "selection-inspected",
    requestId: "request-1",
    metadata: metadata(),
  });
  await connectHarness(harness);
  assert.equal(harness.elements["connection-status"].textContent, "Connected");

  harness.elements["send-button"].click();
  harness.elements["send-button"].click();
  assert.deepEqual(harness.postedMessages.at(-1), {
    type: "export-selection",
    requestId: "request-2",
    expectedNodeId: "12:34",
    exportScale: 1,
  });
  assert.equal(
    harness.postedMessages.filter((message) => message.type === "export-selection").length,
    1,
  );

  harness.receive({
    type: "selection-exported",
    requestId: "request-0",
    metadata: metadata(),
    exportScale: 1,
    imageBytes: new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]),
  });
  await flush();
  assert.equal(harness.fetchCalls.length, 2);

  harness.receive({
    type: "selection-exported",
    requestId: "request-2",
    metadata: metadata("other-node"),
    exportScale: 1,
    imageBytes: new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]),
  });
  await flush();
  assert.equal(harness.fetchCalls.length, 2);

  harness.receive({
    type: "selection-exported",
    requestId: "request-2",
    metadata: metadata(),
    exportScale: 1,
    imageBytes: new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]),
  });
  await flush();

  assert.equal(harness.fetchCalls.length, 3);
  assert.equal(harness.fetchCalls[2].url, "http://localhost:38461/v1/screens");
  assert.deepEqual(JSON.parse(harness.fetchCalls[2].options.body), {
    sessionToken: "session-token",
    source: {
      kind: "figma",
      fileKey: "file-abc",
      nodeId: "12:34",
      frameName: "Home",
    },
    widthPx: 1920,
    heightPx: 1080,
    exportScale: 1,
    imageBase64: "iVBORw0KGgo=",
  });
  assert.equal(harness.elements.feedback.textContent, "Screen queued for Blender import.");
});

test("inline UI runtime closes the Blender session before clearing local state", async () => {
  const responses = [
    createResponse(200, { status: "waiting" }),
    createResponse(200, { sessionToken: "session-token" }),
  ];
  let resolveClose;
  const closeResponse = new Promise((resolve) => {
    resolveClose = resolve;
  });
  const harness = createUiHarness({
    fetchHandler: async () => responses.shift() ?? closeResponse,
  });

  harness.receive({
    type: "selection-inspected",
    requestId: "request-1",
    metadata: metadata(),
  });
  await connectHarness(harness);
  harness.elements["disconnect-button"].click();
  await flush();

  assert.equal(harness.fetchCalls.length, 3);
  assert.equal(
    harness.fetchCalls[2].url,
    "http://localhost:38461/v1/session/close",
  );
  assert.equal(harness.fetchCalls[2].options.method, "POST");
  assert.equal(
    harness.fetchCalls[2].options.headers["Content-Type"],
    "application/json",
  );
  assert.deepEqual(
    JSON.parse(harness.fetchCalls[2].options.body),
    { sessionToken: "session-token" },
  );
  assert.equal(harness.elements["connection-status"].textContent, "Connected");
  assert.equal(harness.elements["disconnect-button"].disabled, true);
  assert.equal(
    harness.elements.feedback.textContent,
    "Closing the Blender session…",
  );

  resolveClose(createResponse(200, { status: "disconnected" }));
  await flush();

  assert.equal(harness.elements["connection-status"].textContent, "Disconnected");
  assert.equal(harness.elements["connect-button"].disabled, false);
  assert.equal(harness.elements["disconnect-button"].disabled, true);
  assert.equal(harness.elements["send-button"].disabled, true);
  assert.equal(harness.elements.feedback.textContent, "Disconnected from Blender.");
});

test("inline UI runtime clears local state when session close cannot reach Blender", async () => {
  const responses = [
    createResponse(200, { status: "waiting" }),
    createResponse(200, { sessionToken: "session-token" }),
  ];
  const harness = createUiHarness({
    fetchHandler: async () => {
      if (responses.length > 0) {
        return responses.shift();
      }
      throw new TypeError("Failed to fetch");
    },
  });

  harness.receive({
    type: "selection-inspected",
    requestId: "request-1",
    metadata: metadata(),
  });
  await connectHarness(harness);
  harness.elements["disconnect-button"].click();
  await flush();

  assert.equal(harness.fetchCalls.length, 3);
  assert.equal(
    harness.fetchCalls[2].url,
    "http://localhost:38461/v1/session/close",
  );
  assert.equal(harness.elements["connection-status"].textContent, "Disconnected");
  assert.equal(harness.elements["connect-button"].disabled, false);
  assert.equal(harness.elements["disconnect-button"].disabled, true);
  assert.equal(harness.elements["send-button"].disabled, true);
  assert.equal(
    harness.elements.feedback.textContent,
    "Disconnected locally, but Blender could not be reached. Its session may remain active until it expires or the bridge stops.",
  );

  harness.elements["send-button"].click();
  assert.equal(
    harness.postedMessages.filter((message) => message.type === "export-selection").length,
    0,
  );
});

test("inline UI runtime clears an expired session after a 401 upload response", async () => {
  const responses = [
    createResponse(200, { status: "waiting" }),
    createResponse(200, { sessionToken: "session-token" }),
    createResponse(401, { error: "Invalid or expired session" }),
  ];
  const harness = createUiHarness({
    fetchHandler: async () => responses.shift(),
  });

  harness.receive({
    type: "selection-inspected",
    requestId: "request-1",
    metadata: metadata(),
  });
  await connectHarness(harness);
  harness.elements["send-button"].click();
  harness.receive({
    type: "selection-exported",
    requestId: "request-2",
    metadata: metadata(),
    exportScale: 1,
    imageBytes: new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]),
  });
  await flush();

  assert.equal(harness.elements["connection-status"].textContent, "Disconnected");
  assert.equal(harness.elements["send-button"].disabled, true);
  assert.equal(
    harness.elements.feedback.textContent,
    "Blender session expired. Reconnect to Blender, then resend.",
  );
});

test("inline UI runtime resets the connection after an upload transport failure", async () => {
  const responses = [
    createResponse(200, { status: "waiting" }),
    createResponse(200, { sessionToken: "session-token" }),
  ];
  const harness = createUiHarness({
    fetchHandler: async () => {
      if (responses.length > 0) {
        return responses.shift();
      }
      throw new TypeError("Failed to fetch");
    },
  });

  harness.receive({
    type: "selection-inspected",
    requestId: "request-1",
    metadata: metadata(),
  });
  await connectHarness(harness);
  assert.equal(harness.elements["connection-status"].textContent, "Connected");

  harness.elements["send-button"].click();
  harness.receive({
    type: "selection-exported",
    requestId: "request-2",
    metadata: metadata(),
    exportScale: 1,
    imageBytes: new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]),
  });
  await flush();

  assert.equal(harness.elements["connection-status"].textContent, "Disconnected");
  assert.equal(harness.elements["connect-button"].disabled, false);
  assert.equal(harness.elements["disconnect-button"].disabled, true);
  assert.equal(harness.elements["send-button"].disabled, true);
  assert.equal(
    harness.elements.feedback.textContent,
    "Connection to Blender was lost. Start Blender's Screen Sync bridge, reconnect, then resend.",
  );
});

test("inline UI runtime maps bridge timeouts and protocol failures to actionable guidance", async () => {
  const timeoutHarness = createUiHarness({
    fetchHandler: async (url, options) => new Promise((resolve, reject) => {
      options.signal.listeners.push(() => reject({ name: "AbortError" }));
    }),
  });

  timeoutHarness.elements["connect-button"].click();
  await flush();
  assert.equal(timeoutHarness.timers[0].milliseconds, 3000);
  timeoutHarness.timers[0].callback();
  await flush();
  assert.match(timeoutHarness.elements.feedback.textContent, /Start Blender's Screen Sync bridge and try again/);

  const protocolHarness = createUiHarness({
    fetchHandler: async () => createResponse(400, { error: "Invalid screen request" }),
  });
  protocolHarness.elements["connect-button"].click();
  await flush();

  assert.match(protocolHarness.elements.feedback.textContent, /Blender rejected the request/);
  assert.doesNotMatch(protocolHarness.elements.feedback.textContent, /Invalid screen request/);
});

test("inline UI runtime handles native encoding failures before uploading", async () => {
  const responses = [
    createResponse(200, { status: "waiting" }),
    createResponse(200, { sessionToken: "session-token" }),
  ];
  const harness = createUiHarness({
    failEncoding: true,
    fetchHandler: async () => responses.shift(),
  });

  harness.receive({
    type: "selection-inspected",
    requestId: "request-1",
    metadata: metadata(),
  });
  await connectHarness(harness);
  harness.elements["send-button"].click();
  harness.receive({
    type: "selection-exported",
    requestId: "request-2",
    metadata: metadata(),
    exportScale: 1,
    imageBytes: new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]),
  });
  await flush();

  assert.match(harness.elements.feedback.textContent, /Could not encode the PNG/);
  assert.equal(harness.fetchCalls.length, 2);
});
