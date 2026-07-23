import unittest

from figma_screen_sync.naming import build_names, sanitize_name


class NamingTests(unittest.TestCase):
    def test_sanitizes_frame_name(self):
        self.assertEqual(sanitize_name("Center / Display:*"), "Center_Display")

    def test_builds_descriptive_names(self):
        names = build_names("Center Display", 2744, 1324, 435.61, 210.19)
        self.assertEqual(names.object_name, "Center_Display_435.61x210.19mm")
        self.assertEqual(names.material_name, "Center_Display_435.61x210.19mm_Screen")
        self.assertEqual(names.image_name, "Center_Display_2744x1324px")


if __name__ == "__main__":
    unittest.main()
