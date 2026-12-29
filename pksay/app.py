import ctypes
import logging
import os
import sys
import threading
import time
import winsound
from collections import deque

import keyboard
import pystray
from PIL import Image, ImageDraw

from pksay import autostart, config
from pksay.clipboard import copy_text
from pksay.hotkeys import GlobalHotkeys, key_name
from pksay.hotkeys import parse as parse_hotkey
from pksay.overlay import Overlay
from pksay.recorder import SAMPLE_RATE, Recorder, list_microphones
from pksay.typer import type_text

log = logging.getLogger("pksay")

COLORS = {
    "loading": (128, 128, 128),
    "idle": (46, 160, 67),
    "recording": (220, 50, 50),
    "busy": (230, 150, 30),
}
TOOLTIPS = {
    "loading": "pkSay: loading model...",
    "idle": "pkSay: ready",
    "recording": "pkSay: listening...",
    "busy": "pkSay: typing...",
}
MIN_SECONDS = 0.3
MAX_SECONDS = 120
SILENT_PEAK = 0.002  # a muted mic gives ~0.0002; quiet speech is well above 0.01
KEEP_MESSAGES = 10  # how many the Copy button lists
TAP_SECONDS = 0.5  # released sooner than this = a tap: listen until the next tap

# Virtual-key codes of the modifiers, read from Windows itself: keyboard.is_pressed() can
# report a suppressed key as held forever.
MODIFIERS = {"ctrl": [0x11], "alt": [0x12], "shift": [0x10], "windows": [0x5B, 0x5C]}


def _key_down(name):
    return any(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000 for vk in MODIFIERS[name])


_APP_ICON = None


def _make_icon(color):
    """The pkSay icon with a status dot (grey/green/red/orange) in the bottom-right corner."""
    global _APP_ICON
    if _APP_ICON is None:
        path = config.BUNDLE / "assets" / "pksay_tray.png"  # mic only: reads at tray size
        if not path.exists():
            path = config.BUNDLE / "assets" / "pksay.png"
        _APP_ICON = (
            Image.open(path).convert("RGBA").resize((64, 64), Image.LANCZOS)
            if path.exists()
            else Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        )
    img = _APP_ICON.copy()
    draw = ImageDraw.Draw(img)
    draw.ellipse((38, 38, 63, 63), fill=(10, 13, 24, 255))
    draw.ellipse((42, 42, 59, 59), fill=color)
    return img


ERROR_ALREADY_EXISTS = 183


def _already_running():
    """Named mutex: a second pkSay would answer the same hotkeys and type everything twice."""
    global _MUTEX
    _MUTEX = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\pkSay.single_instance")
    return ctypes.windll.kernel32.GetLastError() == ERROR_ALREADY_EXISTS


