"""Render the app's painted icon out to a multi-resolution .ico.

The icon is drawn with QPainter at runtime, but PyInstaller needs a real
.ico file on disk to stamp into the executable, so this bakes one.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from aura.app import ICON_SIZES, build_icon_pixmap  # noqa: E402

OUT = ROOT / "packaging" / "aura.ico"


def main() -> int:
    app = QApplication(sys.argv)  # noqa: F841 - needed for QPixmap

    from PIL import Image

    frames = []
    with tempfile.TemporaryDirectory() as tmp:
        for size in ICON_SIZES:
            png = Path(tmp) / f"icon_{size}.png"
            build_icon_pixmap(size).save(str(png), "PNG")
            frames.append(Image.open(png).convert("RGBA").copy())

    OUT.parent.mkdir(parents=True, exist_ok=True)
    frames[-1].save(
        OUT, format="ICO", sizes=[(f.width, f.height) for f in frames]
    )
    print(f"wrote {OUT}  ({OUT.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
