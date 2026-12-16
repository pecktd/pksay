import logging
import os
import re
import sys
from pathlib import Path

log = logging.getLogger("pksay")


def _add_cuda_dll_dirs():
    """Make the pip-installed cuBLAS / cuDNN DLLs visible to CTranslate2."""
    if getattr(sys, "frozen", False):
        site = Path(sys._MEIPASS) / "nvidia"  # bundled by build.bat
    else:
        site = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    for sub in ("cublas", "cudnn", "cuda_runtime"):
        bin_dir = site / sub / "bin"
        if bin_dir.is_dir():
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


_add_cuda_dll_dirs()
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from faster_whisper import WhisperModel  # noqa: E402
from faster_whisper.utils import download_model  # noqa: E402


def _model_path(name):
    """Local folder of the model: never touches the network once it has been downloaded."""
    if os.path.isdir(name):
        return name
    try:
        return download_model(name, local_files_only=True)
    except Exception:
        log.info("Model %s not downloaded yet, downloading (one time only)...", name)
        return download_model(name)


def _load(name, device, compute_type):
    return WhisperModel(_model_path(name), device=device, compute_type=compute_type)


class Transcriber:
    def __init__(self, cfg):
        self.cfg = cfg
        try:
            self.model = _load(cfg["model"], cfg["device"], cfg["compute_type"])
            self.device = cfg["device"]
        except Exception as exc:
            log.warning("GPU load failed (%s), falling back to CPU", exc)
            self.model = _load(cfg["model"], "cpu", "int8")
            self.device = "cpu"
        log.info("Loaded %s on %s", cfg["model"], self.device)

    def transcribe(self, audio, thai_to_english=False):
        if thai_to_english:
            kwargs = dict(language="th", task="translate")
        else:
            kwargs = dict(language="en", task="transcribe")
        segments, _ = self.model.transcribe(
            audio,
            beam_size=5,
            vad_filter=True,
            initial_prompt=self.cfg["vocabulary"] or None,
            condition_on_previous_text=False,
            **kwargs,
        )
        text = " ".join(seg.text.strip() for seg in segments).strip()
        return self._apply_replacements(text)

    def _apply_replacements(self, text):
        for wrong, right in self.cfg["replacements"].items():
            text = re.sub(rf"\b{re.escape(wrong)}\b", right, text, flags=re.IGNORECASE)
        return text
