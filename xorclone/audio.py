"""Synthesised sound effects."""

from __future__ import annotations

import math
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

from PySide6.QtCore import QIODevice

from .storage import default_cache_dir

SR = 44100
CACHE_TAG = "v3"

VOLUMES = {
    "move": 0.02,
    "blocked": 0.08,
    "swap": 0.42,
    "collect": 0.48,
    "map": 0.48,
    "explode": 0.58,
    "death": 0.50,
    "toggle": 0.42,
    "teleport": 0.46,
    "win": 0.52,
    "fail": 0.46,
    "click": 0.32,
    "slide": 0.04,
    "impact": 0.05,
    "sizzle": 0.02,
    "undo": 0.32,
    "menu_click": 0.32,
}

A4 = 440.0

def _hz(semitones_from_a4: float) -> float:
    return A4 * (2.0 ** (semitones_from_a4 / 12.0))

A3n, F3n = (_hz(x) for x in (-12, -16))
C4, D4, E4, F4, G4, A4n, B4 = (_hz(x) for x in (-9, -7, -5, -4, -2, 0, 2))
C5, D5, E5, F5, G5, A5, B5 = (_hz(x) for x in (3, 5, 7, 8, 10, 12, 14))
C6, E6, G6, A6, C7 = (_hz(x) for x in (15, 19, 22, 24, 27))

def _note(freq: float, dur: float, kind: str = "sine", vol: float = 0.4,
          attack: float = 0.004, release: float | None = None,
          glide_to: float | None = None, decay: float = 0.0) -> np.ndarray:
    n = max(1, int(SR * dur))
    tt = np.arange(n, dtype=np.float64) / SR
    if glide_to is not None:
        f = freq * (glide_to / freq) ** (tt / max(dur, 1e-6))
        phase = 2.0 * math.pi * np.cumsum(f) / SR
    else:
        phase = 2.0 * math.pi * freq * tt
    if kind == "sine":
        y = np.sin(phase)
    elif kind == "bell":
        y = (np.sin(phase) + 0.38 * np.sin(2.01 * phase) * np.exp(-tt * 5.5)
             + 0.16 * np.sin(3.02 * phase) * np.exp(-tt * 9.0))
    elif kind == "square":
        y = np.tanh(3.2 * np.sin(phase)) * 0.72
    elif kind == "tri":
        y = (2.0 / math.pi) * np.arcsin(np.sin(phase))
    elif kind == "saw":
        y = 2.0 * ((phase / (2.0 * math.pi)) % 1.0) - 1.0
    elif kind == "warm":
        y = 0.65 * np.sin(phase) + 0.25 * np.sin(2 * phase) + 0.10 * np.sin(3 * phase)
    else:
        y = np.sin(phase)
    if decay > 0.0:
        y = y * np.exp(-tt * decay)
    env = np.ones(n)
    na = max(1, min(n, int(attack * SR)))
    env[:na] = np.linspace(0.0, 1.0, na, endpoint=False)
    rel = release if release is not None else min(0.06, dur * 0.5)
    nr = max(1, min(n, int(rel * SR)))
    env[-nr:] *= np.linspace(1.0, 0.0, nr)
    return y * env * vol

def _noise(dur: float, vol: float = 0.5, cut_start: float = 0.6,
           cut_end: float = 0.03, decay: float = 8.0, seed: int = 1,
           attack: float = 0.002) -> np.ndarray:
    n = max(1, int(SR * dur))
    rng = np.random.default_rng(seed)
    x = rng.uniform(-1.0, 1.0, n)
    coefs = np.linspace(cut_start, cut_end, n)
    y = np.empty(n, dtype=np.float64)
    prev = 0.0
    for i in range(n):
        prev += coefs[i] * (x[i] - prev)
        y[i] = prev
    tt = np.arange(n, dtype=np.float64) / SR
    env = np.exp(-tt * decay)
    na = max(1, min(n, int(attack * SR)))
    env[:na] *= np.linspace(0.0, 1.0, na)
    nr = max(1, min(n, int(0.012 * SR)))
    env[-nr:] *= np.linspace(1.0, 0.0, nr)
    scale = max(1e-6, float(np.max(np.abs(y))))
    return (y / scale) * env * vol

