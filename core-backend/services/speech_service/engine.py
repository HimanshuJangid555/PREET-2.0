"""Offline Speech Engine Capability Probe & Lightweight Low-End Audio Noise Gate."""

from __future__ import annotations

import array
import io
import math
import platform
import shutil
import wave
from pathlib import Path
from typing import Any, Dict, List


class SpeechEngineService:
    """Reports locally available offline STT/TTS engines and selects an optimal profile for low-end or high-end hosts."""

    def __init__(self, models_dir: Path | None = None) -> None:
        self.models_dir = models_dir or (Path(__file__).resolve().parents[2] / "storage" / "models")

    def detect_engines(self, total_ram_gb: float = 8.0) -> Dict[str, Any]:
        sys_name = platform.system()
        stt_engines: List[Dict[str, Any]] = []
        tts_engines: List[Dict[str, Any]] = []

        if sys_name == "Darwin":
            stt_engines.append({"name": "macOS On-Device SFSpeechRecognizer", "offline": True, "low_end_safe": True, "status": "active"})
            tts_engines.append({"name": "macOS AVSpeechSynthesizer Neural", "offline": True, "low_end_safe": True, "status": "active"})
        elif sys_name == "Windows":
            stt_engines.append({"name": "Windows System.Speech", "offline": True, "low_end_safe": True, "status": "ready"})
            tts_engines.append({"name": "Windows SAPI5 Neural", "offline": True, "low_end_safe": True, "status": "ready"})
        else:
            if shutil.which("espeak-ng") or shutil.which("espeak"):
                tts_engines.append({"name": "eSpeak-NG", "offline": True, "low_end_safe": True, "status": "installed"})

        # Check optional installed lightweight local STT backends without downloading models
        for pkg, desc, low_safe in (
            ("vosk", "Vosk Streaming Offline STT (~50MB small model)", True),
            ("faster_whisper", "Faster-Whisper CTranslate2 Offline STT", total_ram_gb >= 6.0),
            ("whisper", "OpenAI Whisper Offline", total_ram_gb >= 8.0),
        ):
            try:
                __import__(pkg)
                stt_engines.append({"name": pkg, "description": desc, "offline": True, "low_end_safe": low_safe, "status": "installed"})
            except ImportError:
                pass

        for bin_name, desc in (("whisper-cli", "whisper.cpp CLI"), ("piper", "Piper Offline Neural TTS")):
            if shutil.which(bin_name):
                target = tts_engines if bin_name == "piper" else stt_engines
                target.append({"name": bin_name, "description": desc, "offline": True, "low_end_safe": True, "status": "installed"})

        low_end = total_ram_gb > 0 and total_ram_gb <= 4.5
        return {
            "low_end_optimized": low_end,
            "recommended_mode": "lightweight_fast" if low_end else "full_neural_adaptive",
            "noise_cancellation": "active_highpass_rms_gate",
            "stt_engines": stt_engines,
            "tts_engines": tts_engines,
            "installed_gguf_or_vosk_models": self._scan_local_models(),
        }

    def _scan_local_models(self) -> List[str]:
        if not self.models_dir.exists():
            return []
        found: List[str] = []
        for p in self.models_dir.iterdir():
            if p.suffix.lower() in {".gguf", ".bin", ".onnx"} or p.is_dir():
                found.append(p.name)
        return sorted(found)

    @staticmethod
    def analyze_and_clean_wav_bytes(wav_bytes: bytes, gate_ratio: float = 1.6) -> Dict[str, Any]:
        """Pure-stdlib 16-bit PCM high-pass DC filter + adaptive soft noise gate for low-end mics."""
        buf = io.BytesIO(wav_bytes)
        with wave.open(buf, "rb") as wf:
            n_ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
        if sw != 2 or not frames:
            return {"sample_rate": sr, "channels": n_ch, "rms": 0.0, "cleaned_bytes": wav_bytes}

        samples = array.array("h")
        samples.frombytes(frames)
        # First pass: estimate RMS noise floor from quietest 20% slices & strip DC offset
        mean_val = sum(samples) / max(1, len(samples))
        centered = [s - mean_val for s in samples]
        win = max(64, sr // 25)
        energies = []
        for i in range(0, len(centered), win):
            chunk = centered[i : i + win]
            if chunk:
                energies.append(math.sqrt(sum(x * x for x in chunk) / len(chunk)))
        sorted_e = sorted(energies) if energies else [0.0]
        floor = sorted_e[max(0, len(sorted_e) // 5)]
        thresh = max(140.0, floor * gate_ratio)

        cleaned = array.array("h")
        prev_x = 0.0
        prev_y = 0.0
        for i, x in enumerate(centered):
            # High-pass pre-emphasis (cuts 50/60Hz hum & fan rumble)
            hp = 0.94 * (prev_y + x - prev_x)
            prev_x = x
            prev_y = hp
            e_idx = min(len(energies) - 1, i // win) if energies else 0
            gain = 1.0 if (energies and energies[e_idx] >= thresh) else 0.25
            val = max(-32767, min(32767, int(hp * gain)))
            cleaned.append(val)

        overall_rms = round(math.sqrt(sum(s * s for s in centered) / max(1, len(centered))), 2)
        out_buf = io.BytesIO()
        with wave.open(out_buf, "wb") as out_wf:
            out_wf.setnchannels(n_ch)
            out_wf.setsampwidth(2)
            out_wf.setframerate(sr)
            out_wf.writeframes(cleaned.tobytes())
        return {
            "sample_rate": sr,
            "channels": n_ch,
            "rms": overall_rms,
            "noise_floor": round(floor, 2),
            "cleaned_bytes": out_buf.getvalue(),
        }
