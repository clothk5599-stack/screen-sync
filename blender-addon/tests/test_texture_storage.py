import tempfile
import unittest
from pathlib import Path
from unittest import mock

from figma_screen_sync.models import ScreenSource
from figma_screen_sync.texture_storage import (
    TextureStorageError,
    persist_png,
    stage_png,
    texture_path,
)


def _source(file_key: str, node_id: str, frame_name: str) -> ScreenSource:
    return ScreenSource(
        kind="figma",
        frame_name=frame_name,
        file_key=file_key,
        node_id=node_id,
    )


class TextureStorageTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name).resolve()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def _temporary_paths(self):
        directory = self.root / "ScreenSync"
        if not directory.is_dir():
            return []
        return sorted(
            path.name
            for path in directory.iterdir()
            if path.name.startswith(".")
        )

    def test_unsaved_blend_is_rejected(self):
        with self.assertRaisesRegex(
            TextureStorageError,
            "Save the Blender file before sending from Figma",
        ):
            texture_path("", _source("file-a", "1:2", "Hero / Screen"))

    def test_path_is_safe_stable_and_identity_unique(self):
        blend = str(self.root / "Product.blend")
        first = texture_path(blend, _source("file-a", "1:2", "Hero / Screen"))
        persist_png(
            blend,
            _source("file-a", "1:2", "Hero / Screen"),
            b"png",
        )
        repeat = texture_path(blend, _source("file-a", "1:2", "Renamed Hero"))
        other = texture_path(blend, _source("file-a", "1:3", "Hero / Screen"))

        self.assertEqual(first.parent, self.root / "ScreenSync")
        self.assertEqual(first, repeat)
        self.assertNotEqual(first, other)
        self.assertRegex(first.name, r"^Hero_Screen_[0-9a-f]{16}\.png$")
        self.assertLessEqual(len(first.name), 120)

    def test_persist_png_creates_folder_and_replaces_same_identity(self):
        blend = str(self.root / "Product.blend")
        source = _source("file-a", "1:2", "Hero")
        path = persist_png(blend, source, b"first")
        self.assertEqual(path.read_bytes(), b"first")
        self.assertEqual(persist_png(blend, source, b"second"), path)
        self.assertEqual(path.read_bytes(), b"second")
        self.assertEqual(list(path.parent.glob(".*.tmp")), [])

    def test_staged_commit_replaces_existing_bytes_without_temporary_files(self):
        blend = str(self.root / "Product.blend")
        source = _source("file-a", "1:2", "Hero")
        destination = texture_path(blend, source)
        destination.parent.mkdir()
        destination.write_bytes(b"old")

        transaction = stage_png(blend, source, b"new")
        self.assertEqual(destination.read_bytes(), b"old")
        transaction.replace()
        self.assertEqual(destination.read_bytes(), b"new")
        transaction.commit()

        self.assertEqual(destination.read_bytes(), b"new")
        self.assertEqual(self._temporary_paths(), [])

    def test_staged_rollback_removes_fresh_png_and_temporary_files(self):
        blend = str(self.root / "Product.blend")
        source = _source("file-a", "1:2", "Hero")
        destination = texture_path(blend, source)

        transaction = stage_png(blend, source, b"new")
        transaction.replace()
        self.assertEqual(destination.read_bytes(), b"new")
        transaction.rollback()

        self.assertFalse(destination.exists())
        self.assertEqual(self._temporary_paths(), [])

    def test_staged_rollback_restores_existing_bytes_without_temporary_files(self):
        blend = str(self.root / "Product.blend")
        source = _source("file-a", "1:2", "Hero")
        destination = texture_path(blend, source)
        destination.parent.mkdir()
        destination.write_bytes(b"old-bytes")

        transaction = stage_png(blend, source, b"new-bytes")
        transaction.replace()
        self.assertEqual(destination.read_bytes(), b"new-bytes")
        transaction.rollback()

        self.assertEqual(destination.read_bytes(), b"old-bytes")
        self.assertEqual(self._temporary_paths(), [])

    def test_failed_replace_removes_temporary_file(self):
        with mock.patch(
            "figma_screen_sync.texture_storage.os.replace",
            side_effect=OSError("controlled replace failure"),
        ):
            with self.assertRaisesRegex(
                TextureStorageError,
                "controlled replace failure",
            ):
                persist_png(
                    str(self.root / "Product.blend"),
                    _source("file-a", "1:2", "Hero"),
                    b"png",
                )
        self.assertEqual(list((self.root / "ScreenSync").glob(".*.tmp")), [])

    def test_multiple_files_for_same_identity_are_rejected(self):
        blend = str(self.root / "Product.blend")
        source = _source("file-a", "1:2", "Hero")
        expected = texture_path(blend, source)
        expected.parent.mkdir()
        expected.write_bytes(b"first")
        (expected.parent / f"Duplicate_{expected.name.rsplit('_', 1)[1]}").write_bytes(
            b"second"
        )

        with self.assertRaisesRegex(
            TextureStorageError,
            "Multiple stored textures match Figma identity",
        ):
            texture_path(blend, source)


if __name__ == "__main__":
    unittest.main()
