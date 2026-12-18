"""Generate the Windows application icon ``add/xor.ico``.

The artwork lives in :mod:`xorclone.icon` (vector-drawn with the same shield
crest the game uses), so the window icon, the EXE icon and the in-game crests
match.  Run it whenever the art changes::

    python tools/make_icon.py
"""

from __future__ import annotations

import sys
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QBuffer
from PySide6.QtGui import QGuiApplication, QImage

from xorclone.icon import ICON_SIZES, render_icon


def to_png_bytes(img: QImage) -> bytes:
    buf = QBuffer()
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    data = bytes(buf.data())
    buf.close()
    return data


def main() -> int:
    # A QGuiApplication is needed so QPainter can shape the crest letter.
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    image = render_icon()
    png = to_png_bytes(image)

    out_dir = ROOT / "add"
    out_dir.mkdir(exist_ok=True)
    png_path = out_dir / "xor.png"
    png_path.write_bytes(png)

    from PIL import Image

    ico_path = out_dir / "xor.ico"
    Image.open(BytesIO(png)).save(
        ico_path, format="ICO", sizes=[(s, s) for s in ICON_SIZES]
    )
    print(f"wrote {png_path} ({png_path.stat().st_size} bytes)")
    print(f"wrote {ico_path} ({ico_path.stat().st_size} bytes)")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
