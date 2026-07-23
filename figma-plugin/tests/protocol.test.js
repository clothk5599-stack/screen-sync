import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import {
  bytesToBase64,
  buildScreenRequest,
} from "../protocol.js";

function createNativeBase64Environment() {
  let readerCount = 0;

  class TestBlob {
    constructor(parts, options) {
      this.bytes = Buffer.concat(parts.map((part) => Buffer.from(part)));
      this.type = options.type;
    }
  }

  class TestFileReader {
    readAsDataURL(blob) {
      readerCount += 1;
      this.result = `data:${blob.type};base64,${blob.bytes.toString("base64")}`;
      this.onload();
    }
  }

  return {
    environment: {
      BlobConstructor: TestBlob,
      FileReaderConstructor: TestFileReader,
    },
    getReaderCount: () => readerCount,
  };
}

test("base64 preserves PNG bytes through the native browser encoding path", async () => {
  const imageBytes = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10, 0, 255, 17]);
  const nativeEnvironment = createNativeBase64Environment();

  const encoded = await bytesToBase64(imageBytes, nativeEnvironment.environment);

  assert.deepEqual(Buffer.from(encoded, "base64"), Buffer.from(imageBytes));
  assert.equal(nativeEnvironment.getReaderCount(), 1);
});

test("base64 rejects decoded PNGs above the 32 MB bridge limit", async () => {
  const nativeEnvironment = createNativeBase64Environment();
  const imageBytes = new Uint8Array((32 * 1024 * 1024) + 1);

  await assert.rejects(
    bytesToBase64(imageBytes, nativeEnvironment.environment),
    { message: "PNG exceeds the 32 MB limit. Choose a lower texture scale." },
  );
  assert.equal(nativeEnvironment.getReaderCount(), 0);
});

test("screen request is bridge-compatible JSON with original rounded dimensions", async () => {
  const nativeEnvironment = createNativeBase64Environment();
  const request = await buildScreenRequest(
    {
      fileKey: "file-abc",
      nodeId: "12:34",
      frameName: "Home",
      widthPx: 1920,
      heightPx: 1080,
      logicalWidth: 1920.4,
      logicalHeight: 1079.6,
    },
    2,
    new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]),
    "session-token",
    nativeEnvironment.environment,
  );

  assert.deepEqual(request, {
    sessionToken: "session-token",
    source: {
      kind: "figma",
      fileKey: "file-abc",
      nodeId: "12:34",
      frameName: "Home",
    },
    widthPx: 1920,
    heightPx: 1080,
    exportScale: 2,
    imageBase64: "iVBORw0KGgo=",
  });
  assert.equal(nativeEnvironment.getReaderCount(), 1);
});

test("connection UI uses the local bridge endpoints with a three-second timeout", () => {
  const ui = readFileSync(new URL("../ui.html", import.meta.url), "utf8");

  assert.match(ui, /http:\/\/localhost:38461\/v1/);
  assert.match(ui, /\/health/);
  assert.match(ui, /\/session/);
  assert.match(ui, /\/screens/);
  assert.match(ui, /AbortController/);
  assert.match(ui, /3000/);
  assert.match(ui, /Connect to Blender/);
  assert.match(ui, /Disconnect/);
  assert.match(ui, /Send to Blender/);
  assert.match(ui, /1x/);
  assert.match(ui, /2x/);
  assert.match(ui, /4x/);
  assert.doesNotMatch(ui, /localStorage|sessionStorage/);
});