class App:
    def __init__(self):
        self.cfg = config.load()
        self.recorder = Recorder()
        self.recorder.microphone = config.load_state().get("microphone")
        self.transcriber = None
        self.state = "loading"
        self.thai = False
        self.key_hook = None
        self.hotkeys = None  # GlobalHotkeys
        self.trigger_keys = None  # keys of the combo being held (hold mode)
        self.latched = False  # True = listening until the hotkey is pressed again
        self.released = threading.Event()
        self.messages = deque(maxlen=KEEP_MESSAGES)  # what was dictated, oldest first
        self.last_text = ""
        self.last_text_time = 0.0
        self.notice = ""
        self.notice_time = 0.0
        self.overlay = None
        self.lock = threading.Lock()
        self.icon = pystray.Icon(
            "pksay",
            _make_icon(COLORS["loading"]),
            TOOLTIPS["loading"],
            menu=pystray.Menu(
                pystray.MenuItem(lambda _: self._hotkey_label(), None, enabled=False),
                pystray.MenuItem("Show/hide status window", self._toggle_overlay, default=True),
                pystray.MenuItem("Microphone", pystray.Menu(self._tray_mic_items)),
                pystray.MenuItem("Open config", self.open_config),
                pystray.MenuItem("Reload config", self.reload_config),
                pystray.MenuItem(
                    "Start with Windows",
                    self._toggle_autostart,
                    checked=lambda _: autostart.enabled(),
                    visible=autostart.available(),
                ),
                pystray.MenuItem("Quit", self.quit),
            ),
        )

    def _toggle_autostart(self, *_):
        try:
            autostart.set_enabled(not autostart.enabled())
            log.info("Start with Windows: %s", "on" if autostart.enabled() else "off")
        except Exception:
            log.exception("Could not change Start with Windows")
            self._beep(300, 200)
        self.icon.update_menu()

    # ---- state / feedback ----------------------------------------------------------------

    def _hotkey_label(self):
        return (
            f"English: {self.cfg['hotkey_english']}   "
            f"Thai→English: {self.cfg['hotkey_thai_to_english']}   ({self.cfg['mode']})"
        )

    def _set_state(self, state):
        self.state = state
        self.icon.icon = _make_icon(COLORS[state])
        self.icon.title = TOOLTIPS[state]

    def _beep(self, freq, ms=70):
        if self.cfg["sounds"]:
            threading.Thread(target=winsound.Beep, args=(freq, ms), daemon=True).start()

    # ---- hotkeys -------------------------------------------------------------------------

    # Hotkeys go through Win32 RegisterHotKey (pksay.hotkeys): Windows consumes only the full
    # combo. keyboard.add_hotkey(..., suppress=True) used to hold Ctrl/Alt back from every app
    # until the next key, which broke Alt+drag in Maya. The keyboard hook below blocks nothing;
    # it only watches for the combo being let go in hold mode.

    def _register_hotkeys(self):
        if self.hotkeys is not None:
            self.hotkeys.stop()
        bindings = [
            (self.cfg["hotkey_english"], (self.cfg["hotkey_english"], False)),
            (self.cfg["hotkey_thai_to_english"], (self.cfg["hotkey_thai_to_english"], True)),
        ]
        self.hotkeys = GlobalHotkeys(bindings, lambda payload: self._on_hotkey(*payload))
        for error in self.hotkeys.errors:
            log.error("Hotkey not registered: %s", error)
            self._notify(error)
            self._beep(300, 200)
        if self.key_hook is None:
            self.key_hook = keyboard.hook(self._on_key_event)

    def _on_key_event(self, event):
        if event.event_type != keyboard.KEY_UP or not self.trigger_keys:
            return
        if key_name(event.name) in self.trigger_keys:
            self.released.set()

    def _on_hotkey(self, combo, thai):
        try:
            self._handle_hotkey(combo, thai)
        except Exception:
            log.exception("Hotkey %s failed", combo)
            self._beep(300, 200)
            with self.lock:
                self._set_state("idle")

    def _handle_hotkey(self, combo, thai):
        with self.lock:
            if self.state == "idle":
                log.info("Hotkey %s: listening", combo)
                self.latched = self.cfg["mode"] != "hold"
                self._start_recording(thai)
                if not self.latched:
                    self.released.clear()
                    # Hold: stop when any key of the combo is let go.
                    self.trigger_keys = parse_hotkey(combo)[2]
                    threading.Thread(target=self._wait_release, daemon=True).start()
            elif self.state == "recording" and self.latched:
                # Second tap: stop. (Key auto-repeat while holding never gets here.)
                log.info("Hotkey %s: tapped again, stopping", combo)
                self._set_state("busy")
                threading.Thread(target=self._finish, daemon=True).start()

    def _start_recording(self, thai):
        self.thai = thai
        self.recorder.start()
        self._set_state("recording")
        self._beep(880)

    def _wait_release(self):
        start = time.time()
        mods = [k for k in self.trigger_keys if k in MODIFIERS]
        while not self.released.wait(timeout=0.05):
            # Backup for a release the hook didn't report (or one before the hook was armed).
            if mods and not all(_key_down(m) for m in mods):
                break
            if time.time() - start > MAX_SECONDS:
                log.info("Stopped after %d s: key release not seen", MAX_SECONDS)
                break
        held = time.time() - start
        self.trigger_keys = None
        with self.lock:
            if held < TAP_SECONDS and self.state == "recording":
                # A quick tap instead of a hold: keep listening until the hotkey is tapped again.
                log.info("Hotkey tapped (%.2fs): listening until tapped again", held)
                self.latched = True
                return
            log.info("Hotkey released after %.2fs", held)
            self._set_state("busy")
        self._finish()

    def _notify(self, message):
        """A warning shown in the status window for a few seconds."""
        self.notice = message
        self.notice_time = time.time()

    def _finish(self):
        try:
            audio = self.recorder.stop()
            self._beep(600)
            log.info("Stopped listening: %.2fs of audio", len(audio) / SAMPLE_RATE)
            if len(audio) < MIN_SECONDS * SAMPLE_RATE:
                self._notify("too short: hold the keys while you talk")
                return
            peak = float(abs(audio).max())
            if peak < SILENT_PEAK:
                log.info("Microphone is silent (peak %.4f)", peak)
                self._notify("no sound: is the mic muted?")
                self._beep(300, 200)
                return
            t0 = time.time()
            text = self.transcriber.transcribe(audio, thai_to_english=self.thai)
            log.info("%.2fs audio -> %.2fs: %r", len(audio) / SAMPLE_RATE, time.time() - t0, text)
            if not text:
                self._notify("no words heard, try again")
                return
            self.messages.append(text)  # before typing, so it is kept whatever happens
            # Wait for the user to let go of Ctrl/Alt so typed letters aren't read as shortcuts.
            deadline = time.time() + 3
            while any(_key_down(m) for m in MODIFIERS) and time.time() < deadline:
                time.sleep(0.02)
            if self.cfg["add_trailing_space"]:
                text += " "
            type_text(text)
            self.last_text = text.strip()
            self.last_text_time = time.time()
        except Exception:
            log.exception("Transcription failed")
            self._beep(300, 200)
        finally:
            with self.lock:
                self._set_state("idle")

    # ---- menu ----------------------------------------------------------------------------

    # The status window's menu calls these on the Tk thread. A Windows call that handles window
    # messages there lets Tk's timer run in the middle of it, and Python aborts the whole app
    # ("Open config" did). So they run on their own thread.

    def _in_background(self, action):
        def run():
            try:
                action()
            except Exception:
                log.exception("Menu action failed")
                self._beep(300, 200)

        threading.Thread(target=run, daemon=True).start()

    def copy_message(self, text):
        self._in_background(lambda: self._copy_message(text))

    def _copy_message(self, text):
        try:
            copy_text(text)
            self._notify("copied: press Ctrl+V to paste")
        except OSError:
            log.exception("Could not copy to the clipboard")
            self._notify("copy failed: clipboard is in use")
            self._beep(300, 200)

    def microphones(self):
        """Input device names, re-scanned so newly plugged-in mics show up."""
        try:
            return list_microphones(refresh=self.state != "recording")
        except Exception:
            log.exception("Could not list microphones")
            return []

    def set_microphone(self, name):
        self.recorder.microphone = name
        config.save_state("microphone", name)
        log.info("Microphone: %s", name or "Windows default")
        self.icon.update_menu()

    def _tray_mic_items(self):
        def item(label, value):
            return pystray.MenuItem(
                label,
                lambda *_: self.set_microphone(value),
                checked=lambda _: self.recorder.microphone == value,
                radio=True,
            )

        return [item("Windows default", None)] + [item(n, n) for n in self.microphones()]

    def open_config(self, *_):
        self._in_background(lambda: os.startfile(config.CONFIG_PATH))

    def reload_config(self, *_):
        try:
            self._do_reload_config()
        except Exception:
            log.exception("Could not reload config.json")
            self._beep(300, 200)

    def _do_reload_config(self):
        new = config.load()
        if (new["model"], new["device"], new["compute_type"]) != (
            self.cfg["model"],
            self.cfg["device"],
            self.cfg["compute_type"],
        ):
            log.info("Model settings changed: restart pkSay to load the new model")
        self.cfg.update(
            {k: v for k, v in new.items() if k not in ("model", "device", "compute_type")}
        )
        self._register_hotkeys()
        self.icon.update_menu()
        log.info("Config reloaded")

    def quit(self, *_):
        if self.hotkeys is not None:
            self.hotkeys.stop()
            self.hotkeys = None
        if self.key_hook is not None:
            keyboard.unhook(self.key_hook)
            self.key_hook = None
        self.icon.stop()
        if self.overlay is not None:
            self.overlay.quitting = True  # the window closes itself on its own thread

    def _toggle_overlay(self, *_):
        if self.overlay is not None:
            self.overlay.toggle()

    # ---- startup -------------------------------------------------------------------------

    def _load_model(self, icon):
        icon.visible = True
        from pksay.transcriber import Transcriber

        try:
            self.transcriber = Transcriber(self.cfg)
            self._register_hotkeys()
        except Exception:
            log.exception("pkSay could not start")
            self.quit()
            return
        self._set_state("idle")
        self._beep(1000, 50)
        log.info("Ready. %s", self._hotkey_label())

    def run(self):
        # The tray icon runs on its own thread so the status window can own the main thread.
        self.icon.run_detached(setup=self._load_model)
        self.overlay = Overlay(self)
        if not self.cfg["show_status_window"]:
            self.overlay.hide()
        self.overlay.run()
        self.icon.stop()


def main():
    handlers = [logging.FileHandler(config.ROOT / "pksay.log", encoding="utf-8")]
    if sys.stderr is not None:  # None under pythonw (no console)
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers
    )
    if _already_running():
        log.info("pkSay is already running: not starting a second copy")
        ctypes.windll.user32.MessageBoxW(
            None, "pkSay is already running.\nLook for the pkSay status window.", "pkSay", 0x40
        )
        return
    App().run()
