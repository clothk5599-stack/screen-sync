import unittest

from figma_screen_sync.conversion import physical_size_mm, pixels_to_mm


class ConversionTests(unittest.TestCase):
    def test_one_pixel_at_160_dpi(self):
        self.assertAlmostEqual(pixels_to_mm(1), 0.15875)

    def test_full_hd_at_160_dpi(self):
        self.assertEqual(physical_size_mm(1920, 1080), (304.8, 171.45))

    def test_rejects_non_positive_dimensions(self):
        with self.assertRaisesRegex(ValueError, "positive"):
            pixels_to_mm(0)


if __name__ == "__main__":
    unittest.main()
