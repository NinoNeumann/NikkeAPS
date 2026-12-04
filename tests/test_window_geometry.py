import unittest
from nikkeaps.extraction.window_geometry import inside_primary,placement


class WindowGeometryTests(unittest.TestCase):
    def test_visible_frame_accepts_maximized_invisible_border(self):
        self.assertTrue(inside_primary((0,0,1920,1080),(1920,1080)))
        self.assertFalse(inside_primary((-1,0,1919,1080),(1920,1080)))

    def test_right_and_bottom_overflow_are_rejected(self):
        self.assertFalse(inside_primary((10,20,1930,800),(1920,1080)))
        self.assertFalse(inside_primary((10,20,1800,1100),(1920,1080)))

    def test_narrow_game_is_centered_at_calibrated_size(self):
        self.assertEqual(placement((42,175,1423,982),(49,175,1416,975),(1920,1080)),
                         (56,136,1807,807))

    def test_smaller_screen_preserves_reference_aspect_and_fits(self):
        x,y,w,h=placement((-7,0,1373,775),(0,0,1366,768),(1366,768))
        self.assertTrue(x>=0 and y>=0 and x+w<=1366 and y+h<=768)
        self.assertAlmostEqual((w-14)/(h-7),1793/800,delta=.005)


if __name__=='__main__':unittest.main()
