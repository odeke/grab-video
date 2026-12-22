"""Everything that isn't the window: finding links, downloading, clipboard, folders."""

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from collections import deque
from pathlib import Path

WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"

# Label -> maximum resolution. H.264 + AAC is preferred because chat apps play it.
QUALITIES = {"Low": 480, "Medium": 720, "Best": 1080}

_LINK = re.compile(r"https?://[^\s\"<>]+")
_PERCENT = re.compile(r"\[download\]\s+([\d.]+)%")
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if WINDOWS else 0


def find_link(text):
    """Return the first web link in `text`, or an empty string."""
    match = _LINK.search(text or "")
    return match.group(0) if match else ""


def _registry_path():
    """The PATH as Windows has it now, including anything installed since sign-in."""
    import winreg

    keys = ((winreg.HKEY_CURRENT_USER, "Environment"),
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"))
    found = []
    for hive, name in keys:
        try:
            with winreg.OpenKey(hive, name) as key:
                value = winreg.QueryValueEx(key, "Path")[0]
        except OSError:
            continue
        found += [os.path.expandvars(part) for part in value.split(os.pathsep) if part]
    return found


def _extend_path():
    """Apps started from a desktop icon often miss the folders tools are installed in."""
    if WINDOWS:
        extra = _registry_path()
    else:
        extra = ["/opt/homebrew/bin", "/usr/local/bin", str(Path.home() / ".local/bin")]
    parts = os.environ.get("PATH", "").split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join(parts + [p for p in extra if p not in parts])


_extend_path()


def ytdlp_command():
    """How to run yt-dlp here, or None if it isn't installed."""
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        return None
    return [sys.executable, "-m", "yt_dlp"]


def video_folder():
    if MAC:
        base = Path.home() / "Movies"
    else:
        base = Path.home() / "Videos"
        if not WINDOWS and shutil.which("xdg-user-dir"):
            found = subprocess.run(["xdg-user-dir", "VIDEOS"], capture_output=True, text=True).stdout.strip()
            if found and Path(found) != Path.home():
                base = Path(found)
    folder = base / "VideoGrab"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def build_command(ytdlp, link, quality, folder, result_file):
    tag = quality.lower()
    return ytdlp + [
        "--ignore-config", "--no-playlist", "--newline", "--progress", "--restrict-filenames",
        "-S", f"vcodec:h264,res:{QUALITIES[quality]},acodec:aac",
        "--merge-output-format", "mp4", "--remux-video", "mp4",
        "-P", str(folder), "-o", f"%(title).60B_%(id)s_{tag}.%(ext)s",
        "--print-to-file", "after_move:filepath", str(result_file),
        "--", link,
    ]


class Download:
    """One download, run in the background. Poll `done`, `percent`, `path` and `error`."""

    def __init__(self, link, quality, folder=None):
        self.link = link
        self.quality = quality
        self.folder = Path(folder) if folder else video_folder()
        self.percent = 0.0
        self.done = False
        self.path = None
        self.error = ""
        self._process = None
        self._cancelled = False

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            self._download()
        except OSError as problem:
            self.error = str(problem)
        finally:
            self.done = True

    def _download(self):
        ytdlp = ytdlp_command()
        if not ytdlp:
            self.error = "yt-dlp is not installed. See the README."
            return
        with tempfile.TemporaryDirectory() as temp:
            result = Path(temp) / "result.txt"
            self._process = subprocess.Popen(
                build_command(ytdlp, self.link, self.quality, self.folder, result),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                encoding="utf-8", errors="replace",
                creationflags=_NO_WINDOW, start_new_session=not WINDOWS,
            )
            if self._cancelled:
                self.cancel()
            tail = deque(maxlen=20)
            for line in self._process.stdout:
                tail.append(line.rstrip())
                match = _PERCENT.search(line)
                if match:
                    self.percent = min(100.0, float(match.group(1)))
            self._process.stdout.close()
            code = self._process.wait()
            saved = result.read_text(encoding="utf-8").splitlines() if result.exists() else []
        if code == 0 and saved and Path(saved[-1]).is_file():
            self.path = Path(saved[-1])
            self.percent = 100.0
        else:
            errors = [line for line in tail if line.startswith("ERROR")]
            self.error = "\n".join(errors or list(tail)[-4:]) or "Download failed."

    def cancel(self):
        """Stop yt-dlp and anything it started, such as ffmpeg."""
        self._cancelled = True
        process = self._process
        if not process or process.poll() is not None:
            return
        if WINDOWS:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           capture_output=True, creationflags=_NO_WINDOW)
        else:
            os.killpg(process.pid, signal.SIGTERM)


def copy_file(path):
    """Put the file itself on the clipboard. Returns True if it worked."""
    path = Path(path).resolve()
    try:
        if WINDOWS:
            quoted = str(path).replace("'", "''")
            command = ["powershell", "-NoProfile", "-STA", "-Command",
                       f"Set-Clipboard -LiteralPath '{quoted}' -ErrorAction Stop"]
            return subprocess.run(command, capture_output=True, timeout=30,
                                  creationflags=_NO_WINDOW).returncode == 0
        if MAC:
            command = ["osascript", "-e", "on run argv",
                       "-e", "set the clipboard to (POSIX file (item 1 of argv))",
                       "-e", "end run", str(path)]
            return subprocess.run(command, capture_output=True, timeout=30).returncode == 0
        if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
            command = ["wl-copy", "--type", "text/uri-list"]
        elif shutil.which("xclip"):
            command = ["xclip", "-selection", "clipboard", "-t", "text/uri-list"]
        else:
            return False
        # These tools stay running to serve the clipboard, so their output must not be piped.
        return subprocess.run(command, input=(path.as_uri() + "\r\n").encode(), timeout=30,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def open_folder(folder):
    if WINDOWS:
        os.startfile(folder)
    else:
        subprocess.Popen(["open" if MAC else "xdg-open", str(folder)])
