from __future__ import annotations

import json
import os
import queue
import re
import time
from pathlib import Path


class VoiceAgent:
    def __init__(self, model_path: Path, wake_word: str = "hey turan", enabled: bool = False):
        self.model_path = Path(model_path)
        self.wake_word = wake_word.lower().strip()
        self.enabled = enabled

    def speak(self, text: str):
        if not self.enabled:
            raise RuntimeError("Voice devre dışı.")
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.setProperty("rate", 185)
            engine.say(re.sub(r"[`*_#>|]", " ", text)[:1200])
            engine.runAndWait()
            return
        except Exception:
            pass
        if os.name == "nt":
            # Windows SAPI fallback through comtypes/pywin32-free PowerShell is intentionally not used.
            raise RuntimeError("TTS motoru bulunamadı. pyttsx3 kurulumunu kontrol et.")
        raise RuntimeError("TTS motoru bulunamadı.")

    def listen_once(self, timeout: float = 12.0) -> str:
        if not self.enabled:
            raise RuntimeError("Voice devre dışı.")
        if not self.model_path.exists():
            raise RuntimeError(f"Vosk modeli bulunamadı: {self.model_path}")
        try:
            import sounddevice as sd
            from vosk import Model, KaldiRecognizer
        except Exception as exc:
            raise RuntimeError("sounddevice/vosk bulunamadı.") from exc
        device = sd.default.device[0]
        info = sd.query_devices(device, "input")
        rate = int(info["default_samplerate"])
        model = Model(str(self.model_path))
        rec = KaldiRecognizer(model, rate)
        q = queue.Queue()
        def cb(indata, frames, time_info, status):
            q.put(bytes(indata))
        started = time.monotonic()
        with sd.RawInputStream(device=device, samplerate=rate, blocksize=2048, dtype="int16", channels=1, callback=cb):
            while time.monotonic() - started < timeout:
                try:
                    data = q.get(timeout=0.3)
                except queue.Empty:
                    continue
                if rec.AcceptWaveform(data):
                    try:
                        t = json.loads(rec.Result()).get("text", "").strip()
                    except Exception:
                        t = ""
                    if t:
                        return t
        return ""
