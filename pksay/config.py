import json
import shutil
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
# Built exe: config, log and state live next to pksay.exe. Source: the repo root.
ROOT = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent.parent
BUNDLE = Path(getattr(sys, "_MEIPASS", ROOT))  # read-only files shipped with the build
CONFIG_PATH = ROOT / "config.json"
STATE_PATH = ROOT / "state.json"  # things pkSay remembers itself: window position, microphone

DEFAULTS = {
    "model": "large-v3",
    "device": "cuda",
    "compute_type": "float16",
    "hotkey_english": "ctrl+alt+space",
    "hotkey_thai_to_english": "ctrl+alt+t",
    "mode": "hold",
    "vocabulary": "",
    "replacements": {},
    "add_trailing_space": True,
    "sounds": True,
    "show_status_window": True,
}


def load_state():
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(key, value):
    state = load_state()
    state[key] = value
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def load():
    default_config = BUNDLE / "config.json"
    if not CONFIG_PATH.exists() and default_config.exists() and default_config != CONFIG_PATH:
        shutil.copy(default_config, CONFIG_PATH)  # first run of a fresh install
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    return cfg
