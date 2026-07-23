import hashlib
import os
import tempfile
from pathlib import Path

from .models import ScreenSource
from .naming import sanitize_name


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
    directory = Path(blend_filepath).resolve().parent / "ScreenSync"
    existing = sorted(directory.glob(f"*_{suffix}.png"))
    if len(existing) > 1:
        raise TextureStorageError(
            f"Multiple stored textures match Figma identity {suffix}"
        )
    if existing:
        return existing[0]

    readable = sanitize_name(source.frame_name)[:90]
    return directory / f"{readable}_{suffix}.png"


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