def _mix(dur: float, parts: list[tuple[float, np.ndarray]]) -> np.ndarray:
    buf = np.zeros(max(1, int(SR * dur)), dtype=np.float64)
    for start, samples in parts:
        i = int(start * SR)
        if i >= len(buf):
            continue
        end = min(len(buf), i + len(samples))
        buf[i:end] += samples[: end - i]
    peak = float(np.max(np.abs(buf)))
    if peak > 0.94:
        buf *= 0.94 / peak
    nf = max(1, min(len(buf) // 4, int(0.008 * SR)))
    buf[:nf] *= np.linspace(0.0, 1.0, nf)
    buf[-nf:] *= np.linspace(1.0, 0.0, nf)
    return buf

def _sfx_move() -> np.ndarray:
    return _mix(0.045, [
        (0.0, _note(240, 0.038, "sine", 0.30, glide_to=150, release=0.028)),
        (0.0, _noise(0.040, 0.32, 0.35, 0.06, 40.0, seed=11)),
    ])

def _sfx_blocked() -> np.ndarray:
    return _mix(0.14, [
        (0.0, _note(120, 0.12, "sine", 0.55, glide_to=66, release=0.08)),
        (0.0, _noise(0.07, 0.25, 0.12, 0.03, 36.0, seed=12)),
    ])

def _sfx_swap() -> np.ndarray:
    return _mix(0.2, [
        (0.0, _note(660, 0.075, "square", 0.26, release=0.04)),
        (0.065, _note(990, 0.12, "square", 0.30, release=0.09)),
    ])

def _sfx_collect() -> np.ndarray:
    parts = []
    for i, (f, v) in enumerate(((E5, 0.34), (G5 * 1.01, 0.32), (B5, 0.30), (E6, 0.30))):
        parts.append((i * 0.055, _note(f, 0.26, "bell", v, decay=11.0)))
    parts.append((0.0, _noise(0.22, 0.10, 0.7, 0.2, 16.0, seed=13)))
    return _mix(0.5, parts)

def _sfx_map() -> np.ndarray:
    parts = []
    for i, f in enumerate((C6, E6, G6, C7, A6)):
        parts.append((i * 0.048, _note(f, 0.24, "bell", 0.26, decay=12.0)))
    parts.append((0.02, _note(523.25, 0.3, "warm", 0.18, decay=6.0)))
    return _mix(0.55, parts)

def _sfx_explode() -> np.ndarray:
    return _mix(0.62, [
        (0.0, _noise(0.58, 0.95, 0.65, 0.015, 6.5, seed=21)),
        (0.0, _note(150, 0.42, "sine", 0.62, glide_to=36, release=0.25)),
        (0.0, _noise(0.12, 0.5, 0.9, 0.2, 22.0, seed=22)),
        (0.02, _note(90, 0.2, "square", 0.24, glide_to=50, release=0.16)),
    ])

def _sfx_death() -> np.ndarray:
    return _mix(0.6, [
        (0.0, _note(520, 0.5, "saw", 0.32, glide_to=95, release=0.28)),
        (0.0, _note(260, 0.5, "square", 0.20, glide_to=60, release=0.3)),
        (0.0, _noise(0.35, 0.32, 0.4, 0.03, 10.0, seed=31)),
    ])

def _sfx_toggle() -> np.ndarray:
    return _mix(0.22, [
        (0.0, _note(440, 0.08, "tri", 0.36, release=0.04)),
        (0.06, _note(660, 0.13, "tri", 0.40, release=0.1)),
        (0.0, _noise(0.12, 0.14, 0.5, 0.08, 22.0, seed=32)),
    ])

def _sfx_teleport() -> np.ndarray:
    parts = [(0.0, _note(280, 0.4, "sine", 0.30, glide_to=1900, release=0.1, attack=0.03))]
    parts.append((0.04, _note(420, 0.36, "bell", 0.16, glide_to=2600, release=0.1, attack=0.03)))
    parts.append((0.16, _note(1200, 0.12, "sine", 0.14, glide_to=600, release=0.08)))
    parts.append((0.26, _noise(0.2, 0.10, 0.7, 0.15, 14.0, seed=33)))
    return _mix(0.55, parts)

def _sfx_win() -> np.ndarray:
    parts: list[tuple[float, np.ndarray]] = []
    melody = ((C5, 0.0), (E5, 0.11), (G5, 0.22), (C6, 0.33))
    for f, at in melody:
        parts.append((at, _note(f, 0.3, "bell", 0.34, decay=5.0)))
        parts.append((at, _note(f / 2, 0.3, "warm", 0.16, decay=4.0)))
    for f in (E5, G5, C6):
        parts.append((0.48, _note(f, 0.85, "warm", 0.22, decay=2.2, attack=0.02, release=0.4)))
    parts.append((0.48, _note(C4, 0.85, "sine", 0.34, decay=2.4, attack=0.02, release=0.4)))
    parts.append((0.33, _note(C7, 0.45, "bell", 0.16, decay=6.0)))
    parts.append((0.0, _noise(0.5, 0.07, 0.8, 0.2, 8.0, seed=41)))
    return _mix(1.45, parts)

def _sfx_fail() -> np.ndarray:
    parts: list[tuple[float, np.ndarray]] = []
    for i, f in enumerate((E4, C4, A3n, F3n)):
        parts.append((i * 0.16, _note(f, 0.34, "tri", 0.42, release=0.2)))
        parts.append((i * 0.16, _note(f / 2, 0.34, "sine", 0.30, release=0.2)))
    parts.append((0.64, _note(110, 0.45, "sine", 0.36, glide_to=70, release=0.3)))
    return _mix(1.15, parts)

def _sfx_click() -> np.ndarray:
    return _mix(0.075, [
        (0.0, _note(880, 0.06, "sine", 0.42, glide_to=1320, release=0.04)),
        (0.0, _note(440, 0.045, "tri", 0.22, release=0.03)),
    ])

def _sfx_undo() -> np.ndarray:
    return _mix(0.09, [
        (0.0, _note(660, 0.07, "sine", 0.38, glide_to=440, release=0.05)),
        (0.0, _note(330, 0.05, "tri", 0.20, release=0.04)),
    ])

def _sfx_menu_click() -> np.ndarray:
    return _mix(0.08, [
        (0.0, _note(990, 0.065, "sine", 0.40, glide_to=1485, release=0.045)),
        (0.0, _note(495, 0.05, "tri", 0.24, release=0.035)),
    ])

def _sfx_slide() -> np.ndarray:
    return _mix(0.24, [
        (0.0, _noise(0.22, 0.32, 0.55, 0.10, 7.0, seed=51, attack=0.04)),
        (0.0, _note(170, 0.20, "sine", 0.12, glide_to=130,
                    attack=0.05, release=0.14)),
    ])

def _sfx_impact() -> np.ndarray:
    return _mix(0.13, [
        (0.0, _note(120, 0.11, "sine", 0.32, glide_to=82, release=0.08)),
        (0.0, _noise(0.065, 0.18, 0.14, 0.03, 32.0, seed=52)),
    ])

def _sfx_sizzle() -> np.ndarray:
    return _mix(0.20, [
        (0.0, _noise(0.18, 0.42, 0.75, 0.10, 15.0, seed=61, attack=0.005)),
        (0.0, _noise(0.06, 0.22, 0.55, 0.25, 24.0, seed=62, attack=0.002)),
        (0.0, _note(620, 0.08, "tri", 0.08, glide_to=340, release=0.07)),
    ])

GENERATORS = {
    "move": _sfx_move,
    "blocked": _sfx_blocked,
    "swap": _sfx_swap,
    "collect": _sfx_collect,
    "map": _sfx_map,
    "explode": _sfx_explode,
    "death": _sfx_death,
    "toggle": _sfx_toggle,
    "teleport": _sfx_teleport,
    "win": _sfx_win,
    "fail": _sfx_fail,
    "click": _sfx_click,
    "slide": _sfx_slide,
    "impact": _sfx_impact,
    "sizzle": _sfx_sizzle,
    "undo": _sfx_undo,
    "menu_click": _sfx_menu_click,
}

def _write_wav(path: Path, samples: np.ndarray) -> None:
    data = np.clip(samples, -1.0, 1.0)
    pcm = (data * 32767.0).astype("<i2").tobytes()
    tmp = path.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm)
    tmp.replace(path)

def ensure_sounds(directory: str | Path | None = None) -> dict[str, Path]:
    out_dir = Path(directory) if directory is not None else default_cache_dir() / "sounds"
    out_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    for name, fn in GENERATORS.items():
        path = out_dir / f"{name}_{CACHE_TAG}.wav"
        if not path.is_file() or path.stat().st_size < 44:
            _write_wav(path, fn())
        out[name] = path
    return out

def _load_samples(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        n = wf.getnframes()
        raw = wf.readframes(n)
    return np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32767.0

class _Mixer:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: list[tuple[np.ndarray, int]] = []

    def add(self, samples_i32: np.ndarray) -> None:
        with self._lock:
            self._active.append((samples_i32, 0))

    def clear(self) -> None:
        with self._lock:
            self._active.clear()

    def mix(self, n: int) -> bytes:
        if n <= 0:
            return b""
        with self._lock:
            active = self._active
            self._active = []
        if not active:
            return b"\x00" * (n * 2)
        out = np.zeros(n, dtype=np.int32)
        new_active: list[tuple[np.ndarray, int]] = []
        for samples_i32, offset in active:
            length = len(samples_i32)
            end = min(length, offset + n)
            if end > offset:
                take = end - offset
                out[:take] += samples_i32[offset:end]
            new_offset = offset + n
            if new_offset < length:
                new_active.append((samples_i32, new_offset))
        if new_active:
            with self._lock:
                self._active.extend(new_active)
        np.clip(out, -32768, 32767, out=out)
        return out.astype("<i2").tobytes()

class _PcmStream(QIODevice):
    def __init__(self, mixer: _Mixer) -> None:
        super().__init__()
        self._mixer = mixer

    def isSequential(self) -> bool:
        return True

    def bytesAvailable(self) -> int:
        return 4096 + super().bytesAvailable()

    def readData(self, maxlen: int) -> bytes:
        return self._mixer.mix(int(maxlen) // 2)

    def writeData(self, data: bytes) -> int:
        return -1

class SoundEngine:
    BUFFER_BYTES = 1024
    CHUNK_SAMPLES = 512

    def __init__(self, enabled: bool = True, volumes: dict[str, float] | None = None):
        self.enabled = bool(enabled)
        self.volumes = {k: 1.0 for k in VOLUMES.keys()}
        if volumes is not None:
            for k, v in volumes.items():
                if k in self.volumes:
                    self.volumes[k] = float(v)

        self._samples_i32: dict[str, np.ndarray] = {}
        self._mixer = _Mixer()
        self._sink = None
        self._sink_io = None
        self._pull_io = None
        self._push_mode = False
        self._producer_stop: threading.Event | None = None
        self._producer: threading.Thread | None = None
        self._ready = False
        self._failed = False
        self._use_qsound_fallback = False
        self._qeffects: dict = {}
        if self.enabled:
            try:
                if sys.getswitchinterval() > 0.001:
                    sys.setswitchinterval(0.001)
            except Exception:
                pass
            if self._init_sink():
                threading.Thread(
                    target=self._load_samples_bg, name="XORSoundLoad", daemon=True
                ).start()
            else:
                self._use_qsound_fallback = True
                self._init_qsound_fallback()
                self._ready = not self._failed

    def preload(self) -> None:
        if self.enabled and not self._ready and not self._failed and not self._use_qsound_fallback:
            self._load_samples_bg()

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)
        if not enabled:
            self._mixer.clear()

    def set_volume(self, name: str, value: float) -> None:
        if name in self.volumes:
            self.volumes[name] = float(value)
            if self._use_qsound_fallback:
                eff = self._qeffects.get(name)
                if eff is not None:
                    default_vol = VOLUMES.get(name, 0.45)
                    eff.setVolume(default_vol * self.volumes[name])

    def _init_sink(self) -> bool:
        try:
            from PySide6.QtMultimedia import (
                QAudioFormat, QAudioSink, QMediaDevices,
            )
        except Exception:
            return False
        try:
            device = QMediaDevices.defaultAudioOutput()
            if device.isNull():
                return False
            fmt = QAudioFormat()
            fmt.setSampleRate(SR)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            if not device.isFormatSupported(fmt):
                return False
            self._sink = QAudioSink(device, fmt)
            self._sink.setBufferSize(self.BUFFER_BYTES)
            try:
                io = self._sink.start()
                if io is not None and isinstance(io, QIODevice):
                    self._sink_io = io
                    self._push_mode = True
                    self._producer_stop = threading.Event()
                    self._producer = threading.Thread(
                        target=self._producer_loop, name="XORSoundProducer", daemon=True
                    )
                    self._producer.start()
                    return True
            except Exception:
                pass
            self._pull_io = _PcmStream(self._mixer)
            self._pull_io.open(QIODevice.OpenModeFlag.ReadOnly)
            self._sink.start(self._pull_io)
            self._push_mode = False
            return True
        except Exception:
            self._sink = None
            self._sink_io = None
            self._pull_io = None
            return False

    def _producer_loop(self) -> None:
        chunk_samples = self.CHUNK_SAMPLES
        chunk_bytes = chunk_samples * 2
        pending = b""
        while self._producer_stop is not None and not self._producer_stop.is_set():
            if not pending:
                if not self._ready or self._failed:
                    pending = b"\x00" * chunk_bytes
                else:
                    pending = self._mixer.mix(chunk_samples)
            try:
                n = self._sink_io.write(pending)
            except Exception:
                break
            if n < 0:
                time.sleep(0.005)
                continue
            if n == 0:
                time.sleep(0.002)
                continue
            pending = pending[n:]
            if not pending:
                time.sleep(0.0005)

    def _init_qsound_fallback(self) -> None:
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect
            paths = ensure_sounds()
            for name, path in paths.items():
                eff = QSoundEffect()
                eff.setSource(QUrl.fromLocalFile(str(path)))
                default_vol = VOLUMES.get(name, 0.45)
                user_vol = self.volumes.get(name, 1.0)
                eff.setVolume(default_vol * user_vol)
                self._qeffects[name] = eff
        except Exception:
            self._failed = True

    def _load_samples_bg(self) -> None:
        try:
            paths = ensure_sounds()
            loaded: dict[str, np.ndarray] = {}
            for name, path in paths.items():
                raw = _load_samples(path)
                default_vol = VOLUMES.get(name, 0.45)
                scaled = np.clip(raw * default_vol * 32767.0, -32768, 32767).astype(np.int32)
                loaded[name] = scaled
            self._samples_i32 = loaded
            self._ready = True
        except Exception:
            self._failed = True

    def play(self, name: str) -> None:
        if not self.enabled or self._failed or not self._ready:
            return
        if self._use_qsound_fallback:
            eff = self._qeffects.get(name)
            if eff is not None:
                try:
                    default_vol = VOLUMES.get(name, 0.45)
                    eff.setVolume(default_vol * self.volumes.get(name, 1.0))
                    eff.play()
                except Exception:
                    pass
            return

        vol_multiplier = self.volumes.get(name, 1.0)
        if vol_multiplier <= 0.0:
            return

        samples_i32 = self._samples_i32.get(name)
        if samples_i32 is not None:
            if vol_multiplier == 1.0:
                self._mixer.add(samples_i32)
            else:
                scaled = np.clip(samples_i32.astype(np.float64) * vol_multiplier, -32768, 32767).astype(np.int32)
                self._mixer.add(scaled)