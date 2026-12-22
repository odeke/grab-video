import sys

try:
    import tkinter  # noqa: F401
except ImportError:
    sys.exit("Grab Video needs Tkinter. On Debian or Ubuntu: sudo apt install python3-tk")

from grab_video.ui import run

if __name__ == "__main__":
    run()
