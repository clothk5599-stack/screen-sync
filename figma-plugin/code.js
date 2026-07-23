const SUPPORTED_NODE_TYPES = new Set(["FRAME", "COMPONENT", "INSTANCE", "SECTION"]);
const SUPPORTED_EXPORT_SCALES = new Set([1, 2, 4]);

figma.showUI(__html__, { width: 360, height: 420 });

function getSelectedNode() {
  const selection = figma.currentPage.selection;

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

  return node;
}

function getSelectionMetadata(node = getSelectedNode()) {
  const logicalWidth = node.width;
  const logicalHeight = node.height;
  const widthPx = Math.round(logicalWidth);
  const heightPx = Math.round(logicalHeight);
  if (widthPx < 1 || heightPx < 1) {
    throw new Error("Selected frame dimensions must round to at least 1 px.");
  }

  return {
    fileKey: typeof figma.fileKey === "string" ? figma.fileKey.trim() : "",
    nodeId: node.id,
    frameName: node.name,
    widthPx,
    heightPx,
    logicalWidth,
    logicalHeight,
  };
}

function postSelectionError(error, requestId) {
  figma.ui.postMessage({
    type: "selection-error",
    requestId,
    message: error instanceof Error ? error.message : "Unable to inspect the selection",
  });
}

function inspectSelection(requestId) {
  try {
    figma.ui.postMessage({
      type: "selection-inspected",
      requestId,
      metadata: getSelectionMetadata(),
    });
  } catch (error) {
    postSelectionError(error, requestId);
  }
}

function assertExpectedNode(expectedNodeId) {
  const node = getSelectedNode();
  if (node.id !== expectedNodeId) {
    throw new Error("Selection changed. Re-select the frame before exporting.");
  }

  return node;
}

async function exportSelection({ requestId, expectedNodeId, exportScale }) {
  try {
    if (!SUPPORTED_EXPORT_SCALES.has(exportScale)) {
      throw new Error("Choose a texture scale of 1x, 2x, or 4x");
    }

    const node = assertExpectedNode(expectedNodeId);
    const metadata = getSelectionMetadata(node);
    if (!metadata.fileKey) {
      throw new Error(
        "Figma file key unavailable. Install this as a private or development plugin, then reopen the file.",
      );
    }

    const originalLogicalWidth = node.width;
    const originalLogicalHeight = node.height;
    const originalWidthPx = Math.round(originalLogicalWidth);
    const originalHeightPx = Math.round(originalLogicalHeight);
    const imageBytes = await node.exportAsync({
      format: "PNG",
      constraint: { type: "SCALE", value: exportScale },
    });
    assertExpectedNode(expectedNodeId);

    figma.ui.postMessage({
      type: "selection-exported",
      requestId,
      metadata: {
        ...metadata,
        widthPx: originalWidthPx,
        heightPx: originalHeightPx,
        logicalWidth: originalLogicalWidth,
        logicalHeight: originalLogicalHeight,
      },
      exportScale,
      imageBytes,
    });
  } catch (error) {
    postSelectionError(error, requestId);
  }
}

figma.ui.onmessage = (message) => {
  if (message?.type === "inspect-selection") {
    return inspectSelection(message.requestId);
  }

  if (message?.type === "export-selection") {
    return exportSelection(message);
  }
};

figma.on("selectionchange", () => {
  figma.ui.postMessage({ type: "selection-changed" });
});
