"""Start with Windows: a pkSay shortcut in the user's Startup folder (the installed exe only)."""

import os
import subprocess
import sys
from pathlib import Path

from pksay import config

STARTUP_LINK = (
    Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/pkSay.lnk"
)
CREATE_NO_WINDOW = 0x08000000


def available():
    return config.FROZEN  # a source run has no exe to point the shortcut at


def enabled():
    return STARTUP_LINK.exists()


def set_enabled(on):
    if not on:
        STARTUP_LINK.unlink(missing_ok=True)
        return
    exe = Path(sys.executable)
    icon = exe.with_name("pksay.ico")
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK);"
        "$s.TargetPath = $env:EXE; $s.WorkingDirectory = $env:DIR;"
        "$s.IconLocation = $env:ICON + ',0'; $s.Description = 'pkSay: offline voice typing';"
        "$s.Save()"
    )
    env = dict(
        os.environ,
        LINK=str(STARTUP_LINK),
        EXE=str(exe),
        DIR=str(exe.parent),
        ICON=str(icon if icon.exists() else exe),
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        env=env,
        check=True,
        creationflags=CREATE_NO_WINDOW,
    )
