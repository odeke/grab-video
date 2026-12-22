import os
import unittest

try:
    import tkinter

    tkinter.Tk().destroy()
    HAS_SCREEN = True
except Exception:  # no Tkinter, or no display
    HAS_SCREEN = False


@unittest.skipUnless(HAS_SCREEN, "needs Tkinter and a display")
class WindowTests(unittest.TestCase):
    def test_window_opens_and_closes(self):
        from grab_video import ui

        root, app = ui.create()
        root.update()
        self.assertEqual(root.title(), "Grab Video")
        self.assertEqual(app.quality.value, "Best")
        app.close()


if __name__ == "__main__":
    if os.environ.get("CI") and not HAS_SCREEN:
        raise SystemExit("CI must have a display")
    unittest.main()
