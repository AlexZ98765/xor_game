"""Persistent progress and preferences for the XOR clone."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

from .maps import LEVEL_COUNT, is_unlocked

SAVE_VERSION = 1

def default_data_dir() -> Path:
    override = os.environ.get("XORCLONE_DATA_DIR")
    if override:
        return Path(override)
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "XORClone"

def default_save_path() -> Path:
    return default_data_dir() / "save.json"

class SaveData:
    def __init__(self, path: str | os.PathLike | None = None):
        self.path = Path(path) if path is not None else default_save_path()
        self.completed: dict[int, dict[str, int]] = {}
        self.settings: dict[str, any] = {
            "sound": True,
            "volumes": {},
            "cache_tiles": False,
            "cache_quality": "high"
        }
        self.load_error = False
        self.load()

    def load(self) -> None:
        self.completed = {}
        self.settings = {"sound": True, "volumes": {}, "cache_tiles": False, "cache_quality": "high"}
        self.load_error = False
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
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

            settings = raw.get("settings") or {}
            self.settings["sound"] = bool(settings.get("sound", True))
            self.settings["volumes"] = dict(settings.get("volumes", {}))
            self.settings["cache_tiles"] = bool(settings.get("cache_tiles", False))
            self.settings["cache_quality"] = str(settings.get("cache_quality", "high"))
        except Exception:
            self.completed = {}
            self.settings = {"sound": True, "volumes": {}, "cache_tiles": False, "cache_quality": "high"}
            self.load_error = True

    def save(self) -> bool:
        payload = {
            "version": SAVE_VERSION,
            "completed": {
                str(level): {"moves": int(info["moves"]), "score": int(info.get("score", info["moves"]))}
                for level, info in sorted(self.completed.items())
            },
            "settings": {
                "sound": bool(self.settings.get("sound", True)),
                "volumes": {k: float(v) for k, v in self.settings.get("volumes", {}).items()},
                "cache_tiles": bool(self.settings.get("cache_tiles", False)),
                "cache_quality": str(self.settings.get("cache_quality", "high"))
            },
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=".save-", suffix=".json", dir=str(self.path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(payload, fh, ensure_ascii=False, indent=2)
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

    def is_completed(self, level: int) -> bool:
        return level in self.completed

    def is_unlocked(self, level: int) -> bool:
        return is_unlocked(level, self.completed.keys())

    def best_moves(self, level: int) -> int | None:
        entry = self.completed.get(level)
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

    def set_sound(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self.settings.get("sound") != enabled:
            self.settings["sound"] = enabled
            self.save()

    def set_volume(self, name: str, value: float) -> None:
        if "volumes" not in self.settings:
            self.settings["volumes"] = {}
        self.settings["volumes"][name] = float(value)
        self.save()

    def set_cache_settings(self, enabled: bool, quality: str) -> None:
        if self.settings.get("cache_tiles") != enabled or self.settings.get("cache_quality") != quality:
            self.settings["cache_tiles"] = bool(enabled)
            self.settings["cache_quality"] = str(quality)
            self.save()

    def reset_progress(self) -> None:
        self.completed = {}
        self.save()