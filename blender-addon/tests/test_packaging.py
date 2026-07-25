import subprocess
import unittest
from pathlib import Path
from zipfile import ZipFile


SCREEN_SYNC_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_SCRIPT = SCREEN_SYNC_ROOT / "blender-addon" / "package-addon.sh"
DIST_DIR = SCREEN_SYNC_ROOT / "dist"
ADDON_INIT = SCREEN_SYNC_ROOT / "blender-addon" / "figma_screen_sync" / "__init__.py"
BLENDER_ADDON_ARCHIVE = DIST_DIR / "figma-screen-sync-blender-0.2.0.zip"
FIGMA_SOURCE_ARCHIVE = (
    DIST_DIR / "figma-screen-sync-figma-development-source-0.2.0.zip"
)
LEGACY_ARCHIVES = (
    DIST_DIR / "figma-screen-sync-blender-0.1.0.zip",
    DIST_DIR / "figma-screen-sync-figma-development-source-0.1.0.zip",
    DIST_DIR / "figma-screen-sync-figma-0.1.0.zip",
)
README = SCREEN_SYNC_ROOT / "README.md"
EXPECTED_BLENDER_ADDON_ARCHIVE = [
    "figma_screen_sync/__init__.py",
    "figma_screen_sync/bridge.py",
    "figma_screen_sync/constants.py",
    "figma_screen_sync/conversion.py",
    "figma_screen_sync/device_parameters.py",
    "figma_screen_sync/device_properties.py",
    "figma_screen_sync/models.py",
    "figma_screen_sync/naming.py",
    "figma_screen_sync/operators.py",
    "figma_screen_sync/panel.py",
    "figma_screen_sync/protocol.py",
    "figma_screen_sync/screen_service.py",
    "figma_screen_sync/template_resources.py",
    "figma_screen_sync/texture_storage.py",
    "figma_screen_sync/resources/screen_creator_library.blend",
]
EXPECTED_FIGMA_SOURCE_ARCHIVE = ["manifest.json", "code.js", "protocol.js", "ui.html"]


