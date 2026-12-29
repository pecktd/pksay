"""Small always-on-top status window: shows ready / listening / typing, the mic level and the
last typed text. It never takes keyboard focus, so typing still goes to your own window."""

import ctypes
import time
import tkinter as tk

from pksay import config
from pksay.recorder import list_microphones

BG = "#1e1e1e"
FG = "#f0f0f0"
DIM = "#9a9a9a"
BUTTON = "#3a3a3a"
WARN = "#e6961e"
DOT = {"loading": "#808080", "idle": "#2ea043", "recording": "#dc3232", "busy": "#e6961e"}
WIDTH = 280
LAST_TEXT_SECONDS = 5

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2


def _load_pos():
    try:
        pos = config.load_state()["overlay_pos"]
        return int(pos[0]), int(pos[1])
    except Exception:
        return None


def _save_pos(x, y):
    config.save_state("overlay_pos", [x, y])


class Overlay:
    def __init__(self, app):
        self.app = app
        self.quitting = False
        try:  # use real screen pixels so position and size are right on scaled (150%) displays
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        root = self.root = tk.Tk()
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.92)
        root.configure(bg=BG)
        scale = root.winfo_fpixels("1i") / 96.0

        def px(n):
            return max(1, round(n * scale))

        self.width = px(WIDTH)
        self.meter_w = self.width - px(24)

        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=px(12), pady=(px(8), px(2)))
        d = px(12)
        self.dot = tk.Canvas(top, width=d, height=d, bg=BG, highlightthickness=0)
        self.dot_id = self.dot.create_oval(1, 1, d - 1, d - 1, fill=DOT["loading"], outline="")
        self.dot.pack(side="left")
        tk.Label(top, text="pkSay", bg=BG, fg=FG, font=("Segoe UI Semibold", 10)).pack(
            side="left", padx=(px(6), 0)
        )
        # Packed before the status text, so a long status can't push it out of the window.
        self.copy_button = tk.Label(
            top, text="Copy ▾", bg=BUTTON, fg=FG, font=("Segoe UI", 9), padx=px(6), cursor="hand2"
        )
        self.copy_button.pack(side="right")
        self.status = tk.Label(top, text="", bg=BG, fg=FG, font=("Segoe UI", 10))
        self.status.pack(side="left", padx=(px(6), 0))

        self.detail = tk.Label(
            root, text="", bg=BG, fg=DIM, font=("Segoe UI", 9), anchor="w", justify="left"
        )
        self.detail.pack(fill="x", padx=px(12))
        self.meter = tk.Canvas(
            root, width=self.meter_w, height=px(4), bg="#333333", highlightthickness=0
        )
        self.meter_id = self.meter.create_rectangle(0, 0, 0, px(4), fill=DOT["recording"], width=0)
        self.meter.pack(padx=px(12), pady=(px(4), px(9)))

        self.menu = tk.Menu(root, tearoff=False)
        self.mic_menu = tk.Menu(self.menu, tearoff=False)
        self.mic_choice = tk.StringVar(root)
        self.menu.add_cascade(label="Microphone", menu=self.mic_menu)
        self.menu.add_separator()
        self.menu.add_command(label="Open config", command=app.open_config)
        self.menu.add_command(label="Reload config", command=app.reload_config)
        self.menu.add_command(label="Hide this window", command=self.hide)
        self.menu.add_separator()
        self.menu.add_command(label="Quit pkSay", command=app.quit)

        self.copy_menu = tk.Menu(root, tearoff=False)

        for widget in (root, top, *top.winfo_children(), self.detail, self.meter):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<ButtonRelease-1>", self._drag_end)
            widget.bind("<Button-3>", self._show_menu)

        # The button opens its list instead of dragging the window.
        self.copy_button.bind("<ButtonPress-1>", self._show_copy_menu)
        self.copy_button.bind("<B1-Motion>", lambda _event: "break")
        self.copy_button.bind("<ButtonRelease-1>", lambda _event: "break")

        root.update_idletasks()
        height = root.winfo_reqheight()
        pos = _load_pos()
        if pos is None:
            pos = (
                root.winfo_screenwidth() - self.width - px(24),
                root.winfo_screenheight() - height - px(72),
            )
        root.geometry(f"{self.width}x{height}+{pos[0]}+{pos[1]}")
        root.deiconify()
        root.update_idletasks()
        self._style_native_window()
        self.visible = True
        self._tick()

    # ---- window behaviour ----------------------------------------------------------------

    def _style_native_window(self):
        try:
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(
                hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            )
            pref = ctypes.c_int(DWMWCP_ROUND)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(pref), ctypes.sizeof(pref)
            )
        except Exception:
            pass

    def _drag_start(self, event):
        self._drag = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _drag_move(self, event):
        dx, dy = self._drag
        self.root.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def _drag_end(self, _event):
        _save_pos(self.root.winfo_x(), self.root.winfo_y())

    def _show_menu(self, event):
        self._fill_mic_menu()
        self.menu.tk_popup(event.x_root, event.y_root)

    def _show_copy_menu(self, _event):
        """The last messages, newest first: click one to copy it."""
        self.copy_menu.delete(0, "end")
        for text in reversed(self.app.messages):
            self.copy_menu.add_command(
                label=_shorten(text, 70), command=lambda t=text: self.app.copy_message(t)
            )
        if not self.app.messages:
            self.copy_menu.add_command(label="No messages yet", state="disabled")
        button = self.copy_button
        self.copy_menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
        return "break"  # or the window's own drag binding runs too

    def _fill_mic_menu(self):
        self.mic_menu.delete(0, "end")
        current = self.app.recorder.microphone or ""
        self.mic_choice.set(current)
        names = self.app.microphones()
        for label, value in [("Windows default", "")] + [(n, n) for n in names]:
            self.mic_menu.add_radiobutton(
                label=label,
                value=value,
                variable=self.mic_choice,
                command=lambda v=value: self.app.set_microphone(v or None),
            )

    def hide(self):
        self.visible = False
        self.root.withdraw()

    def show(self):
        self.visible = True
        self.root.deiconify()
        self.root.attributes("-topmost", True)

    def toggle(self):
        self.want_toggle = True

    # ---- refresh -------------------------------------------------------------------------

    def _tick(self):
        if self.quitting:
            self.root.destroy()
            return
        if getattr(self, "want_toggle", False):
            self.want_toggle = False
            self.hide() if self.visible else self.show()

        app = self.app
        state = app.state
        detail_color = DIM
        self.dot.itemconfigure(self.dot_id, fill=DOT[state])
        level = 0.0
        if state == "loading":
            status, detail = "loading model...", "first start takes a few seconds"
        elif state == "recording":
            status = "listening  (Thai→EN)" if app.thai else "listening"
            detail = (
                "tap the hotkey again when you finish"
                if app.latched
                else "let go of the keys when you finish"
            )
            level = min(1.0, (app.recorder.level / 0.1) ** 0.5)
        elif state == "busy":
            status, detail = "typing...", ""
        else:
            status = "ready"
            if app.notice and time.time() - app.notice_time < LAST_TEXT_SECONDS:
                detail = "⚠ " + app.notice
                detail_color = WARN
            elif app.last_text and time.time() - app.last_text_time < LAST_TEXT_SECONDS:
                detail = "“" + _shorten(app.last_text, 44) + "”"
            else:
                detail = (
                    f"{_pretty(app.cfg['hotkey_english'])} English   ·   "
                    f"{_pretty(app.cfg['hotkey_thai_to_english'])} Thai→EN"
                )
        self.status.configure(text=status)
        self.detail.configure(text=detail, fg=detail_color)
        self.meter.coords(
            self.meter_id, 0, 0, int(level * self.meter_w), self.meter.winfo_reqheight()
        )
        self.root.after(60, self._tick)

    def run(self):
        self.root.mainloop()


def _shorten(text, n):
    return text if len(text) <= n else text[: n - 1] + "…"


def _pretty(combo):
    return "+".join(part.strip().capitalize() for part in combo.split("+"))
