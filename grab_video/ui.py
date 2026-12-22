"""The window. All logic lives in core.py; Tk is only ever touched from the main thread."""

import math
import queue
import re
import threading
import time
import tkinter as tk
from functools import lru_cache
from pathlib import Path
from tkinter import font as tkfont

from . import core

BG = "#f5f6f8"
SURFACE = "#ffffff"
TRACK = "#e6e8ec"
BORDER = "#c9cdd5"
INK = "#16181d"
SLATE = "#4a505c"
MUTED = "#5a606c"
ACCENT = "#e62129"  # the icon's red
ACCENT_HOVER = "#c9161e"
GOOD = "#0b7a4b"
BAD = "#b3261e"

WIDTH = 412  # content width; every size here is in 96-dpi pixels and scaled on use


# --- Drawing -----------------------------------------------------------------------------

def _rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _mix(under, over, amount):
    return tuple(round(u + (o - u) * amount) for u, o in zip(under, over))


@lru_cache(maxsize=64)
def _rounded_rows(w, h, r, bg, layers):
    """RGB rows of an anti-aliased rounded rectangle, which Tk can't draw on Windows or X11."""
    layers = [(inset, _rgb(color)) for inset, color in layers]

    def corner(x, y):
        color, distance = _rgb(bg), math.hypot(r - x - 0.5, r - y - 0.5)
        for inset, over in layers:
            color = _mix(color, over, max(0.0, min(1.0, r - inset + 0.5 - distance)))
        return bytes(color)

    def edge(depth):
        return bytes([color for inset, color in layers if inset <= depth][-1])

    edges = [edge(depth) for depth in range(r)]
    top = []
    for y in range(r):
        left = [corner(x, y) for x in range(r)]
        top.append(b"".join(left) + edges[y] * (w - 2 * r) + b"".join(reversed(left)))
    side = b"".join(edges) + edges[-1] * (w - 2 * r) + b"".join(reversed(edges))
    return top + [side] * (h - 2 * r) + top[::-1]


def _outline(x, y, w, h, r, limit):
    points = []
    corners = ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0),
               (x + r, y + h - r, 90), (x + r, y + r, 180))
    for cx, cy, start in corners:
        for step in range(0, 91, 6):
            angle = math.radians(start + step)
            points += [min(cx + r * math.cos(angle), limit), cy + r * math.sin(angle)]
    return points


def draw_rounded(canvas, x, y, w, h, r, bg, *layers, done=0, done_fill=None):
    """Rounded rectangle made of (inset, color) layers, outermost first.

    Its first `done` pixels, if any, use `done_fill` instead.
    """
    if done:
        done = max(r, min(w, done))
    if core.MAC:  # Aqua smooths canvas shapes itself, and images would look soft on Retina.
        for n, color in layers:
            canvas.create_polygon(_outline(x + n, y + n, w - 2 * n, h - 2 * n, r - n, x + w), fill=color)
        if done:
            canvas.create_polygon(_outline(x, y, w, h, r, x + done), fill=done_fill)
        return
    rows = _rounded_rows(w, h, r, bg, layers)
    if done:
        filled = _rounded_rows(w, h, r, bg, ((0, done_fill),))
        rows = [a[:done * 3] + b[done * 3:] for a, b in zip(filled, rows)]
    image = tk.PhotoImage(master=canvas, data=b"P6 %d %d 255\n" % (w, h) + b"".join(rows), format="ppm")
    canvas.images.append(image)  # Tk drops images nobody references
    canvas.create_image(x, y, image=image, anchor="nw")


