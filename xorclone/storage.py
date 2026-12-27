"""Persistent progress and preferences for the XOR clone."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import tempfile
from pathlib import Path

from .maps import LEVEL_COUNT, is_unlocked

SAVE_VERSION = 1
SAVE_FILENAME = "save.bin"
LEGACY_SAVE_FILENAME = "save.json"

# Encrypted save-file format: magic | nonce(16) | ciphertext | MAC(32).
# Encryption is a SHA-256 HMAC counter-mode keystream XOR plus an HMAC-SHA256
# integrity tag; no external crypto packages are required.
SAVE_MAGIC = b"XORSAVE1"
_SAVE_SECRET = b"XOR-CLONE::save-file::v1::7f9a3c2e1b6d4088"
_SAVE_KEY = hashlib.sha256(_SAVE_SECRET + b":enc").digest()
_SAVE_MAC_KEY = hashlib.sha256(_SAVE_SECRET + b":mac").digest()


def _save_keystream(nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hmac.new(_SAVE_KEY, nonce + counter.to_bytes(8, "little"),
                            hashlib.sha256).digest())
        counter += 1
    return bytes(out[:length])


def encrypt_save_bytes(plain: bytes) -> bytes:
    nonce = os.urandom(16)
    stream = _save_keystream(nonce, len(plain))
    cipher = bytes(b ^ k for b, k in zip(plain, stream))
    mac = hmac.new(_SAVE_MAC_KEY, SAVE_MAGIC + nonce + cipher,
                   hashlib.sha256).digest()
    return SAVE_MAGIC + nonce + cipher + mac


def decrypt_save_bytes(blob: bytes) -> bytes:
    if not blob.startswith(SAVE_MAGIC):
        raise ValueError("not an encrypted XOR save")
    payload = blob[len(SAVE_MAGIC):]
    if len(payload) < 16 + 32:
        raise ValueError("truncated encrypted save")
    nonce = payload[:16]
    cipher = payload[16:-32]
    tag = payload[-32:]
    expected = hmac.new(_SAVE_MAC_KEY, SAVE_MAGIC + nonce + cipher,
                        hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("bad save MAC")
    stream = _save_keystream(nonce, len(cipher))
    return bytes(b ^ k for b, k in zip(cipher, stream))


def _platform_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "XORClone"


def default_cache_dir() -> Path:
    """Legacy app-data directory for generated cache files (sounds, etc.)."""
    override = os.environ.get("XORCLONE_DATA_DIR")
    if override:
        return Path(override)
    return _platform_data_dir()


def default_data_dir() -> Path:
    override = os.environ.get("XORCLONE_DATA_DIR")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        # Packaged EXE: keep the encrypted save next to xor.exe.
        return Path(sys.executable).resolve().parent
    return _platform_data_dir()

def default_save_path() -> Path:
    return default_data_dir() / SAVE_FILENAME

class SaveData:
    def __init__(self, path: str | os.PathLike | None = None):
        explicit = path is not None
        self.path = Path(path) if explicit else default_save_path()
        self._legacy_paths: list[Path] = []
        if not explicit:
            candidates = [self.path.parent / LEGACY_SAVE_FILENAME]
            if getattr(sys, "frozen", False):
                candidates.append(_platform_data_dir() / LEGACY_SAVE_FILENAME)
            self._legacy_paths = candidates
        self.completed: dict[int, dict[str, int]] = {}
        self.hard_completed: dict[int, dict[str, int]] = {}
        self.settings: dict[str, any] = {"sound": True, "volumes": {}, "animations": True}
        self.load_error = False
        self.load()

    def load(self) -> None:
        self.completed = {}
        self.hard_completed = {}
        self.settings = {"sound": True, "volumes": {}, "animations": True}
        self.load_error = False
        source = None
        if self.path.is_file():
            source = self.path
        else:
            for legacy in self._legacy_paths:
                if legacy.is_file():
                    source = legacy
                    break
        if source is None:
            return
        try:
            raw_bytes = source.read_bytes()
            if raw_bytes.startswith(SAVE_MAGIC):
                raw_bytes = decrypt_save_bytes(raw_bytes)
            # Non-magic files are legacy plain-JSON saves; they are still
            # readable once and get encrypted on the next save.
            raw = json.loads(raw_bytes.decode("utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("save root is not an object")
            for key, entry in dict(raw.get("completed") or {}).items():
                level = int(key)
                if not 1 <= level <= LEVEL_COUNT or not isinstance(entry, dict):
                    continue
                moves = int(entry.get("moves", 0))
                score = int(entry.get("score", moves))
                if moves > 0:
                    self.completed[level] = {"moves": moves, "score": score}
            for key, entry in dict(raw.get("hard_completed") or {}).items():
                level = int(key)
                if not 1 <= level <= LEVEL_COUNT or not isinstance(entry, dict):
                    continue
                moves = int(entry.get("moves", 0))
                score = int(entry.get("score", moves))
                if moves > 0:
                    self.hard_completed[level] = {"moves": moves, "score": score}
            settings = raw.get("settings") or {}
            self.settings["sound"] = bool(settings.get("sound", True))
            self.settings["volumes"] = dict(settings.get("volumes", {}))
            self.settings["animations"] = bool(settings.get("animations", True))
            if source != self.path:
                # Old save.json / legacy location: write the encrypted
                # save.bin in the current location and drop the old file.
                if self.save():
                    try:
                        source.unlink()
                    except OSError:
                        pass
        except Exception:
            self.completed = {}
            self.hard_completed = {}
            self.settings = {"sound": True, "volumes": {}, "animations": True}
            self.load_error = True

    def save(self) -> bool:
        payload = {
            "version": SAVE_VERSION,
            "completed": {
                str(level): {"moves": int(info["moves"]), "score": int(info.get("score", info["moves"]))}
                for level, info in sorted(self.completed.items())
            },
            "hard_completed": {
                str(level): {"moves": int(info["moves"]), "score": int(info.get("score", info["moves"]))}
                for level, info in sorted(self.hard_completed.items())
            },
            "settings": {
                "sound": bool(self.settings.get("sound", True)),
                "volumes": {k: float(v) for k, v in self.settings.get("volumes", {}).items()},
                "animations": bool(self.settings.get("animations", True)),
            },
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            blob = encrypt_save_bytes(
                json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            )
            fd, tmp_name = tempfile.mkstemp(prefix=".save-", suffix=".tmp", dir=str(self.path.parent))
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(blob)
                os.replace(tmp_name, self.path)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
            return True
        except Exception:
            return False

    @property
    def completed_count(self) -> int:
        return len(self.completed)

    @property
    def all_base_completed(self) -> bool:
        return all(self.is_completed(n) for n in range(1, LEVEL_COUNT + 1))

    @property
    def hard_completed_count(self) -> int:
        return len(self.hard_completed)

    def is_completed(self, level: int) -> bool:
        return level in self.completed

    def is_hard_completed(self, level: int) -> bool:
        return level in self.hard_completed

    def is_unlocked(self, level: int) -> bool:
        return is_unlocked(level, self.completed.keys())

    def best_moves(self, level: int) -> int | None:
        entry = self.completed.get(level)
        return int(entry["moves"]) if entry else None

    def best_hard_moves(self, level: int) -> int | None:
        entry = self.hard_completed.get(level)
        return int(entry["moves"]) if entry else None

    def next_level(self, level: int) -> int | None:
        nxt = level + 1
        if nxt <= LEVEL_COUNT and self.is_unlocked(nxt):
            return nxt
        return None

    def start_level(self) -> int:
        for level in range(1, LEVEL_COUNT + 1):
            if not self.is_completed(level) and self.is_unlocked(level):
                return level
        return self.start_level_or_first()

    def start_level_or_first(self) -> int:
        for level in range(1, LEVEL_COUNT + 1):
            if self.is_unlocked(level):
                return level
        return 1

    def record_completion(self, level: int, moves_used: int) -> bool:
        moves = max(1, int(moves_used))
        prev = self.completed.get(level)
        if prev is not None and int(prev["moves"]) <= moves:
            return False
        self.completed[level] = {"moves": moves, "score": moves}
        self.save()
        return True

    def record_hard_completion(self, level: int, moves_used: int) -> bool:
        moves = max(1, int(moves_used))
        prev = self.hard_completed.get(level)
        if prev is not None and int(prev["moves"]) <= moves:
            return False
        self.hard_completed[level] = {"moves": moves, "score": moves}
        self.save()
        return True

    def set_sound(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self.settings.get("sound") != enabled:
            self.settings["sound"] = enabled
            self.save()

    def set_animations(self, enabled: bool) -> None:
        """Persist the user preference: ``True`` = animations enabled."""
        enabled = bool(enabled)
        if self.settings.get("animations") != enabled:
            self.settings["animations"] = enabled
            self.save()

    def animations_enabled(self) -> bool:
        return bool(self.settings.get("animations", True))

    def set_volume(self, name: str, value: float) -> None:
        if "volumes" not in self.settings:
            self.settings["volumes"] = {}
        self.settings["volumes"][name] = float(value)
        self.save()

    def reset_progress(self) -> None:
        self.completed = {}
        self.hard_completed = {}
        self.save()