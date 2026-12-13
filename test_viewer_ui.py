"""Exercise the actual Tk viewer without a remote desktop or network."""
import tkinter as tk
import unittest
from types import SimpleNamespace

import customtkinter as ctk
from PIL import Image

from app import App
from screen_view import normalized_pointer


class ViewerUITest(unittest.TestCase):
    def test_zoom_focus_scrolling_and_view_only(self):
        root = ctk.CTk()
        try:
            app = App(root)
            root.geometry("1150x800")
            root.update()
            app.frame_image = Image.new("RGB", (800, 450), "navy")
            app.render_frame()
            fit_size = app.screen_size
            self.assertLessEqual(fit_size[0], app.screen.winfo_width())
            self.assertLessEqual(fit_size[1], app.screen.winfo_height())

            app.toggle_focus()
            root.update()
            self.assertFalse(app.sidebar.winfo_ismapped())
            self.assertFalse(app.connection_panel.winfo_ismapped())
            self.assertGreaterEqual(app.screen_size[0], fit_size[0])
            app.toggle_focus()
            root.update()
            self.assertTrue(app.sidebar.winfo_ismapped())

            app.change_zoom("200%")
            root.update()
            self.assertEqual(app.screen_size, (1600, 900))
            app.screen.xview_moveto(0.25)
            app.screen.yview_moveto(0.25)
            root.update()
            sent = []
            app.session = SimpleNamespace(host=False, send=lambda kind, data: sent.append((kind, data)))
            point = normalized_pointer(app.screen.canvasx(50), app.screen.canvasy(50),
                                       app.screen_size, app.screen_origin)
            self.assertIsNotNone(point)
            event = SimpleNamespace(x=50, y=50, num=1)
            app.pointer(event, "down")
            import json
            self.assertEqual(json.loads(sent[-1][1]), ["down", *point, 1])
            # Leaving the image (including a drag outside the canvas) releases input.
            app.pointer(SimpleNamespace(x=-10, y=50, num=1), "up")
            self.assertEqual(json.loads(sent[-1][1]), ["release"])
            count = len(sent)
            app.cursor_in_image = lambda: False
            app.key(SimpleNamespace(keysym="a"), "kd")
            self.assertEqual(len(sent), count)
            app.cursor_in_image = lambda: True
            app.key(SimpleNamespace(keysym="a"), "kd")
            self.assertEqual(json.loads(sent[-1][1]), ["kd", "a"])
            app.deactivate_input()
            self.assertEqual(json.loads(sent[-1][1]), ["release"])
            app.toggle_view_only()
            self.assertEqual(json.loads(sent[-1][1]), ["release"])
            count = len(sent)
            app.pointer(event, "down")
            self.assertEqual(len(sent), count)
            app.session = None
            app.change_zoom("50%")
            self.assertEqual(app.screen_size, (400, 225))
            app.placeholder()
            self.assertIsNone(app.frame_image)
            self.assertIsNone(app.screen_size)
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