class Theme:
    """Pixel sizes and fonts for this screen."""

    def __init__(self, root):
        # macOS works in points and scales by itself.
        self.scale = 1.0 if core.MAC else max(1.0, root.winfo_fpixels("1i") / 96)
        installed = set(tkfont.families(root))
        family = tkfont.Font(root=root, name="TkDefaultFont", exists=True).actual("family")
        if core.WINDOWS:
            wanted = ["Segoe UI"]
        elif core.MAC:
            wanted = []  # the default already is the system font
        else:
            wanted = ["Inter", "Cantarell", "Ubuntu", "Noto Sans", "DejaVu Sans"]
        family = next((name for name in wanted if name in installed), family)
        strong, weight = family, "bold"
        if "Segoe UI Semibold" in installed and core.WINDOWS:
            strong, weight = "Segoe UI Semibold", "normal"
        self.title = (strong, -self.px(24), weight)
        self.strong = (strong, -self.px(15), weight)
        self.body = (family, -self.px(15))
        self.small = (family, -self.px(13))
        self.small_strong = (strong, -self.px(13), weight)

    def px(self, size):
        return round(size * self.scale)


# --- Controls ----------------------------------------------------------------------------

class Control(tk.Canvas):
    """Base for the drawn controls: hover, press, keyboard focus and enabled state."""

    def __init__(self, parent, theme, width, height, bg=BG):
        super().__init__(parent, width=width, height=height, bg=bg, bd=0,
                         highlightthickness=0, takefocus=1)
        self.theme, self.w, self.h = theme, width, height
        self.images = []
        self.enabled = True
        self.hover = self.focused = False
        for event, name, value in (("<Enter>", "hover", True), ("<Leave>", "hover", False),
                                   ("<FocusIn>", "focused", True), ("<FocusOut>", "focused", False)):
            self.bind(event, lambda _e, n=name, v=value: self.change(**{n: v}))

    def change(self, **values):
        if all(getattr(self, name) == value for name, value in values.items()):
            return
        for name, value in values.items():
            setattr(self, name, value)
        if "enabled" in values:
            self.configure(takefocus=int(self.enabled))
        self.redraw()

    def redraw(self):
        self.delete("all")
        self.images.clear()
        self.configure(cursor=self.pointer() if self.enabled else "")
        self.draw()

    @staticmethod
    def pointer():
        return "pointinghand" if core.MAC else "hand2"

    def contains(self, event):
        return 0 <= event.x < self.w and 0 <= event.y < self.h


