"""Regenerate ``xorclone/level_data.py`` from the ``XOR.png`` map sheet.

The game ships the level layouts as a plain Python dictionary so that a
PyInstaller build needs no external data files.  ``XOR.png`` stays in the
repository as the canonical source; run this script after changing it::

    python tools/export_levels.py
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from xorclone.levelkit import pack_to_json
from xorclone.maps import DEFAULT_IMAGE, extract_levels

TARGET = ROOT / "xorclone" / "level_data.py"
PACK_TITLE = "Встроенные карты XOR"

HEADER = '''"""Level pack embedded in the application (generated file).

The JSON text below is exactly the saved map-pack format of the editor
(``*.json`` / ``*.xormap``): top-level ``format``, ``version``, ``title`` and
``maps``, where every map has ``title``, ``version``, ``rows`` and optional
``settings``.  The per-map ``version`` is an integer (default 1); bump it to
invalidate old save completions for an updated map.
To replace the built-in pack with your own saved pack, paste its JSON into
``LEVEL_PACK_JSON`` (or replace the whole file keeping this wrapper).

Generated from ``XOR.png`` by ``tools/export_levels.py``; do not edit by hand.
Keeping the pack in a Python module means the packaged EXE needs no external
data files: PyInstaller bundles this module automatically.
"""'''


def build_source(levels, sheet_sha: str) -> str:
    payload = pack_to_json(levels, PACK_TITLE)
    if "'''" in payload:
        raise ValueError("JSON payload contains triple single quotes")
    return (
        f"{HEADER}\n\n"
        "import json\n\n"
        f'SOURCE_SHA256 = "{sheet_sha}"\n\n'
        "# Same format as maps saved by the editor (*.json). Replace the JSON\n"
        "# inside LEVEL_PACK_JSON with a saved pack to swap all built-in maps.\n"
        "LEVEL_PACK_JSON = r'''\n"
        f"{payload}\n"
        "'''\n\n"
        "LEVEL_PACK = json.loads(LEVEL_PACK_JSON)\n"
    )


def main() -> int:
    if not DEFAULT_IMAGE.is_file():
        print(f"error: map sheet not found: {DEFAULT_IMAGE}", file=sys.stderr)
        return 1
    levels = extract_levels(DEFAULT_IMAGE)
    sheet_sha = hashlib.sha256(DEFAULT_IMAGE.read_bytes()).hexdigest()
    source = build_source(levels, sheet_sha)
    TARGET.write_text(source, encoding="utf-8", newline="\n")
    print(f"wrote {TARGET} ({len(levels)} levels, {len(source)} chars)")
    print(f"source sha256: {sheet_sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
