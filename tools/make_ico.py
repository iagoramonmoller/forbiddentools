"""Genera assets/forbiddentools.ico (16, 24, 32, 48, 64, 128, 256) desde el PNG fuente 300x300 RGBA (assets/src/forbiddentools.png,
la rasterización del SVG que está a su lado) con reducción LANCZOS, y las vistas previas de legibilidad en %TEMP%/icone.

Uso:  python tools/make_ico.py [--previews]
"""
import os
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "src" / "forbiddentools.png"
OUT = ROOT / "assets" / "forbiddentools.ico"
SIZES = (16, 24, 32, 48, 64, 128, 256)
BACKGROUNDS = {"claro": (255, 255, 255), "barra_oscura": (32, 32, 32), "lateral_231e1b": (0x23, 0x1E, 0x1B)}


def frames() -> dict:
    src = Image.open(SRC).convert("RGBA")
    return {s: src.resize((s, s), Image.LANCZOS) for s in SIZES}


def build_ico() -> Path:
    fr = frames()
    fr[64].save(ROOT / "webui" / "static" / "img" / "forbiddentools.png")      # favicon de la interfaz
    fr[256].save(OUT, format="ICO", sizes=[(s, s) for s in SIZES], append_images=[fr[s] for s in SIZES if s != 256])
    return OUT


def previews(folder: Path) -> Path:
    """Hoja con 16 y 32 px reales y ampliados (x8, vecino más cercano) sobre fondo claro, barra de tareas oscura y barra lateral."""
    folder.mkdir(parents=True, exist_ok=True)
    fr = frames()
    cell, pad = 32 * 8 + 24, 12
    sheet = Image.new("RGB", (cell * len(BACKGROUNDS), cell + 90 + 32 * 8 + 24), (128, 128, 128))
    for i, (name, rgb) in enumerate(BACKGROUNDS.items()):
        for row, size in enumerate((32, 16)):
            tile = Image.new("RGBA", (cell, 32 * 8 + 24 if row == 0 else 90), rgb + (255,))
            big = fr[size].resize((size * 8, size * 8), Image.NEAREST) if row == 0 else None
            if row == 0:
                tile.alpha_composite(fr[32].resize((32 * 8, 32 * 8), Image.NEAREST), (12, 12))
                sheet.paste(tile.convert("RGB"), (i * cell, 0))
            else:
                # tamaño real 16 y 32 lado a lado, y los mismos ampliados x3 para leerlos
                x = 12
                for s in (16, 32):
                    tile.alpha_composite(fr[s], (x, 12))
                    x += s + 14
                for s in (16, 32):
                    tile.alpha_composite(fr[s].resize((s * 3, s * 3), Image.NEAREST), (x, 12 if s == 16 else 12))
                    x += s * 3 + 10
                sheet.paste(tile.convert("RGB"), (i * cell, 32 * 8 + 24))
    path = folder / "previas.png"
    sheet.save(path)
    for name, rgb in BACKGROUNDS.items():
        for s in (16, 32):
            im = Image.new("RGBA", (s, s), rgb + (255,))
            im.alpha_composite(fr[s])
            im.save(folder / f"{name}_{s}.png")
    return path


if __name__ == "__main__":
    print(build_ico())
    if "--previews" in sys.argv:
        print(previews(Path(os.environ.get("TEMP") or tempfile.gettempdir()) / "icone"))
