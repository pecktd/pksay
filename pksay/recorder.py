import logging
import threading

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
log = logging.getLogger("pksay")


def _host_api():
    """The host API of Windows' default input (MME): it resamples to 16 kHz for us."""
    try:
        return sd.query_devices(kind="input")["hostapi"]
    except Exception:
        return 0


def list_microphones(refresh=False):
    """Names of the input devices, without the duplicates other host APIs add."""
    if refresh:  # pick up devices plugged in after start
        sd._terminate()
        sd._initialize()
    api = _host_api()
    names = []
    for dev in sd.query_devices():
        if dev["max_input_channels"] > 0 and dev["hostapi"] == api and dev["name"] not in names:
            if "Sound Mapper" not in dev["name"]:
                names.append(dev["name"])
    return names


def _device_index(name):
    if not name:
        return None
    api = _host_api()
    for i, dev in enumerate(sd.query_devices()):
        if dev["name"] == name and dev["max_input_channels"] > 0 and dev["hostapi"] == api:
            return i
    log.warning("Microphone %r not found, using the Windows default", name)
    return None


class Recorder:
    """Records a microphone as 16 kHz mono float32, the format Whisper expects."""

    def __init__(self):
        self._chunks = []
        self._lock = threading.Lock()
        self._stream = None
        self.level = 0.0
        self.microphone = None  # device name, None = Windows default

    def _callback(self, indata, frames, time, status):
        mono = indata[:, 0].copy()
        self.level = float(np.sqrt(np.mean(mono**2)))  # for the status window's mic meter
        with self._lock:
            self._chunks.append(mono)

    def start(self):
        self._chunks = []
        self.level = 0.0
        self._stream = sd.InputStream(
            device=_device_index(self.microphone),
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            callback=self._callback,
        )
        self._stream.start()

    def stop(self):
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        self.level = 0.0
        with self._lock:
            if not self._chunks:
                return np.zeros(0, dtype=np.float32)
            return np.concatenate(self._chunks)
