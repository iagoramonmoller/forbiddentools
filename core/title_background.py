"""
Hieroglyph background tile of the title screen / main menu (Yu-Gi-Oh! Forbidden Memories, SLUS-01411).

The background is ONE 256x256 4bpp tile (VRAM tpage 15 = (960,0)) drawn as five 64x240 textured
quads: x = 0, 64, 128, 192, 256 sample u = 0, 64, 128, 192, 0 (v 0..239).  So the screen shows the
tile once from the left and then repeats its first 64 columns at x 256..319; only rows 0..239
of the tile are ever read, there is no vertical repetition.  Each quad maps 64 pixels onto 63
texel steps (u..u+63), so the texel column 63 of every 64-block (63, 127, 191, 255) is never visible.
CLUT 244 (16 entries RGB555; retail = 15 greys + 0x0001; a value of exactly 0x0000 is transparent,
whatever its index) colours the tile.  A black-to-white
subtractive gradient quad is then drawn over it (it darkens the bottom up to 31/31 per channel) and
the logo, (c) and PUSH START go on top; in the main menu everything is darkened again by 16/31.

Disc layout (checked against the RAM/VRAM dumps, see Diversos/LAYOUT_TIRAS_TITULO.txt):
  SU.MRG  sector 80..95   tile, 128 B per row, low nibble = left pixel      <- 80..94 written (95 = rows 240..255, never drawn, kept)
  SU.MRG  sector 97 +0x000 CLUT 244 (16 x BGR555 used, rest of the row kept) <- written
  WA_MRG  sector 8135..8150 / 8151 +0x200   same tile + 16-colour palette: the package loaded by
          a scene that is still unidentified (loader func_8002F4C0; the 'Results of Duel' VRAM dump does
          NOT contain it).  Optional (core: apply_background_to_wa).

Only DATA is written (never the executable, never an UV or a sprite table).  Same size, same
offsets, idempotent.  Pure Python; Pillow only for opening files (load_background_image).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import title_screen as T

SECTOR = T.SECTOR
TILE_W = 256
TILE_H = 256
VIS_H = T.SCREEN_H                     # rows 0..239 are the only ones drawn
TILE_SECTORS = 16
TILE_BYTES = TILE_SECTORS * SECTOR     # 32768 = 256 rows x 128 B
N_COLOURS = 16                         # 4bpp CLUT (index 0 = transparent)
SU_TILE_SECTOR = T.SU_TILE_SECTOR      # 80
WA_TILE_SECTOR = 8135
WA_CLUT_SECTOR = 8151
WA_CLUT_OFFSET = 0x200                 # (0,245) row of the WA package (grey CLUT of its tile)
GRADIENT_MAX = 31                      # per-channel RGB555 value subtracted at the bottom row
WRAP_PAIR = (254, 0)                   # last visible column before the repeat (255 is never shown) and the first


# --- layout check ----------------------------------------------------------------------------
def read_background_layout(su: bytes) -> Tuple[bytes, List[int]]:
    """Validate that SU.MRG carries the retail title package and return (tile bytes, CLUT 244 x16).

    Raises ValueError for another layout (the tile and CLUT would be written to the wrong place).
    """
    T._checked_su(su)
    T.read_layout(su)                                   # sector 114 must be the retail sprite table
    if len(su) < (SU_TILE_SECTOR + TILE_SECTORS) * SECTOR:
        raise ValueError("SU.MRG demasiado corto para el tile del fondo")
    pal = T.read_clut(su, T.clut_offset_su(T.CLUT_BG), N_COLOURS)
    if not any(su[SU_TILE_SECTOR * SECTOR:(SU_TILE_SECTOR + 1) * SECTOR]) or not any(pal):
        raise ValueError("El tile o la CLUT 244 de SU.MRG estan vacios: no es el layout retail del fondo.")
    tile = bytes(su[SU_TILE_SECTOR * SECTOR:(SU_TILE_SECTOR + TILE_SECTORS) * SECTOR])
    return tile, pal


# --- input ---------------------------------------------------------------------------------
def load_background_image(path: str, fit: str = "stretch") -> T.Picture:
    """Open PNG/JPG as a 256x240 Picture (the visible part of the tile).

    fit: "stretch" (resize to 256x240), "cover" (keep aspect, centre-crop), "contain" (keep aspect,
    transparent bars -> shown black) or "none" (must already be 256x240).  A 256x256 image is
    accepted with "none" (rows 240..255 are dropped).
    """
    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("Pillow es necesario para abrir PNG/JPG (pip install Pillow)") from exc
    size = (TILE_W, VIS_H)
    im = Image.open(path).convert("RGBA")
    if fit == "none":
        if im.size == (TILE_W, TILE_H):
            im = im.crop((0, 0, TILE_W, VIS_H))
        elif im.size != size:
            raise ValueError(f"imagen {im.size} != {size}")
    elif fit == "cover":
        scale = max(size[0] / im.width, size[1] / im.height)
        nw, nh = max(size[0], round(im.width * scale)), max(size[1], round(im.height * scale))
        im = im.resize((nw, nh), Image.LANCZOS)
        left, top = (nw - size[0]) // 2, (nh - size[1]) // 2
        im = im.crop((left, top, left + size[0], top + size[1]))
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
    return T.Picture(im.width, im.height, list(im.getdata()))


# --- tile packing --------------------------------------------------------------------------
def pack_indices(idx: Sequence[int], base_tile: Optional[bytes] = None) -> bytes:
    """256x240 indices (0..15, row-major) -> 32768-byte 4bpp tile (128 B/row, low nibble = left pixel).

    Rows 240..255 are never drawn: they are kept from base_tile (or left 0)."""
    out = bytearray(base_tile if base_tile is not None else bytes(TILE_BYTES))
    for y in range(VIS_H):
        row = idx[y * TILE_W:(y + 1) * TILE_W]
        o = y * (TILE_W // 2)
        for x in range(0, TILE_W, 2):
            out[o + x // 2] = (row[x] & 15) | ((row[x + 1] & 15) << 4)
    return bytes(out)


def unpack_indices(tile: bytes, rows: int = VIS_H) -> List[int]:
    out = [0] * (TILE_W * rows)
    for y in range(rows):
        o = y * (TILE_W // 2)
        for x in range(0, TILE_W, 2):
            b = tile[o + x // 2]
            out[y * TILE_W + x] = b & 15
            out[y * TILE_W + x + 1] = b >> 4
    return out


def gradient_at(y: int) -> int:
    """Per-channel amount (0..31) the subtractive gradient removes at screen row y."""
    return round(GRADIENT_MAX * y / (VIS_H - 1))


# --- conversion ------------------------------------------------------------------------------
@dataclass
class BackgroundResult:
    palette: List[int]                      # 16 RGB555 entries ([0] == 0x0000 only if the picture has transparency)
    tile: bytes                             # 32768 B, ready to write
    indices: List[int]                      # 256x240 palette indices
    source: List[Optional[Tuple[int, int, int]]]   # 256x240 RGB555 components actually quantised (None = transparent)
    warnings: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    colours_used: int = 0
    transparent_pixels: int = 0
    seam_before: float = 0.0                # mean |delta| (RGB555 steps) at the repeat border BEFORE smoothing
    seam_after: float = 0.0
    clipped_pixels: int = 0                 # pixels whose pre-brightening hit 31 in some channel


def _seam_error(src: Sequence[Optional[Tuple[int, int, int]]]) -> Tuple[float, float]:
    """(mean max-channel |delta| across the repeat border 254->0, mean for ordinary neighbours)."""
    a, b = WRAP_PAIR
    seam = []
    typical = []
    for y in range(VIS_H):
        row = src[y * TILE_W:(y + 1) * TILE_W]
        pa, pb = row[a], row[b]
        if pa is not None and pb is not None:
            seam.append(max(abs(pa[k] - pb[k]) for k in range(3)))
        for x in range(0, a, 4):
            p, q = row[x], row[x + 1]
            if p is not None and q is not None:
                typical.append(max(abs(p[k] - q[k]) for k in range(3)))
    return (sum(seam) / len(seam) if seam else 0.0), (sum(typical) / len(typical) if typical else 0.0)


def _smooth_wrap(src: List[Optional[Tuple[int, int, int]]], width: int) -> None:
    """Cross-fade both sides of the repeat border (cols 254 | 0) towards their mean, `width` px each."""
    a, b = WRAP_PAIR
    for y in range(VIS_H):
        row = y * TILE_W
        pa, pb = src[row + a], src[row + b]
        if pa is None or pb is None:
            continue
        delta = [(pb[k] - pa[k]) / 2 for k in range(3)]
        for d in range(width):
            w = 1 - d / width
            xa, xb = a - d, b + d
            for x, sign in ((xa, 1), (xb, -1)):
                p = src[row + x]
                if p is None:
                    continue
                src[row + x] = tuple(min(31, max(0, round(p[k] + sign * delta[k] * w))) for k in range(3))
    for y in range(VIS_H):                         # column 255 is hidden: keep it equal to column 0
        src[y * TILE_W + 255] = src[y * TILE_W + 0]


def convert_background(pic: T.Picture, dither: bool = False, prebrighten: float = 0.0, seamless: int = 0,
                       alpha_threshold: int = 128, base_tile: Optional[bytes] = None) -> BackgroundResult:
    """256x240 picture -> 16 colours (15 + transparent if the picture has transparent pixels), 4bpp tile.

    prebrighten (0..1): adds strength*gradient(y) to every channel before quantising so that the
        game's darkening gradient is (partly) cancelled; values that would exceed 31 are clipped.
    seamless (0..96): px cross-faded on each side of the repeat border (x=256 on screen).
    Transparent (alpha < threshold) = colour 0x0000 at index 0 (the game draws nothing there: black);
    opaque black is stored as 0x0421.
    """
    if (pic.width, pic.height) != (TILE_W, VIS_H):
        raise ValueError(f"el fondo debe ser {TILE_W}x{VIS_H}, no {pic.width}x{pic.height}")
    if not 0.0 <= prebrighten <= 1.0:
        raise ValueError("prebrighten debe estar entre 0 y 1")
    seamless = int(max(0, min(96, seamless)))
    warnings: List[str] = []
    notes: List[str] = []

    src: List[Optional[Tuple[int, int, int]]] = []
    transparent = 0
    for (r, g, b, a) in pic.pixels:
        if a < alpha_threshold:
            src.append(None)
            transparent += 1
        else:
            src.append((r >> 3, g >> 3, b >> 3))
    if transparent == len(src):
        raise ValueError("la imagen es totalmente transparente: no hay fondo que grabar")

    seam_before, typical = _seam_error(src)
    if seamless:
        _smooth_wrap(src, seamless)
    seam_after, _ = _seam_error(src)

    lum_src = []
    clipped = 0
    if prebrighten > 0:
        for y in range(VIS_H):
            add = gradient_at(y) * prebrighten
            if add <= 0:
                continue
            for x in range(TILE_W):
                p = src[y * TILE_W + x]
                if p is None:
                    continue
                q = tuple(p[k] + add for k in range(3))
                if max(q) > 31.0:
                    clipped += 1
                src[y * TILE_W + x] = tuple(min(31, max(0, round(v))) for v in q)

    # brightness lost to the gradient in the lower part (informative, after pre-brightening)
    low_src = low_fin = 0.0
    for y in range(VIS_H - 40, VIS_H):
        g = gradient_at(y)
        for x in range(0, TILE_W, 2):
            p = src[y * TILE_W + x]
            if p is None:
                continue
            m = max(p)
            low_src += m
            low_fin += max(0, m - g)

    # palette: index 0 transparent + <= 15 colours (median cut in RGB555)
    hist: Dict[int, int] = {}
    for p in src:
        if p is None:
            continue
        c = p[0] | (p[1] << 5) | (p[2] << 10)
        c = T.OPAQUE_BLACK if c == 0 else c
        hist[c] = hist.get(c, 0) + 1
    room = N_COLOURS - 1 if transparent else N_COLOURS
    colours = [T.OPAQUE_BLACK if c == 0 else c for c in T._median_cut(hist, room)]
    used_pal = [T.TRANSPARENT] + colours            # slot 0 is only a placeholder for _nearest when opaque
    shift = 0 if transparent else 1                 # opaque picture: colours start at index 0
    palette = (used_pal if transparent else colours)
    palette = palette + [T.OPAQUE_BLACK] * (N_COLOURS - len(palette))
    if len(hist) > room:
        warnings.append(f"{len(hist)} colores distintos reducidos a {room}"
                        f"{' (+ transparente)' if transparent else ''}: el tile es de 4 bits. "
                        "Pruebe el dithering o una imagen con menos colores.")

    # indexing, optional Floyd-Steinberg over the whole 256x240 area
    cache: Dict[Tuple[int, int, int], int] = {}
    idx = [0] * (TILE_W * VIS_H)
    cur = [(0.0, 0.0, 0.0)] * (TILE_W + 2)
    for y in range(VIS_H):
        nxt = [(0.0, 0.0, 0.0)] * (TILE_W + 2)
        carry = (0.0, 0.0, 0.0)
        for x in range(TILE_W):
            p = src[y * TILE_W + x]
            if p is None:
                carry = (0.0, 0.0, 0.0)
                continue
            r, g, b = p
            if r == 0 and g == 0 and b == 0:
                r = g = b = 0
            if dither:
                er = cur[x + 1]
                r = min(31, max(0, round(r + er[0] + carry[0])))
                g = min(31, max(0, round(g + er[1] + carry[1])))
                b = min(31, max(0, round(b + er[2] + carry[2])))
            i = T._nearest(used_pal, (r, g, b), cache)
            idx[y * TILE_W + x] = i - shift
            if dither:
                pc = used_pal[i]
                e = (r - (pc & 31), g - ((pc >> 5) & 31), b - ((pc >> 10) & 31))
                carry = tuple(v * 7 / 16 for v in e)
                for di, k in ((-1, 3 / 16), (0, 5 / 16), (1, 1 / 16)):
                    nxt[x + 1 + di] = tuple(a_ + v * k for a_, v in zip(nxt[x + 1 + di], e))
        cur = nxt

    tile = pack_indices(idx, base_tile)

    # --- warnings / notes ---
    if transparent:
        pct = 100.0 * transparent / len(src)
        warnings.append(f"{transparent} px transparentes ({pct:.1f}%): el juego no dibuja nada ahi y se vera negro "
                        "(indice 0 = transparente).")
    if not seamless and seam_before > max(2.0, 2.0 * typical):
        warnings.append(f"Costura visible en x=256 de la pantalla (borde de repeticion: la columna 0 del tile se vuelve "
                        f"a dibujar tras la 254): salto medio {seam_before:.1f}/31 frente a {typical:.1f}/31 normal. "
                        "Use una textura 'seamless' (que enlace por la izquierda y la derecha) o active "
                        "'Suavizar costura'.")
    if seamless:
        notes.append(f"Costura suavizada: {seamless} px a cada lado; salto en el borde {seam_before:.1f} -> {seam_after:.1f}/31.")
    if prebrighten == 0 and low_src > 0 and low_fin / low_src < 0.6:
        warnings.append(f"El degradado oscurece la parte inferior: las ultimas 40 filas conservan solo "
                        f"{100 * low_fin / low_src:.0f}% del brillo de la imagen (hasta -31/31 por canal abajo del todo). "
                        "Active 'Pre-aclarar' para compensarlo.")
    if prebrighten > 0:
        pct = 100.0 * clipped / max(1, len(src) - transparent)
        notes.append(f"Pre-aclarado x{prebrighten:.2f}: {pct:.1f}% de los pixeles llegan al maximo (31) en algun canal "
                     "y no se pueden compensar del todo.")
        if pct > 5.0:
            warnings.append(f"Pre-aclarar satura {pct:.1f}% de los pixeles: las zonas claras de abajo perderan detalle.")
    notes.append("Pantalla: el tile se ve en x=0..255 y su columna 0..63 se repite en x=256..319; "
                 "solo se usan las filas 0..239; las columnas 63/127/191/255 del tile casi no se ven (63 pasos de texel por cada 64 px).")
    return BackgroundResult(palette=palette, tile=tile, indices=idx, source=src, warnings=warnings, notes=notes,
                            colours_used=len(colours), transparent_pixels=transparent, seam_before=seam_before,
                            seam_after=seam_after, clipped_pixels=clipped)


@dataclass
class BackgroundSpec:
    """What the builder needs to write the background (picture is already 256x240)."""
    picture: T.Picture
    dither: bool = False
    prebrighten: float = 0.0
    seamless: int = 0
    write_wa: bool = False


# --- writing -----------------------------------------------------------------------------------
def apply_background_to_su(su: bytes, result: BackgroundResult) -> bytearray:
    """Copy of SU.MRG with the new tile (sectors 80..95) and 16 CLUT-244 entries (sector 97 +0x000)."""
    read_background_layout(su)                      # validates the retail layout (raises ValueError)
    out = bytearray(su)
    base = bytes(su[SU_TILE_SECTOR * SECTOR:(SU_TILE_SECTOR + TILE_SECTORS) * SECTOR])
    tile = bytearray(result.tile)
    o = VIS_H * (TILE_W // 2)
    tile[o:] = base[o:]                              # rows 240..255 are never drawn: keep them as they were
    out[SU_TILE_SECTOR * SECTOR:(SU_TILE_SECTOR + TILE_SECTORS) * SECTOR] = tile
    off = T.clut_offset_su(T.CLUT_BG)
    out[off:off + 2 * N_COLOURS] = struct.pack(f"<{N_COLOURS}H", *result.palette)
    assert len(out) == len(su)
    return out


def apply_background_to_wa(wa: bytes, result: BackgroundResult) -> Tuple[bytearray, List[str]]:
    """Same tile + 16 colours into WA_MRG (package 0x1FA7; the scene that loads it is unidentified - NOT the 'Results of Duel' screen).  Returns (wa, warnings)."""
    need = (WA_CLUT_SECTOR + 1) * SECTOR
    if len(wa) < need:
        raise ValueError("WA_MRG demasiado corto para el paquete del fondo (8135..8151)")
    out = bytearray(wa)
    base = bytes(wa[WA_TILE_SECTOR * SECTOR:(WA_TILE_SECTOR + TILE_SECTORS) * SECTOR])
    tile = bytearray(result.tile)
    o = VIS_H * (TILE_W // 2)
    tile[o:] = base[o:]
    out[WA_TILE_SECTOR * SECTOR:(WA_TILE_SECTOR + TILE_SECTORS) * SECTOR] = tile
    off = WA_CLUT_SECTOR * SECTOR + WA_CLUT_OFFSET
    out[off:off + 2 * N_COLOURS] = struct.pack(f"<{N_COLOURS}H", *result.palette)
    return out, []


def build_background(su: bytes, wa: Optional[bytes], picture: T.Picture, dither: bool = False,
                     prebrighten: float = 0.0, seamless: int = 0, write_wa: bool = False
                     ) -> Tuple[bytearray, Optional[bytearray], BackgroundResult]:
    """Convert and write.  Returns (new_su, new_wa_or_None, result); inputs are not modified."""
    tile, _pal = read_background_layout(su)
    res = convert_background(picture, dither=dither, prebrighten=prebrighten, seamless=seamless, base_tile=tile)
    new_su = apply_background_to_su(su, res)
    new_wa = None
    if write_wa and wa is not None:
        wa_tile = bytes(wa[WA_TILE_SECTOR * SECTOR:(WA_TILE_SECTOR + TILE_SECTORS) * SECTOR])
        # the WA copy normally equals the SU tile (a different one means it was already customised)
        row = VIS_H * (TILE_W // 2)
        if wa_tile[:row] != tile[:row]:
            res.warnings.append("El tile de WA_MRG (8135..8150) no coincide con el de SU.MRG: se sobrescribe igualmente.")
        new_wa, _w = apply_background_to_wa(wa, res)
    return new_su, new_wa, res


# --- previews ------------------------------------------------------------------------------------
def render_background_preview(su: bytes, result: BackgroundResult, logo_result: Optional[T.ConversionResult] = None,
                              menu: bool = False, gradient: bool = True, mark_repeat: bool = False) -> T.Frame:
    """Compose title (menu=False) or dimmed menu with the NEW background (and the converted logo if given).

    gradient=False shows the raw tiling (no darkening gradient).  mark_repeat draws thin red marks
    at the repeat border x=256 (and the 64 px quad borders in grey) to spot seams.
    """
    new_su = apply_background_to_su(su, result)
    frame = T.render_preview(bytes(new_su), logo_result, menu=menu, gradient=gradient)
    if mark_repeat:
        for y in range(0, T.SCREEN_H, 2):
            for x, col in ((256, (255, 0, 0)), (64, (90, 90, 90)), (128, (90, 90, 90)), (192, (90, 90, 90))):
                o = (y * T.SCREEN_W + x) * 3
                frame[o:o + 3] = bytes(col)
    return frame