class MainButton(Control):
    """The one big button. While working it is also the progress bar."""

    def __init__(self, parent, theme, text, command):
        ring = theme.px(4)
        super().__init__(parent, theme, theme.px(WIDTH) + 2 * ring, theme.px(48) + 2 * ring)
        self.ring, self.text, self.command = ring, text, command
        self.progress = None  # 0..1 while working
        self.bind("<ButtonRelease-1>", lambda e: self.contains(e) and self.press())
        for key in ("<space>", "<Return>", "<KP_Enter>"):
            self.bind(key, self.press)
        self.redraw()

    def press(self, _event=None):
        if self.enabled:
            self.command()
        return "break"

    def draw(self):
        ring, w, h, r = self.ring, self.w - 2 * self.ring, self.h - 2 * self.ring, self.theme.px(12)
        if self.progress is None:
            fill = ACCENT_HOVER if self.hover else ACCENT
            if self.focused:
                draw_rounded(self, 0, 0, self.w, self.h, r + ring, BG,
                             (0, INK), (self.theme.px(2), BG), (ring, fill))
            else:
                draw_rounded(self, ring, ring, w, h, r, BG, (0, fill))
        else:
            draw_rounded(self, ring, ring, w, h, r, BG, (0, SLATE),
                         done=round(w * self.progress), done_fill=ACCENT)
        self.create_text(self.w // 2, self.h // 2, text=self.text, fill="#ffffff", font=self.theme.strong)


class Segments(Control):
    """Pick one of a few options. One Tab stop; the arrow keys move the choice."""

    def __init__(self, parent, theme, options, value):
        super().__init__(parent, theme, theme.px(WIDTH), theme.px(44))
        self.options, self.value = options, value  # options: [(name, detail)]
        self.over = None
        self.bind("<Motion>", lambda e: self.change(over=self.at(e)))
        self.bind("<Leave>", lambda _e: self.change(over=None, hover=False))
        self.bind("<Button-1>", lambda e: self.choose(self.at(e)))
        self.bind("<Left>", lambda _e: self.step(-1))
        self.bind("<Right>", lambda _e: self.step(1))
        self.redraw()

    def at(self, event):
        index = int(event.x * len(self.options) / self.w)
        return self.options[max(0, min(len(self.options) - 1, index))][0]

    def choose(self, name):
        if self.enabled:
            self.change(value=name)

    def step(self, by):
        names = [name for name, _ in self.options]
        self.choose(names[max(0, min(len(names) - 1, names.index(self.value) + by))])

    def draw(self):
        px = self.theme.px
        name_font = tkfont.Font(root=self, font=self.theme.small_strong)
        detail_font = tkfont.Font(root=self, font=self.theme.small)
        draw_rounded(self, 0, 0, self.w, self.h, px(12), BG,
                     (0, INK if self.focused else TRACK), (px(2), TRACK))
        pad, gap = px(4), px(6)
        cell = (self.w - 2 * pad) / len(self.options)
        for index, (name, detail) in enumerate(self.options):
            chosen = name == self.value
            left = pad + round(index * cell)
            if chosen:
                draw_rounded(self, left, pad, round(cell), self.h - 2 * pad, px(9), TRACK,
                             (0, SURFACE if self.enabled else BG))
            strong = self.enabled and (chosen or self.over == name)
            name_width = name_font.measure(name)
            x = left + (round(cell) - name_width - gap - detail_font.measure(detail)) // 2
            self.create_text(x, self.h // 2, text=name, anchor="w", font=self.theme.small_strong,
                             fill=INK if strong else MUTED)
            self.create_text(x + name_width + gap, self.h // 2, text=detail, anchor="w",
                             font=self.theme.small, fill=MUTED)


class TextButton(tk.Label):
    """A quiet text action such as Paste or Open folder."""

    def __init__(self, parent, theme, text, command, bg=BG):
        super().__init__(parent, text=text, bg=bg, fg=INK, font=theme.small_strong, bd=0,
                         padx=theme.px(3), pady=theme.px(3), cursor=Control.pointer(), takefocus=1,
                         highlightthickness=theme.px(2), highlightbackground=bg)
        self.command, self.enabled = command, True
        # Tk gives a Label room for a focus ring, but a Label never shows it by itself.
        self.bind("<FocusIn>", lambda _e: self.configure(highlightbackground=INK, highlightcolor=INK))
        self.bind("<FocusOut>", lambda _e: self.configure(highlightbackground=bg, highlightcolor=bg))
        self.bind("<Enter>", lambda _e: self.enabled and self.configure(fg=ACCENT_HOVER))
        self.bind("<Leave>", lambda _e: self.enabled and self.configure(fg=INK))
        self.bind("<ButtonRelease-1>", self.press)
        for key in ("<space>", "<Return>", "<KP_Enter>"):
            self.bind(key, self.press)

    def press(self, _event=None):
        if self.enabled:
            self.command()
        return "break"

    def change(self, enabled):
        self.enabled = enabled
        self.configure(fg=INK if enabled else MUTED, takefocus=int(enabled),
                       cursor=Control.pointer() if enabled else "")


class LinkField(tk.Canvas):
    """The link box, with a placeholder and a Paste button inside it."""

    def __init__(self, parent, theme, on_paste):
        px = theme.px
        self.theme, self.w, self.h = theme, px(WIDTH), px(48)
        super().__init__(parent, width=self.w, height=self.h, bg=BG, bd=0, highlightthickness=0)
        self.images = []
        self.text = tk.StringVar(self)
        self.entry = tk.Entry(self, textvariable=self.text, font=theme.body, bg=SURFACE, fg=INK, bd=0,
                              relief="flat", highlightthickness=0, insertbackground=INK,
                              insertwidth=px(1.5), selectbackground="#cfd6e4", selectforeground=INK,
                              disabledbackground=SURFACE, disabledforeground=MUTED)
        self.hint = tk.Label(self, text="Paste a video link", font=theme.body, bg=SURFACE, fg=MUTED,
                             bd=0, padx=0, pady=0, cursor="xterm")
        self.hint.bind("<Button-1>", lambda _e: self.entry.focus_set())
        self.paste = TextButton(self, theme, "Paste", on_paste, bg=SURFACE)
        self.entry.bind("<FocusIn>", lambda _e: self.draw(self.paste.enabled))
        self.entry.bind("<FocusOut>", lambda _e: self.draw(False))
        self.entry.bind("<<Paste>>", self._on_paste_key)
        self.entry.bind("<Control-a>", self._select_all)
        self.text.trace_add("write", lambda *_: self._place_hint())
        self.draw(False)
        self._place_hint()

    def draw(self, focused):
        px = self.theme.px
        self.delete("all")
        self.images.clear()
        draw_rounded(self, 0, 0, self.w, self.h, px(12), BG,
                     (0, INK if focused else BORDER), (px(2) if focused else px(1), SURFACE))
        paste_width = self.paste.winfo_reqwidth()
        self.create_window(px(16), self.h // 2, window=self.entry, anchor="w",
                           width=self.w - paste_width - px(35), height=px(28))
        self.create_window(self.w - px(11), self.h // 2, window=self.paste, anchor="e")

    def _place_hint(self):
        if self.text.get():
            self.hint.place_forget()
        else:
            self.hint.place(x=self.theme.px(18), rely=0.5, anchor="w")
            self.hint.lift()

    def clipboard_link(self):
        try:
            return core.find_link(self.clipboard_get())
        except tk.TclError:  # empty, or something that isn't text
            return ""

    def fill(self, link):
        self.text.set(link)
        self.entry.icursor("end")

    def _on_paste_key(self, _event):
        if self.clipboard_link():  # a pasted link replaces the old one
            self.paste.press()
            return "break"
        return None  # let Tk paste other text as usual

    def _select_all(self, _event):
        self.entry.select_range(0, "end")
        return "break"

    def change(self, enabled):
        self.entry.configure(state="normal" if enabled else "disabled")
        self.paste.change(enabled)
        self.draw(enabled and self.focus_get() is self.entry)


# --- The app -----------------------------------------------------------------------------

def short_error(text):
    """Turn yt-dlp's output into one short sentence."""
    lower = text.lower()
    known = (
        (("yt-dlp is not installed",), "yt-dlp isn't installed. The README shows how to add it."),
        (("ffmpeg is not installed", "ffmpeg not found"),
         "ffmpeg isn't installed. The README shows how to add it."),
        (("unsupported url",), "No video found at this link."),
        (("failed to resolve", "getaddrinfo", "timed out", "connection refused", "unreachable"),
         "Couldn't reach the site. Check the link and your connection."),
        (("private video", "sign in", "log in", "login", "cookies"),
         "This video is private or needs a login."),
        (("no space left",), "The disk is full."),
    )
    for needles, message in known:
        if any(needle in lower for needle in needles):
            return message
    line = next((part for part in text.splitlines() if part.strip()), "Download failed.")
    line = re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*)?([\w-]+:\s+)?", "", line).strip()
    line = re.split(r"(?<=[.!?])\s|;", line)[0].rstrip(".")
    return line + "." if len(line) <= 120 else line[:117].rstrip() + "…"


class App:
    def __init__(self, root):
        self.root = root
        self.theme = Theme(root)
        self.results = queue.Queue()
        self.waiting = 0      # background jobs still running
        self.download = None  # the running download
        self.cancelled = False
        self.path = None      # the last downloaded file
        self.shown = 0.0
        self.peak = 0.0
        self._build()
        self.field.fill(self.field.clipboard_link())
        self.field.entry.focus_set()
        self._show_idle()
        self._background(core.ytdlp_command, self._checked)

    def _build(self):
        px = self.theme.px
        self.root.configure(bg=BG)
        # The main button is a little wider than the rest to make room for its focus ring.
        page = tk.Frame(self.root, bg=BG)
        page.pack(padx=px(24), pady=px(20))
        tk.Label(page, text="Grab a video", font=self.theme.title, bg=BG, fg=INK, bd=0,
                 padx=0, pady=0).pack(anchor="w", padx=px(4), pady=(0, px(16)))
        self.field = LinkField(page, self.theme, self._paste)
        self.field.pack(padx=px(4))
        options = [(name, "%dp" % lines) for name, lines in core.QUALITIES.items()]
        self.quality = Segments(page, self.theme, options, "Best")
        self.quality.pack(padx=px(4), pady=(px(12), px(8)))
        self.button = MainButton(page, self.theme, "Download", self._start)
        self.button.pack()

        footer = tk.Frame(page, bg=BG)
        footer.pack(fill="x", padx=(px(4), px(1)), pady=(px(8), 0))
        self.status = tk.Label(footer, font=self.theme.small, bg=BG, bd=0, padx=0, pady=px(5),
                               justify="left", anchor="w")
        self.status.pack(side="left", anchor="n")
        self.actions = tk.Frame(footer, bg=BG)
        self.actions.pack(side="right", anchor="n")
        self.copy = TextButton(self.actions, self.theme, "Copy video", self._copy)
        self.folder = TextButton(self.actions, self.theme, "Open folder", self._open_folder)
        self.cancel = TextButton(self.actions, self.theme, "Cancel", self._cancel)
        self.root.bind("<Return>", lambda _e: self._start())
        self.root.bind("<KP_Enter>", lambda _e: self._start())

    # Showing things

    def _say(self, text, color=MUTED, actions=()):
        for action in (self.copy, self.folder, self.cancel):
            action.pack_forget()
        for action in actions:
            action.change(True)
            action.pack(side="left", padx=(self.theme.px(8), 0))
        room = sum(action.winfo_reqwidth() + self.theme.px(8) for action in actions)
        self.status.configure(text=text, fg=color, wraplength=self.theme.px(WIDTH - 12) - room)

    def _finish(self, text, color=MUTED):
        """Back to a state where everything can be used."""
        self._set_working(False)
        self._say(text, color, (self.copy, self.folder) if self.path else (self.folder,))
        focused = self.root.focus_get()
        if focused and not focused.winfo_manager():  # its button has just gone away
            self.field.entry.focus_set()

    def _show_idle(self):
        try:
            folder = core.video_folder()
            text = "Saves to %s/%s" % (folder.parent.name, folder.name)
        except OSError:
            text = ""
        self._finish(text)

    def _set_working(self, working, text="Download"):
        self.field.change(not working)
        self.quality.change(enabled=not working)
        self.button.change(enabled=not working, text=text, progress=self.shown if working else None)

    # Background work

    def _background(self, work, then):
        """Run `work` off the main thread, then call `then(value, problem)` on it."""
        def job():
            try:
                self.results.put((then, work(), None))
            except Exception as problem:  # reported by `then`
                self.results.put((then, None, problem))
        self.waiting += 1
        threading.Thread(target=job, daemon=True).start()
        if self.waiting == 1:
            self.root.after(40, self._collect)

    def _collect(self):
        while not self.results.empty():
            then, value, problem = self.results.get()
            self.waiting -= 1
            then(value, problem)
        if self.waiting:
            self.root.after(40, self._collect)

    # Actions

    def _checked(self, command, _problem):
        if not command and self.button.enabled:
            self._finish(short_error("yt-dlp is not installed"), BAD)

    def _paste(self):
        link = self.field.clipboard_link()
        if link:
            self.field.fill(link)
            self.field.entry.focus_set()
            self.path = None
            self._show_idle()
        else:
            self._finish("There's no link on the clipboard.", BAD)

    def _start(self):
        if not self.button.enabled:
            return
        link = core.find_link(self.field.text.get())
        if not link:
            self._finish("That isn't a link. It should start with https://"
                         if self.field.text.get().strip() else "Paste a video link first.", BAD)
            self.field.entry.focus_set()
            return
        self.path, self.cancelled, self.shown, self.peak = None, False, 0.0, 0.0
        try:
            self.download = core.Download(link, self.quality.value)
        except OSError:
            self._finish("Couldn't open the video folder.", BAD)
            return
        self.download.start()
        self._set_working(True, "Starting…")
        self._say("It will be copied when it's ready.", actions=(self.cancel,))
        self.root.after(40, self._tick)

    def _tick(self):
        job = self.download
        if job.done:
            self.download = None
            if self.cancelled:
                self._finish("Cancelled.")
            elif job.path:
                self.path = job.path
                self._copy()
            else:
                self._finish(short_error(job.error), BAD)
            return
        # Video and audio arrive one after the other, each counting to 100. Never step back.
        self.peak = max(self.peak, job.percent / 100)
        if self.cancelled:
            text = "Cancelling…"
        elif self.peak == 0:
            text = "Starting…"
        elif self.peak < 1:
            text = "Downloading %d%%" % (self.peak * 100)
        else:
            text = "Finishing…"
        # Creep a little while waiting for the site, so it is clear something is happening.
        target = max(self.peak, 0.06)
        self.shown += (target - self.shown) * (0.3 if self.peak else 0.015)
        self.button.change(progress=self.shown, text=text)
        self.root.after(40, self._tick)

    def _cancel(self):
        if self.download and not self.cancelled:
            self.cancelled = True
            self.cancel.change(False)
            self._background(self.download.cancel, lambda *_: None)

    def _copy(self):
        path = self.path
        self.shown = 1.0
        self._set_working(True, "Copying…")
        self._say("")
        self._background(lambda: core.copy_file(path), self._copied)

    def _copied(self, worked, _problem):
        if worked:
            self._finish("Copied. Paste it into your chat.", GOOD)
        elif not self.path.exists():
            self.path = None
            self._finish("The video file has been moved or deleted.", BAD)
        elif core.WINDOWS or core.MAC:
            self._finish("Saved, but it couldn't be copied.", BAD)
        else:
            self._finish("Saved, but not copied. Install xclip or wl-clipboard.", BAD)

    def _open_folder(self):
        def opened(_value, problem):
            if problem and self.button.enabled:
                self._finish("Couldn't open the video folder.", BAD)
        self._background(lambda: core.open_folder(core.video_folder()), opened)

    def close(self):
        self.root.withdraw()
        job = self.download
        if job and not job.done:
            try:
                job.cancel()
            except OSError:
                pass  # it ended by itself
            give_up = time.monotonic() + 5
            while not job.done and time.monotonic() < give_up:
                time.sleep(0.05)
        self.root.destroy()


def _prepare_windows():
    """Ask for real pixels instead of a blurry upscale, and for our own taskbar entry."""
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GrabVideo")
    except (AttributeError, OSError):
        pass


def _match_title_bar(root):
    """Windows 11: title bar in the window's own color. Older versions ignore this."""
    import ctypes
    red, green, blue = _rgb(BG)
    color = ctypes.c_int(red | green << 8 | blue << 16)
    try:
        window = ctypes.windll.user32.GetParent(root.winfo_id())
        ctypes.windll.dwmapi.DwmSetWindowAttribute(window, 35, ctypes.byref(color), 4)
    except (AttributeError, OSError):
        pass


def _set_icon(root):
    assets = Path(__file__).with_name("assets")
    try:
        if core.WINDOWS:  # the .ico holds a sharp version of every size
            root.iconbitmap(default=str(assets / "icon.ico"))
        else:  # window icon on Linux, Dock icon on macOS
            root.iconphoto(True, tk.PhotoImage(master=root, file=str(assets / "icon.png")))
    except tk.TclError:
        pass  # carry on with the standard icon


def create():
    """Build the window and return (root, app)."""
    if core.WINDOWS:
        _prepare_windows()
    root = tk.Tk(className="Grab-video")
    root.withdraw()
    root.title("Grab Video")
    root.resizable(False, False)
    _set_icon(root)
    app = App(root)
    root.protocol("WM_DELETE_WINDOW", app.close)
    if core.MAC:
        root.createcommand("tk::mac::Quit", app.close)
    root.update_idletasks()
    if core.WINDOWS:
        _match_title_bar(root)
    if core.WINDOWS or core.MAC:  # elsewhere the screen may span monitors; let the desktop decide
        x = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2
        y = (root.winfo_screenheight() - root.winfo_reqheight()) // 3
        root.geometry("+%d+%d" % (x, y))
    root.deiconify()
    return root, app


def run():
    root, _app = create()
    root.mainloop()
