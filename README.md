# pkSay

<img src="assets/pksay.png" alt="pkSay icon" width="96" align="right">

Offline push-to-talk voice typing for Windows, made for people with a strong non-native accent.
Windows voice typing (`Win+H`) struggles with a Thai accent; pkSay uses OpenAI's Whisper
(large-v3, through `faster-whisper`) on your GPU instead, and types the text into whatever window
has focus. Everything runs locally: once the model has downloaded, nothing leaves the PC.

## Use

| Hotkey | Result |
| --- | --- |
| `Ctrl+Alt+Space` | speak English → English text |
| `Ctrl+Alt+T` | speak Thai → English text (Whisper translates as it transcribes) |

- **Hold** the hotkey while you talk and let go: the text is typed about a second later.
- **Tap** the hotkey to keep listening, and tap it again when you finish.

If the text went to the wrong window (another app came to the front, say), click **Copy** in the
status window: it lists your last 10 messages, and clicking one copies it to the clipboard.

A small status window shows **ready** (green), **listening** (red, with a mic level bar),
**typing** (orange), and the last text it typed. It never takes focus, so it doesn't get in the
way of your typing. It warns you when the mic is silent (muted?) or no words were heard. Drag it
anywhere; right-click it, or the tray icon, for:

- **Microphone**: pick the input device (remembered).
- **Open config** / **Reload config**.
- **Start with Windows** (tray menu, installed build).

## Config (`config.json`)

- `vocabulary`: words Whisper should spell your way (names, technical terms).
- `replacements`: `"heard": "wanted"` fixes for words it keeps getting wrong.
- `mode`: `"hold"` (hold or tap, as above) or `"toggle"` (always press to start, press to stop).
- `hotkey_english`, `hotkey_thai_to_english`: any `keyboard`-library combo, e.g. `"ctrl+shift+space"`.
- `model`: `large-v3` (best), `medium`, `small` (faster, less accurate).
- `device` / `compute_type`: `cuda` / `float16` on an NVIDIA GPU; `cpu` / `int8` without one.
- `sounds`, `show_status_window`, `add_trailing_space`.

Reload config applies changes without a restart, except the model settings.

## Running from source

You need Windows and Python 3.12. An NVIDIA GPU is strongly recommended (a sentence takes
about a second on an RTX 5060 Ti); without one pkSay falls back to the CPU, which is much slower
with `large-v3` (try `small`).

```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
pksay.bat
```

The first start downloads the Whisper model (about 3 GB) into the Hugging Face cache; after
that pkSay works offline. `pksay_debug.bat` runs it with a console showing the log (also written
to `pksay.log`).

## Build and install

`.venv\Scripts\pip install pyinstaller`, then `build.bat` builds `dist\pksay` (about 2.2 GB,
mostly the CUDA DLLs). `install.bat` copies it to `C:\Tools\pksay` (keeping the installed
`config.json` / `state.json`), puts a **pkSay** shortcut on the desktop and, on the first
install, makes pkSay start with Windows.

The icon comes from `assets\pksay_source.png`; `tools_make_icon.py` builds the `.ico` and cuts
out just the microphone for the tray icon.

## Licence

pkSay is MIT licensed. A standalone build bundles third-party components (CTranslate2,
faster-whisper, ONNX Runtime, NVIDIA CUDA libraries, pystray, Python and others); see
`THIRD_PARTY_NOTICES.txt`.
