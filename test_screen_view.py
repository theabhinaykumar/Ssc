import unittest
from io import BytesIO

from PIL import Image
from screen_view import encode_screen, normalized_pointer, valid_frame_size, view_geometry


class GeometryTests(unittest.TestCase):
    def test_fit_upscales_and_preserves_aspect(self):
        self.assertEqual(view_geometry((800, 450), (1600, 1000)),
                         ((1600, 900), (0, 50), (1600, 1000)))

    def test_fit_shrinks_and_recenters(self):
        self.assertEqual(view_geometry((1920, 1080), (960, 600)),
                         ((960, 540), (0, 30), (960, 600)))

    def test_manual_zoom_and_scroll_bounds(self):
        self.assertEqual(view_geometry((1280, 720), (900, 600), "200%"),
                         ((2560, 1440), (0, 0), (2560, 1440)))
        self.assertEqual(view_geometry((1280, 720), (900, 600), "50%"),
                         ((640, 360), (130, 120), (900, 600)))
        self.assertEqual(view_geometry((1280, 720), (900, 600), "100%")[0],
                         (1280, 720))

    def test_pointer_coordinates_margins_and_scroll(self):
        self.assertIsNone(normalized_pointer(0, 0, (640, 360), (130, 120)))
        self.assertEqual(normalized_pointer(130, 120, (640, 360), (130, 120)), (0, 0))
        self.assertEqual(normalized_pointer(769, 479, (640, 360), (130, 120)), (1, 1))
        # Canvas pointer includes the scrolled offset.
        x, y = normalized_pointer(1279.5, 719.5, (2560, 1440), (0, 0))
        self.assertAlmostEqual(x, 0.5)
        self.assertAlmostEqual(y, 0.5)

    def test_portrait_and_render_limits(self):
        self.assertEqual(view_geometry((1080, 1920), (900, 1600))[0], (900, 1600))
        self.assertEqual(view_geometry((1920, 1080), (10000, 10000))[0], (3840, 2160))
        self.assertTrue(valid_frame_size((1920, 1080)))
        self.assertTrue(valid_frame_size((1080, 1920)))
        self.assertFalse(valid_frame_size((1920, 1920)))
        self.assertFalse(valid_frame_size((1921, 1)))

    def test_hd_and_standard_frame_limits(self):
        for hd, expected in ((False, (1280, 720)), (True, (1920, 1080))):
            picture = Image.new("RGB", (2560, 1440), "navy")
            data = encode_screen(picture, hd)
            self.assertLessEqual(len(data), 1_000_000)
            with Image.open(BytesIO(data)) as decoded:
                self.assertEqual(decoded.size, expected)
                self.assertTrue(valid_frame_size(decoded.size))

    def test_complex_frame_falls_back_to_byte_budget(self):
        picture = Image.effect_noise((1920, 1080), 100).convert("RGB")
        data = encode_screen(picture, True, max_bytes=100_000)
        self.assertIsNotNone(data)
        self.assertLessEqual(len(data), 100_000)
        with Image.open(BytesIO(data)) as decoded:
            self.assertTrue(valid_frame_size(decoded.size))


if __name__ == "__main__":
    unittest.main()
