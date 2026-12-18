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

from xorclone.maps import DEFAULT_IMAGE, extract_levels

TARGET = ROOT / "xorclone" / "level_data.py"

HEADER = '''"""Level layouts embedded in the application (generated file).

Generated from ``XOR.png`` by ``tools/export_levels.py``; do not edit by hand.
Each value is a 32-row, 32-column map using the characters understood by
:mod:`xorclone.engine` (``#`` wall, ``.`` floor, ``m`` mask, ``s`` fish, ...).

Keeping the layouts in a Python module means the packaged EXE needs no
external data files: PyInstaller bundles this module automatically.
"""

'''


def build_source(levels, sheet_sha: str) -> str:
    lines = [HEADER]
    lines.append(f'SOURCE_SHA256 = "{sheet_sha}"\n')
    lines.append("LEVEL_MAPS: dict[int, tuple[str, ...]] = {")
    for level in levels:
        lines.append(f"    {level.number}: (")
        for row in level.rows:
            lines.append(f'        "{row}",')
        lines.append("    ),")
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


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
