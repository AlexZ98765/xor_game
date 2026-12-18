"""Synthesised sound effects.

No audio assets ship with the project: every effect is computed with numpy and
written once as a small 16-bit mono WAV into the user data directory, then
played through ``QSoundEffect``.  If the multimedia backend is unavailable
(headless machines, offscreen tests) the engine silently becomes a no-op.
"""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

from .storage import default_data_dir

SR = 44100
CACHE_TAG = "v1"

VOLUMES = {
    "move": 0.02,  # 0.32
    "blocked": 0.08,  # 0.38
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
}

# Equal-tempered note helpers (Hz)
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
    # tiny fade at both ends to avoid clicks
    nf = max(1, min(len(buf) // 4, int(0.008 * SR)))
    buf[:nf] *= np.linspace(0.0, 1.0, nf)
    buf[-nf:] *= np.linspace(1.0, 0.0, nf)
    return buf


# ---------------------------------------------------------------------------
# Individual effects
# ---------------------------------------------------------------------------
def _sfx_move() -> np.ndarray:
    return _mix(0.085, [
        (0.0, _note(240, 0.07, "sine", 0.30, glide_to=150, release=0.05)),
        (0.0, _noise(0.075, 0.32, 0.35, 0.06, 30.0, seed=11)),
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
    """Generate (once) all effect WAVs and return ``name -> path``."""
    out_dir = Path(directory) if directory is not None else default_data_dir() / "sounds"
    out_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    for name, fn in GENERATORS.items():
        path = out_dir / f"{name}_{CACHE_TAG}.wav"
        if not path.is_file() or path.stat().st_size < 44:
            _write_wav(path, fn())
        out[name] = path
    return out


class SoundEngine:
    """Small wrapper around a pool of QSoundEffect instances."""

    def __init__(self, enabled: bool = True):
        self.enabled = bool(enabled)
        self._effects: dict = {}
        self._failed = False

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)

    def _ensure(self) -> None:
        if self._effects or self._failed:
            return
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect
        except Exception:
            self._failed = True
            return
        try:
            paths = ensure_sounds()
            for name, path in paths.items():
                eff = QSoundEffect()
                eff.setSource(QUrl.fromLocalFile(str(path)))
                eff.setVolume(VOLUMES.get(name, 0.45))
                self._effects[name] = eff
        except Exception:
            self._effects.clear()
            self._failed = True

    def play(self, name: str) -> None:
        if not self.enabled:
            return
        try:
            self._ensure()
            eff = self._effects.get(name)
            if eff is not None:
                eff.play()
        except Exception:
            self._failed = True