class PackagingTests(unittest.TestCase):
    def test_packager_creates_exact_release_archives(self):
        subprocess.run(
            [str(PACKAGE_SCRIPT)],
            cwd="/private/tmp",
            check=True,
            capture_output=True,
            text=True,
        )

        self.assertTrue(BLENDER_ADDON_ARCHIVE.is_file())
        self.assertTrue(FIGMA_SOURCE_ARCHIVE.is_file())
        for legacy_archive in LEGACY_ARCHIVES:
            self.assertFalse(legacy_archive.exists())
        with ZipFile(BLENDER_ADDON_ARCHIVE) as archive:
            self.assertEqual(
                archive.namelist().count(
                    "figma_screen_sync/device_parameters.py"
                ),
                1,
            )
            self.assertEqual(
                archive.namelist().count(
                    "figma_screen_sync/device_properties.py"
                ),
                1,
            )
            self.assertEqual(
                archive.namelist(), sorted(EXPECTED_BLENDER_ADDON_ARCHIVE)
            )
        with ZipFile(FIGMA_SOURCE_ARCHIVE) as archive:
            self.assertEqual(archive.namelist(), EXPECTED_FIGMA_SOURCE_ARCHIVE)

    def test_release_metadata_and_packager_use_version_0_2_0(self):
        addon_init = ADDON_INIT.read_text(encoding="utf-8")
        package_script = PACKAGE_SCRIPT.read_text(encoding="utf-8")

        self.assertIn('"version": (0, 2, 0),', addon_init)
        self.assertIn(BLENDER_ADDON_ARCHIVE.name, package_script)
        self.assertIn(FIGMA_SOURCE_ARCHIVE.name, package_script)

    def test_readme_does_not_claim_placeholder_bundle_is_organization_installable(self):
        readme = README.read_text(encoding="utf-8")

        self.assertIn(FIGMA_SOURCE_ARCHIVE.name, readme)
        self.assertIn(
            "This source bundle is not organization-installable while the placeholder ID remains.",
            readme,
        )
        self.assertNotIn(
            "`figma-screen-sync-figma-development-source-0.1.0.zip`",
            readme,
        )
        self.assertIn("`POST /v1/session/close`", readme)
        self.assertIn(
            "Figma clears its local connection state even when Blender cannot be reached",
            readme,
        )

    def test_readme_documents_blank_file_template_initialization_and_recovery(self):
        readme = README.read_text(encoding="utf-8")

        self.assertIn("works in blank Blender files", readme)
        self.assertIn("Start Figma Connection or Import PNG/JPG", readme)
        self.assertIn("Screen Sync Resources", readme)
        self.assertIn("editable `ScreenCreator_Base`", readme)
        self.assertIn("Restore Bundled Template", readme)
        self.assertIn("backups", readme)
        self.assertIn("Bundled template version: `1.1.0`", readme)
        self.assertIn("do not need `ScreenTool_v01d.blend`", readme)
        self.assertIn(
            "If the bundled library is missing, reinstall the Blender add-on",
            readme,
        )
        self.assertIn(
            "v0.1 Figma-linked devices are upgraded transactionally",
            readme,
        )
        self.assertIn(
            "delete the incompatible generated device and resend it from Figma",
            readme,
        )

    def test_readme_documents_direct_device_release_workflow(self):
        readme = README.read_text(encoding="utf-8")
        normalized_readme = " ".join(readme.split())

        required_phrases = (
            "**Spawn Device** creates a device without importing an image",
            "**Next Device** mode",
            "**Selected Device** mode",
            "**Device Dimensions (mm)**",
            "millimeters (`mm`)",
            "only `CID_Screen` is duplicated",
            "`CID_Body` and `CID_ScreenBevel.001` remain shared",
            "**Curve Deform** selector chooses a curve object",
            "`ScreenTool_v01d.blend` is a maintainer rebuild source",
            "**Restore Bundled Template** adopts the bundled template for existing files",
            "SCREEN_SYNC_SOURCE_BLEND=\"/Volumes/Work/H_H-Design/Google Drive/Design/42dot/Others/ScreenTool/01-workfiles/ScreenTool_v01d.blend\"",
            "blender-addon/scripts/build_template_library.py",
            "blender-addon/tests/template_library_validation.py",
            "blender-addon/package-addon.sh",
        )
        for phrase in required_phrases:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, normalized_readme)

    def test_readme_records_release_verification_without_private_report(self):
        readme = README.read_text(encoding="utf-8")

        self.assertNotIn("delivery report", readme)
        self.assertIn("Passed: `42` tests (`OK`)", readme)
        self.assertIn("`SCREEN_SYNC_BLENDER_INTEGRATION_PASS`", readme)
        self.assertIn("`SCREEN_SYNC_TEMPLATE_LIBRARY_PASS`", readme)
        self.assertIn("Passed: `21/21`", readme)
        self.assertIn("`SCREEN_SYNC_ARCHIVE_MATRIX_PASS`", readme)

    def test_readme_documents_automatic_project_texture_storage(self):
        readme = README.read_text(encoding="utf-8")

        self.assertIn("`ScreenSync` folder beside the saved `.blend` file", readme)
        self.assertIn("also packed into the `.blend` file", readme)
        self.assertIn("Save the Blender file before sending from Figma", readme)
        self.assertIn("generated screen is visible", readme)
        self.assertIn(
            "restores the prior project PNG byte-for-byte",
            readme,
        )

    def test_readme_documents_automatic_bridge_shutdown(self):
        readme = README.read_text(encoding="utf-8")

        self.assertIn(
            "Closing Blender automatically stops the local Screen Sync bridge",
            readme,
        )
        self.assertIn(
            "You do not need to disconnect before quitting Blender",
            readme,
        )
        self.assertNotIn(
            "To stop the bridge, select **Disconnect** in Blender.",
            readme,
        )


if __name__ == "__main__":
    unittest.main()
