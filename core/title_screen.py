"""
Title-screen logo replacement for Yu-Gi-Oh! Forbidden Memories (SLUS-01411, Vanilla layout).

The title / main-menu logo is NOT one picture: it is a 256x256 8bpp atlas (VRAM (640,256),
tpage 0x1A) that the game cuts into 7 sprites (the "logo strips") using a sprite-sheet table
stored in DATA/SU.MRG sector 114.  The same atlas also holds "PUSH START BUTTON" and
"(c) 1996 KAZUKI TAKAHASHI", drawn with their own CLUTs.  This module takes a picture of the
FINAL screen (320x240, as it should look), slices it according to that layout, builds the
256-colour CLUT of the logo (VRAM (0,241)) and writes both into the file images.

Everything here only touches DATA (atlas pixels + one CLUT).  It never edits the executable,
the sprite table or any UV: the layout is fixed ("Zona de Peligro" is not entered).

Layout (verified against RAM/VRAM dumps, see Diversos/LAYOUT_TIRAS_TITULO.txt):
  SU.MRG  sector 32..47  atlas left half  (128x256, 128 B/row)   <- written
  SU.MRG  sector 48..63  atlas right half (128x256)               <- written
  SU.MRG  sector 96 +0x200  CLUT 241 (256 x BGR555)               <- written
  SU.MRG  sector 114        sprite-sheet table (read, validated)
  WA_MRG  sector 8103 / 8119 atlas halves, 8151 palette  (a different package that loads the
          same art; optional, see apply_to_wa)

Pure Python; Pillow is optional (only needed to open JPG/PNG files with load_image()).
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

SECTOR = 2048
SCREEN_W, SCREEN_H = 320, 240
ATLAS_W = ATLAS_H = 256

# --- disk layout ------------------------------------------------------------------------
SU_ATLAS_LEFT, SU_ATLAS_RIGHT = 32, 48
SU_CLUT_SECTOR = 96                   # 4 CLUTs: rows (0,240)..(0,243); 97: (0,244),(0,245)
SU_TILE_SECTOR = 80                   # 16 sectors, 4bpp 256x256 hieroglyph tile
SU_SHEET_SECTOR = 114                 # sprite-sheet table (loaded at 0x801AF800)
SU_MIN_SIZE = 115 * SECTOR
SU_SIZE = 2537472
WA_ATLAS_LEFT, WA_ATLAS_RIGHT = 8103, 8119
WA_PALETTE_SECTOR = 8151

CLUT_LOGO, CLUT_COPYRIGHT, CLUT_PUSH, CLUT_BG = 241, 242, 243, 244   # VRAM (0, n)

# --- sprite-sheet offsets inside sector 114 and object origin (retail) ---------------------
SHEET_LOGO_OFF, SHEET_PUSH_OFF, SHEET_COPY_OFF = 0x23A, 0x268, 0x27E
ORIGIN = {"logo": (0, 0), "push": (0, 8), "copyright": (0, 8)}   # object position added to dx,dy

@dataclass(frozen=True)
class Part:
    """One sprite: atlas rectangle (u, v, w, h) drawn at screen (x, y)."""
    group: str      # "logo" | "push" | "copyright"
    x: int
    y: int
    u: int
    v: int
    w: int
    h: int

    @property
    def atlas_rect(self) -> Tuple[int, int, int, int]:
        return (self.u, self.v, self.w, self.h)


def _p(group, x, y, u, v, w, h):
    return Part(group, x, y, u, v, w, h)


# Retail layout, in draw order of the sheet file (verified: 100 % pixel match with the game).
DEFAULT_PARTS: Tuple[Part, ...] = (
    _p("logo", 0, 128, 0, 128, 128, 40),
    _p("logo", 256, 24, 192, 192, 64, 32),
    _p("logo", 256, 136, 192, 224, 64, 32),
    _p("logo", 256, 56, 128, 176, 56, 80),
    _p("logo", 128, 128, 0, 168, 128, 40),
    _p("logo", 128, 0, 128, 0, 128, 128),
    _p("logo", 0, 0, 0, 0, 128, 128),
    _p("push", 174, 177, 128, 144, 104, 16),
    _p("push", 102, 177, 184, 128, 72, 16),
    _p("push", 46, 177, 128, 128, 56, 16),
    _p("copyright", 283, 200, 0, 240, 16, 16),
    _p("copyright", 155, 200, 0, 224, 128, 16),
    _p("copyright", 27, 200, 0, 208, 128, 16),
)

TRANSPARENT = 0x0000      # CLUT entry 0 / transparent pixel
OPAQUE_BLACK = 0x0421     # (1,1,1) in RGB555: black that is not transparent
MENU_SUBTRACT = 16        # per-channel RGB555 amount the menu's subtractive quad removes
PUSH_PULSE_DEFAULT = 0x80  # sprite colour (0x80 = 1.0x). Retail pulses it (0x4A..0x80)


# --- helpers ----------------------------------------------------------------------------
def rgb_to_555(r: int, g: int, b: int) -> int:
    return (r >> 3) | ((g >> 3) << 5) | ((b >> 3) << 10)


def c555_to_rgb(v: int) -> Tuple[int, int, int]:
    return ((v & 31) << 3, ((v >> 5) & 31) << 3, ((v >> 10) & 31) << 3)


def _checked_su(su: bytes) -> None:
    if len(su) < SU_MIN_SIZE:
        raise ValueError(f"SU.MRG demasiado corto ({len(su)} B); se esperan >= {SU_MIN_SIZE}")


# --- sprite sheet table -----------------------------------------------------------------
def parse_sheet(table: bytes, off: int, origin: Tuple[int, int] = (0, 0), group: str = "logo") -> List[Part]:
    """Decode one sprite sheet (4-byte header + 6-byte parts) from the sector-114 table."""
    count, flags, _tpage, _clut = table[off:off + 4]
    parts = []
    for i in range(count):
        dx, dy, cell, size = struct.unpack_from("<bbHH", table, off + 4 + 6 * i)
        if flags & 0x10:                       # 10-bit offsets
            dx = (dx & 0xFF) | ((cell & 0xC000) >> 6)
            if dx & 0x200:
                dx |= ~0x1FF
            dy = (dy & 0xFF) | ((size & 0xC000) >> 6)
            if dy & 0x200:
                dy |= ~0x1FF
        u = (cell & 0x1F) * 8
        v = ((cell >> 5) & 0x1F) * 8
        w = ((size >> 5) & 0xF) * 8 + 8
        h = ((size >> 9) & 0xF) * 8 + 8
        parts.append(Part(group, origin[0] + dx, origin[1] + dy, u, v, w, h))
    return parts


def read_layout(su: bytes) -> List[Part]:
    """Read the title layout from SU.MRG sector 114.

    Raises ValueError if the disc does not carry the retail layout (a different mod): the
    converter would otherwise slice the picture with the wrong rectangles.
    """
    _checked_su(su)
    table = su[SU_SHEET_SECTOR * SECTOR:(SU_SHEET_SECTOR + 1) * SECTOR]
    parts = (parse_sheet(table, SHEET_LOGO_OFF, ORIGIN["logo"], "logo")
             + parse_sheet(table, SHEET_PUSH_OFF, ORIGIN["push"], "push")
             + parse_sheet(table, SHEET_COPY_OFF, ORIGIN["copyright"], "copyright"))
    if sorted(parts, key=_key) != sorted(DEFAULT_PARTS, key=_key):
        raise ValueError("El sector 114 de SU.MRG no tiene el layout retail del título "
                         "(7 tiras de logo + PUSH START + (c)); se aborta para no corromper el atlas.")
    return parts


def _key(p: Part):
    return (p.group, p.x, p.y, p.u, p.v, p.w, p.h)


def logo_parts(parts: Sequence[Part] = DEFAULT_PARTS) -> List[Part]:
    return [p for p in parts if p.group == "logo"]


# --- atlas / palette I/O ----------------------------------------------------------------
def read_atlas(blob: bytes, left_sector: int, right_sector: int) -> bytearray:
    """256x256 8bpp atlas (row-major, 1 byte/pixel) from the two 128x256 halves."""
    left = blob[left_sector * SECTOR:left_sector * SECTOR + 32768]
    right = blob[right_sector * SECTOR:right_sector * SECTOR + 32768]
    if len(left) < 32768 or len(right) < 32768:
        raise ValueError("Archivo demasiado corto para el atlas")
    out = bytearray(ATLAS_W * ATLAS_H)
    for y in range(ATLAS_H):
        out[y * 256:y * 256 + 128] = left[y * 128:(y + 1) * 128]
        out[y * 256 + 128:(y + 1) * 256] = right[y * 128:(y + 1) * 128]
    return out


def write_atlas(blob: bytearray, left_sector: int, right_sector: int, atlas: bytes) -> None:
    for y in range(ATLAS_H):
        row = atlas[y * 256:(y + 1) * 256]
        lo = left_sector * SECTOR + y * 128
        ro = right_sector * SECTOR + y * 128
        blob[lo:lo + 128] = row[:128]
        blob[ro:ro + 128] = row[128:]


def read_clut(blob: bytes, byte_off: int, n: int = 256) -> List[int]:
    return list(struct.unpack_from(f"<{n}H", blob, byte_off))


def clut_offset_su(row: int) -> int:
    """File offset in SU.MRG of VRAM CLUT row (0, row) for row 240..245."""
    if not 240 <= row <= 245:
        raise ValueError("solo filas 240..245 estan en SU.MRG 96-97")
    return SU_CLUT_SECTOR * SECTOR + (row - 240) * 512


# --- image container --------------------------------------------------------------------
@dataclass
class Picture:
    """RGBA picture, row-major list of (r,g,b,a)."""
    width: int
    height: int
    pixels: List[Tuple[int, int, int, int]]

    def at(self, x: int, y: int) -> Tuple[int, int, int, int]:
        return self.pixels[y * self.width + x]


def load_image(path: str, size: Tuple[int, int] = (SCREEN_W, SCREEN_H), fit: str = "stretch") -> Picture:
    """Open PNG/JPG with Pillow into a 320x240 Picture.

    fit: "stretch" (exact resize), "contain" (keep aspect, transparent bars) or "none"
    (keep size; must already be 320x240).  JPG has no alpha: everything is opaque.
    """
    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("Pillow es necesario para abrir PNG/JPG (pip install Pillow)") from exc
    im = Image.open(path).convert("RGBA")
    if fit == "none":
        if im.size != size:
            raise ValueError(f"imagen {im.size} != {size}")
    elif fit == "contain":
        scale = min(size[0] / im.width, size[1] / im.height)
        nw, nh = max(1, round(im.width * scale)), max(1, round(im.height * scale))
        im = im.resize((nw, nh), Image.LANCZOS)
        canvas = Image.new("RGBA", size, (0, 0, 0, 0))
        canvas.paste(im, ((size[0] - nw) // 2, (size[1] - nh) // 2))
        im = canvas
    else:
        if im.size != size:
            im = im.resize(size, Image.LANCZOS)
    return Picture(im.width, im.height, list(im.getdata()))


# --- quantizer (median cut, pure python) --------------------------------------------------
def _median_cut(hist: Dict[int, int], n: int) -> List[int]:
    """hist: {rgb555: count}.  Returns <= n representative RGB555 colours."""
    if len(hist) <= n:
        return sorted(hist)
    boxes = [[(c, k) for c, k in hist.items()]]

    def spread(box):
        rs = [c & 31 for c, _ in box]; gs = [(c >> 5) & 31 for c, _ in box]; bs = [(c >> 10) & 31 for c, _ in box]
        return (max(rs) - min(rs), max(gs) - min(gs), max(bs) - min(bs))

    while len(boxes) < n:
        cand = max((b for b in boxes if len(b) > 1), key=lambda b: max(spread(b)) * sum(k for _, k in b) ** 0.5,
                   default=None)
        if cand is None:
            break
        boxes.remove(cand)
        sr = spread(cand)
        ch = sr.index(max(sr))
        shift = 5 * ch
        cand.sort(key=lambda t: (t[0] >> shift) & 31)
        half = sum(k for _, k in cand) / 2
        acc = 0
        cut = 1
        for i, (_, k) in enumerate(cand):
            acc += k
            if acc >= half:
                cut = min(max(i + 1, 1), len(cand) - 1)
                break
        boxes.append(cand[:cut])
        boxes.append(cand[cut:])
    out = []
    for box in boxes:
        tot = sum(k for _, k in box)
        r = round(sum((c & 31) * k for c, k in box) / tot)
        g = round(sum(((c >> 5) & 31) * k for c, k in box) / tot)
        b = round(sum(((c >> 10) & 31) * k for c, k in box) / tot)
        out.append(r | (g << 5) | (b << 10))
    return out


def _nearest(pal: Sequence[int], rgb: Tuple[int, int, int], cache: Dict[Tuple[int, int, int], int]) -> int:
    hit = cache.get(rgb)
    if hit is not None:
        return hit
    r, g, b = rgb
    best, bi = 1 << 30, 1
    for i in range(1, len(pal)):
        c = pal[i]
        d = (r - (c & 31)) ** 2 * 3 + (g - ((c >> 5) & 31)) ** 2 * 4 + (b - ((c >> 10) & 31)) ** 2 * 2
        if d < best:
            best, bi = d, i
            if d == 0:
                break
    cache[rgb] = bi
    return bi


# --- conversion ---------------------------------------------------------------------------
@dataclass
class ConversionResult:
    palette: List[int]                       # 256 RGB555 entries, [0] == 0x0000
    atlas: bytearray                         # full 256x256 indices, merged with the original atlas
    logo_indices: Dict[Tuple[int, int], int]  # (u,v) -> index written (only logo rects)
    parts: List[Part]
    warnings: List[str] = field(default_factory=list)
    mask: List[bool] = field(default_factory=list)     # 320x240: True where the logo sprites can draw
    lost_pixels: int = 0                     # opaque input px that fall outside every logo strip
    lost_bbox: Optional[Tuple[int, int, int, int]] = None
    colours_used: int = 0


def drawable_mask(parts: Sequence[Part] = DEFAULT_PARTS) -> List[bool]:
    """320x240 mask: True where a logo strip can put a pixel on screen."""
    m = [False] * (SCREEN_W * SCREEN_H)
    for p in logo_parts(parts):
        for y in range(max(p.y, 0), min(p.y + p.h, SCREEN_H)):
            for x in range(max(p.x, 0), min(p.x + p.w, SCREEN_W)):
                m[y * SCREEN_W + x] = True
    return m


def _preserved_mask(parts: Sequence[Part]) -> List[bool]:
    m = [False] * (SCREEN_W * SCREEN_H)
    for p in parts:
        if p.group == "logo":
            continue
        for y in range(p.y, min(p.y + p.h, SCREEN_H)):
            for x in range(p.x, min(p.x + p.w, SCREEN_W)):
                m[y * SCREEN_W + x] = True
    return m


def convert_picture(pic: Picture, base_atlas: Optional[bytes] = None, parts: Sequence[Part] = DEFAULT_PARTS,
                    dither: bool = False, alpha_threshold: int = 128, ignore_preserved: bool = True,
                    background_black: bool = False) -> ConversionResult:
    """Slice a 320x240 picture into the logo strips and build CLUT 241.

    * pixels with alpha < alpha_threshold become transparent (index 0, colour 0x0000);
    * opaque pure black is stored as 0x0421 so it is not transparent;
    * PUSH START and (c) rectangles are never written (base atlas kept); opaque input pixels
      there are ignored (ignore_preserved) - they are expected to be the old text;
    * opaque pixels outside every logo strip cannot be shown by the game: they are counted in
      lost_pixels / lost_bbox and a warning is produced (the automatic mask is `mask`).
    """
    if (pic.width, pic.height) != (SCREEN_W, SCREEN_H):
        raise ValueError(f"la imagen debe ser {SCREEN_W}x{SCREEN_H}, no {pic.width}x{pic.height}")
    base = bytearray(base_atlas) if base_atlas is not None else bytearray(ATLAS_W * ATLAS_H)
    lp = logo_parts(parts)
    mask = drawable_mask(parts)
    preserved = _preserved_mask(parts)
    warnings: List[str] = []

    # 1) collect opaque RGB555 of the drawable area
    def px555(x, y):
        r, g, b, a = pic.pixels[y * SCREEN_W + x]
        if a < alpha_threshold and not background_black:
            return None
        c = rgb_to_555(r, g, b)
        return OPAQUE_BLACK if c == 0 else c

    hist: Dict[int, int] = {}
    lost = 0
    lx0 = ly0 = 10 ** 9
    lx1 = ly1 = -1
    for y in range(SCREEN_H):
        for x in range(SCREEN_W):
            c = px555(x, y)
            if c is None:
                continue
            i = y * SCREEN_W + x
            if mask[i]:
                hist[c] = hist.get(c, 0) + 1
            elif not (ignore_preserved and preserved[i]):
                lost += 1
                lx0, ly0, lx1, ly1 = min(lx0, x), min(ly0, y), max(lx1, x), max(ly1, y)

    # 2) palette: index 0 transparent + up to 255 colours
    colours = _median_cut(hist, 255)
    colours = [OPAQUE_BLACK if c == 0 else c for c in colours]
    palette = [TRANSPARENT] + colours + [OPAQUE_BLACK] * (255 - len(colours))
    palette = palette[:256]
    used_pal = palette[:1 + len(colours)]
    cache: Dict[Tuple[int, int, int], int] = {}

    # 3) index the strips (optional Floyd-Steinberg inside each strip's own area)
    written: Dict[Tuple[int, int], int] = {}
    for p in lp:
        cur = [(0.0, 0.0, 0.0)] * (p.w + 2)          # error carried into this row
        for j in range(p.h):
            nxt = [(0.0, 0.0, 0.0)] * (p.w + 2)       # error for the next row
            carry = (0.0, 0.0, 0.0)                   # error to the right neighbour
            for i in range(p.w):
                sx, sy = p.x + i, p.y + j
                au, av = p.u + i, p.v + j
                c = px555(sx, sy) if 0 <= sx < SCREEN_W and 0 <= sy < SCREEN_H else None
                if c is None:
                    base[av * ATLAS_W + au] = 0
                    carry = (0.0, 0.0, 0.0)
                    continue
                r, g, b = c & 31, (c >> 5) & 31, (c >> 10) & 31
                if dither:
                    er = cur[i + 1]
                    r = min(31, max(0, round(r + er[0] + carry[0])))
                    g = min(31, max(0, round(g + er[1] + carry[1])))
                    b = min(31, max(0, round(b + er[2] + carry[2])))
                idx = _nearest(used_pal, (r, g, b), cache)
                base[av * ATLAS_W + au] = idx
                if dither:
                    pc = used_pal[idx]
                    e = (r - (pc & 31), g - ((pc >> 5) & 31), b - ((pc >> 10) & 31))
                    carry = tuple(v * 7 / 16 for v in e)
                    for di, k in ((-1, 3 / 16), (0, 5 / 16), (1, 1 / 16)):
                        nxt[i + 1 + di] = tuple(a + v * k for a, v in zip(nxt[i + 1 + di], e))
            cur = nxt
        written[(p.u, p.v)] = p.w * p.h

    if lost:
        warnings.append(f"{lost} px opacos caen fuera de las tiras del logo (bbox {lx0},{ly0}-{lx1},{ly1}) y NO se "
                        "mostraran en el juego (el layout del exe no se modifica).")
    if len(hist) > 255:
        warnings.append(f"{len(hist)} colores distintos reducidos a 255 (+ transparente).")
    # strip pixels that could never be seen: the mask says which screen px exist
    res = ConversionResult(palette=palette, atlas=base, logo_indices=written, parts=list(parts), warnings=warnings,
                           mask=mask, lost_pixels=lost,
                           lost_bbox=(lx0, ly0, lx1, ly1) if lost else None, colours_used=len(colours))
    return res


# --- writing ------------------------------------------------------------------------------
def _merge_logo_rects(original: bytes, new: bytes, parts: Sequence[Part]) -> bytearray:
    """Atlas = original everywhere except inside the logo strips (new)."""
    out = bytearray(original)
    for p in logo_parts(parts):
        for j in range(p.h):
            o = (p.v + j) * ATLAS_W + p.u
            out[o:o + p.w] = new[o:o + p.w]
    return out


def apply_to_su(su: bytes, result: ConversionResult) -> bytearray:
    """Return a copy of SU.MRG with the new logo strips and CLUT 241 (same size, same offsets)."""
    _checked_su(su)
    parts = read_layout(su)                     # validates the retail layout
    out = bytearray(su)
    orig = read_atlas(su, SU_ATLAS_LEFT, SU_ATLAS_RIGHT)
    write_atlas(out, SU_ATLAS_LEFT, SU_ATLAS_RIGHT, _merge_logo_rects(orig, result.atlas, parts))
    off = clut_offset_su(CLUT_LOGO)
    out[off:off + 512] = struct.pack("<256H", *result.palette)
    assert len(out) == len(su)
    return out


def apply_to_wa(wa: bytes, result: ConversionResult, write_palette: bool = False) -> bytearray:
    """Same strips into WA_MRG 8103/8119.  The WA package is loaded by another screen and its palette
    (8151 +0) is NOT the same as CLUT 241, so write_palette defaults to False (atlas only).
    """
    need = (WA_PALETTE_SECTOR + 1) * SECTOR
    if len(wa) < need:
        raise ValueError("WA_MRG demasiado corto")
    out = bytearray(wa)
    orig = read_atlas(wa, WA_ATLAS_LEFT, WA_ATLAS_RIGHT)
    write_atlas(out, WA_ATLAS_LEFT, WA_ATLAS_RIGHT, _merge_logo_rects(orig, result.atlas, DEFAULT_PARTS))
    if write_palette:
        off = WA_PALETTE_SECTOR * SECTOR
        out[off:off + 512] = struct.pack("<256H", *result.palette)
    return out


# --- preview ------------------------------------------------------------------------------
Frame = bytearray   # SCREEN_W*SCREEN_H*3 RGB bytes


def _tile_4bpp(su: bytes) -> bytes:
    return su[SU_TILE_SECTOR * SECTOR:(SU_TILE_SECTOR + 16) * SECTOR]


def render_preview(su: bytes, result: Optional[ConversionResult] = None, menu: bool = False,
                   push_level: int = PUSH_PULSE_DEFAULT, show_push: bool = True,
                   gradient: bool = True) -> Frame:
    """Compose the title (menu=False) or the dimmed main menu (menu=True) as the game would.

    Order, as measured in the dumps: hieroglyph tile (CLUT 244) minus a vertical gradient
    (round(31*y/239) per channel), then logo strips, (c), PUSH START (title only); for the menu
    everything is then darkened with the subtractive quad (-16 per RGB555 channel, clamped at 0).
    The menu buttons (other texture page) are not drawn.  `result` replaces atlas + CLUT 241
    (a "what it will look like" without writing); None previews the disc as it is.
    """
    _checked_su(su)
    atlas = bytearray(result.atlas) if result else read_atlas(su, SU_ATLAS_LEFT, SU_ATLAS_RIGHT)
    clut241 = result.palette if result else read_clut(su, clut_offset_su(CLUT_LOGO))
    clut242 = read_clut(su, clut_offset_su(CLUT_COPYRIGHT))
    clut243 = read_clut(su, clut_offset_su(CLUT_PUSH))
    clut244 = read_clut(su, clut_offset_su(CLUT_BG), 16)
    tile = _tile_4bpp(su)

    fb = [0] * (SCREEN_W * SCREEN_H)
    for y in range(SCREEN_H):
        g = round(31 * y / 239) if gradient else 0
        for x in range(SCREEN_W):
            # 5 quads of 64 px sample u..u+63: 63 texel steps over 64 px (one texel repeats)
            u = ((x // 64) * 64) % 256 + int((x % 64) * 63 / 64 + 0.5)
            b = tile[y * 128 + u // 2]
            idx = (b & 15) if u % 2 == 0 else (b >> 4)
            c = clut244[idx]
            r5, g5, b5 = max(0, (c & 31) - g), max(0, ((c >> 5) & 31) - g), max(0, ((c >> 10) & 31) - g)
            fb[y * SCREEN_W + x] = r5 | (g5 << 5) | (b5 << 10)

    def draw(part: Part, clut: Sequence[int], level: int = 0x80):
        for j in range(part.h):
            sy = part.y + j
            if not 0 <= sy < SCREEN_H:
                continue
            for i in range(part.w):
                sx = part.x + i
                if not 0 <= sx < SCREEN_W:
                    continue
                c = clut[atlas[(part.v + j) * ATLAS_W + part.u + i]]
                if c == 0:
                    continue
                if level != 0x80:
                    r5 = min(31, (c & 31) * level >> 7); g5 = min(31, ((c >> 5) & 31) * level >> 7)
                    b5 = min(31, ((c >> 10) & 31) * level >> 7)
                    c = r5 | (g5 << 5) | (b5 << 10)
                fb[sy * SCREEN_W + sx] = c & 0x7FFF

    for p in DEFAULT_PARTS:
        if p.group == "logo":
            draw(p, clut241)
    for p in DEFAULT_PARTS:
        if p.group == "copyright":
            draw(p, clut242)
    if show_push and not menu:
        for p in DEFAULT_PARTS:
            if p.group == "push":
                draw(p, clut243, push_level)
    if menu:
        fb = [max(0, (c & 31) - MENU_SUBTRACT) | (max(0, ((c >> 5) & 31) - MENU_SUBTRACT) << 5)
              | (max(0, ((c >> 10) & 31) - MENU_SUBTRACT) << 10) for c in fb]
    out = Frame(SCREEN_W * SCREEN_H * 3)
    for i, c in enumerate(fb):
        out[i * 3:i * 3 + 3] = bytes(c555_to_rgb(c))
    return out


def frame_to_png_bytes(frame: bytes, width: int = SCREEN_W, height: int = SCREEN_H) -> bytes:
    """RGB frame -> PNG bytes (no Pillow; Tk's PhotoImage can read them with data=)."""
    raw = b"".join(b"\0" + bytes(frame[y * width * 3:(y + 1) * width * 3]) for y in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def save_png(path: str, frame: bytes, width: int = SCREEN_W, height: int = SCREEN_H) -> None:
    """Write an RGB frame as PNG without Pillow."""
    with open(path, "wb") as fh:
        fh.write(frame_to_png_bytes(frame, width, height))


def mask_overlay(pic: Picture, parts: Sequence[Part] = DEFAULT_PARTS, alpha_threshold: int = 128) -> Frame:
    """The picture over a checkerboard, with the area the logo strips cannot draw dimmed and every
    opaque pixel that falls there (it would be lost) painted red."""
    mask = drawable_mask(parts)
    preserved = _preserved_mask(parts)
    out = Frame(SCREEN_W * SCREEN_H * 3)
    for y in range(SCREEN_H):
        for x in range(SCREEN_W):
            i = y * SCREEN_W + x
            r, g, b, a = pic.pixels[i]
            base = 90 if ((x // 8 + y // 8) & 1) else 60
            if a >= alpha_threshold:
                col = (r, g, b)
                if not mask[i] and not preserved[i]:
                    col = (255, 0, 0)
            else:
                col = (base, base, base)
            if not mask[i]:
                col = tuple(c // 2 if col != (255, 0, 0) else c for c in col)
            out[i * 3:i * 3 + 3] = bytes(col)
    return out


# --- one-shot helper --------------------------------------------------------------------
def build_title(su: bytes, wa: Optional[bytes], picture: Picture, dither: bool = False, write_wa: bool = False,
                wa_palette: bool = False) -> Tuple[bytearray, Optional[bytearray], ConversionResult]:
    """Convert `picture` and return (new_su, new_wa_or_None, result).  Inputs are not modified."""
    parts = read_layout(su)
    base = read_atlas(su, SU_ATLAS_LEFT, SU_ATLAS_RIGHT)
    res = convert_picture(picture, base, parts, dither=dither)
    new_su = apply_to_su(su, res)
    new_wa = apply_to_wa(wa, res, wa_palette) if (write_wa and wa is not None) else None
    return new_su, new_wa, res
