"""Global hotkeys through Win32 RegisterHotKey.

Windows consumes only the complete combo (e.g. Ctrl+Alt+Space) and passes Ctrl and Alt on to
apps untouched. The `keyboard` library's add_hotkey(..., suppress=True) instead held every
Ctrl/Alt press back until the next key, which broke Alt+drag in Maya and other apps.
"""

import ctypes
import logging
import threading
from ctypes import wintypes

log = logging.getLogger("pksay")
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
PM_NOREMOVE = 0x0000
MOD_NOREPEAT = 0x4000
MODS = {"alt": 0x0001, "ctrl": 0x0002, "shift": 0x0004, "windows": 0x0008}

ALIASES = {
    "control": "ctrl",
    "left ctrl": "ctrl",
    "right ctrl": "ctrl",
    "left alt": "alt",
    "right alt": "alt",
    "alt gr": "alt",
    "left shift": "shift",
    "right shift": "shift",
    "win": "windows",
    "left windows": "windows",
    "right windows": "windows",
    "escape": "esc",
    "return": "enter",
}

NAMED_VK = {
    "space": 0x20,
    "enter": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "backspace": 0x08,
    "insert": 0x2D,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "page up": 0x21,
    "page down": 0x22,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "pause": 0x13,
    "scroll lock": 0x91,
    **{f"f{i}": 0x6F + i for i in range(1, 25)},
}


def key_name(name):
    """One name per key, so left/right modifiers match a combo ("ctrl", "alt", "space", ...)."""
    if not name:
        return None
    name = name.strip().lower()
    return ALIASES.get(name, name)


def parse(combo):
    """'ctrl+alt+space' -> (modifier flags, virtual-key code, {'ctrl', 'alt', 'space'})."""
    keys = [key_name(part) for part in combo.split("+") if part.strip()]
    mods, others = 0, []
    for key in keys:
        if key in MODS:
            mods |= MODS[key]
        else:
            others.append(key)
    if len(others) != 1:
        raise ValueError(f"{combo!r}: needs modifiers plus exactly one other key")
    key = others[0]
    if key in NAMED_VK:
        vk = NAMED_VK[key]
    elif len(key) == 1:
        vk = user32.VkKeyScanW(ord(key)) & 0xFF
        if vk == 0xFF:
            raise ValueError(f"{combo!r}: unknown key {key!r}")
    else:
        raise ValueError(f"{combo!r}: unknown key {key!r}")
    return mods, vk, set(keys)


class GlobalHotkeys:
    """Registers combos on a thread with its own message loop (RegisterHotKey binds to the
    registering thread) and calls callback(payload) on that thread when one is pressed."""

    def __init__(self, bindings, callback):
        self.bindings = bindings  # [(combo, payload), ...]
        self.callback = callback
        self.errors = []
        self._ready = threading.Event()
        self._thread_id = None
        self._thread = threading.Thread(target=self._run, name="pksay-hotkeys", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def _run(self):
        self._thread_id = kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_NOREMOVE)  # create the queue
        registered = {}
        for i, (combo, payload) in enumerate(self.bindings, start=1):
            try:
                mods, vk, _ = parse(combo)
            except ValueError as exc:
                self.errors.append(str(exc))
                continue
            if user32.RegisterHotKey(None, i, mods | MOD_NOREPEAT, vk):
                registered[i] = payload
            else:
                self.errors.append(f"{combo} is already used by another app")
        self._ready.set()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam in registered:
                    try:
                        self.callback(registered[msg.wParam])
                    except Exception:
                        log.exception("Hotkey handler failed")
        finally:
            for i in registered:
                user32.UnregisterHotKey(None, i)

    def stop(self):
        if self._thread_id is not None:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(2)
