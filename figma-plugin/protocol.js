const SUPPORTED_NODE_TYPES = new Set(["FRAME", "COMPONENT", "INSTANCE", "SECTION"]);
const MAX_IMAGE_BYTES = 32 * 1024 * 1024;

export function validateSelection(selection) {
  if (selection.length === 0) {
    throw new Error("Select one frame");
  }

  if (selection.length !== 1) {
    throw new Error("Select exactly one frame");
  }

  const [node] = selection;
  if (!SUPPORTED_NODE_TYPES.has(node.type)) {
    throw new Error("Select a frame, component, instance, or section");
  }

  const logicalWidth = node.width;
  const logicalHeight = node.height;
  const widthPx = Math.round(logicalWidth);
  const heightPx = Math.round(logicalHeight);
  if (widthPx < 1 || heightPx < 1) {
    throw new Error("Selected frame dimensions must round to at least 1 px.");
  }

  return {
    nodeId: node.id,
    frameName: node.name,
    widthPx,
    heightPx,
    logicalWidth,
    logicalHeight,
  };
}

export function bytesToBase64(imageBytes, environment = {}) {
  const bytes = imageBytes instanceof Uint8Array
    ? imageBytes
    : new Uint8Array(imageBytes);
  if (bytes.byteLength > MAX_IMAGE_BYTES) {
    return Promise.reject(
      new Error("PNG exceeds the 32 MB limit. Choose a lower texture scale."),
    );
  }

  const BlobConstructor = environment.BlobConstructor ?? globalThis.Blob;
  const FileReaderConstructor = environment.FileReaderConstructor ?? globalThis.FileReader;
  if (!BlobConstructor || !FileReaderConstructor) {
    return Promise.reject(
      new Error("Native browser PNG encoding is unavailable. Reopen the plugin and try again."),
    );
  }

  return new Promise((resolve, reject) => {
    const reader = new FileReaderConstructor();

    reader.onerror = () => {
      reject(new Error("Could not encode the PNG for Blender. Try a lower texture scale."));
    };
    reader.onabort = reader.onerror;
    reader.onload = () => {
      if (typeof reader.result !== "string") {
        reject(new Error("Could not encode the PNG for Blender. Try a lower texture scale."));
        return;
      }

      const separator = reader.result.indexOf(",");
      if (separator < 0) {
        reject(new Error("Could not encode the PNG for Blender. Try a lower texture scale."));
        return;
      }

      resolve(reader.result.slice(separator + 1));
    };

    try {
      reader.readAsDataURL(new BlobConstructor([bytes], { type: "image/png" }));
    } catch {
      reject(new Error("Could not encode the PNG for Blender. Try a lower texture scale."));
    }
  });
}

export async function buildScreenRequest(
  metadata,
  exportScale,
  imageBytes,
  sessionToken,
  environment,
) {
  return {
    sessionToken,
    source: {
      kind: "figma",
      fileKey: metadata.fileKey,
      nodeId: metadata.nodeId,
      frameName: metadata.frameName,
    },
    widthPx: metadata.widthPx,
    heightPx: metadata.heightPx,
    exportScale,
    imageBase64: await bytesToBase64(imageBytes, environment),
  };
}
