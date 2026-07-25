import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .models import ScreenSource
from .naming import sanitize_name


class TextureStorageError(RuntimeError):
    pass


@dataclass
class PngFileTransaction:
    destination: Path
    staged_path: Path
    backup_path: Path | None = None
    _original_moved: bool = False
    _replaced: bool = False
    _finished: bool = False

    def replace(self) -> None:
        if self._finished or self._replaced:
            raise TextureStorageError("PNG transaction is not replaceable")
        try:
            if self.destination.exists():
                descriptor, backup_name = tempfile.mkstemp(
                    prefix=f".{self.destination.stem}-",
                    suffix=".backup.tmp",
                    dir=self.destination.parent,
                )
                os.close(descriptor)
                self.backup_path = Path(backup_name)
                os.replace(self.destination, self.backup_path)
                self._original_moved = True
            os.replace(self.staged_path, self.destination)
            self._replaced = True
        except Exception as error:
            try:
                self.rollback()
            except TextureStorageError as rollback_error:
                raise TextureStorageError(
                    f"{error}; PNG rollback failed: {rollback_error}"
                ) from error
            raise TextureStorageError(str(error)) from error

    def commit(self) -> None:
        if self._finished or not self._replaced:
            raise TextureStorageError("PNG transaction is not committable")
        try:
            if self.backup_path is not None:
                self.backup_path.unlink(missing_ok=True)
            self.staged_path.unlink(missing_ok=True)
        except Exception as error:
            raise TextureStorageError(str(error)) from error
        self._finished = True

    def rollback(self) -> None:
        if self._finished:
            return
        rollback_errors = []
        if self._original_moved:
            try:
                if self.backup_path is None or not self.backup_path.exists():
                    raise TextureStorageError(
                        "Original project PNG backup is missing"
                    )
                os.replace(self.backup_path, self.destination)
            except Exception as error:
                rollback_errors.append(error)
        elif self._replaced:
            try:
                self.destination.unlink(missing_ok=True)
            except Exception as error:
                rollback_errors.append(error)
        try:
            self.staged_path.unlink(missing_ok=True)
        except Exception as error:
            rollback_errors.append(error)
        if self.backup_path is not None and not self._original_moved:
            try:
                self.backup_path.unlink(missing_ok=True)
            except Exception as error:
                rollback_errors.append(error)
        if rollback_errors:
            details = "; ".join(str(error) for error in rollback_errors)
            raise TextureStorageError(details)
        self._finished = True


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


def stage_png(
    blend_filepath: str,
    source: ScreenSource,
    image_bytes: bytes,
) -> PngFileTransaction:
    destination = texture_path(blend_filepath, source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.stem}-",
        suffix=".stage.tmp",
        dir=destination.parent,
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(image_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        return PngFileTransaction(
            destination=destination,
            staged_path=temporary_path,
        )
    except Exception as error:
        temporary_path.unlink(missing_ok=True)
        raise TextureStorageError(str(error)) from error


def persist_png(
    blend_filepath: str,
    source: ScreenSource,
    image_bytes: bytes,
) -> Path:
    transaction = stage_png(
        blend_filepath,
        source,
        image_bytes,
    )
    try:
        transaction.replace()
        transaction.commit()
    except Exception:
        transaction.rollback()
        raise
    return transaction.destination
