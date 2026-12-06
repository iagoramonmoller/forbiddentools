"""
Card Graphics Extractor and Injector for Yu-Gi-Oh! Forbidden Memories.

Directly extracts and injects authentic in-game card artwork from DATA/WA_MRG.MRG:
  - 722 Card Miniatures (40x32, 64-color CLUT) located at sectors 0..721.
  - 722 Large Card Artworks (102x96, 256-color CLUT) located at sectors 722..5775 (7 sectors per card).
"""

import struct
from typing import Dict, Optional, Tuple

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

# WA_MRG layout for card graphics
SECTOR_SIZE = 2048
MINI_START_SECTOR = 0           # 40x32 miniatures (1 sector each, 722 cards)
MINI_PIXELS = 40 * 32           # 1280 bytes
MINI_CLUT_COLORS = 64           # 128 bytes (uint16 BGR555 LE)

LARGE_START_SECTOR = 722        # 102x96 large artwork (7 sectors = 14336 bytes each)
LARGE_SECTORS_PER_CARD = 7
LARGE_WIDTH = 102
LARGE_HEIGHT = 96
LARGE_PIXELS = LARGE_WIDTH * LARGE_HEIGHT  # 9792 bytes
LARGE_CLUT_COLORS = 256         # 512 bytes (uint16 BGR555 LE)


def bgr555_to_rgb(val: int) -> Tuple[int, int, int]:
    """Converts 16-bit PS1 BGR555 color into 24-bit RGB (r, g, b)."""
    r = (val & 0x1F) << 3
    g = ((val >> 5) & 0x1F) << 3
    b = ((val >> 10) & 0x1F) << 3
    return (r, g, b)


def rgb_to_bgr555(r: int, g: int, b: int) -> int:
    """Converts 24-bit RGB color into 16-bit PS1 BGR555."""
    r5 = (r >> 3) & 0x1F
    g5 = (g >> 3) & 0x1F
    b5 = (b >> 3) & 0x1F
    return r5 | (g5 << 5) | (b5 << 10)


MINI_SECTOR_BYTES = SECTOR_SIZE
LARGE_SECTOR_BYTES = LARGE_SECTORS_PER_CARD * SECTOR_SIZE
ART_END_SECTOR = LARGE_START_SECTOR + 722 * LARGE_SECTORS_PER_CARD
CLUT_OPAQUE_BLACK = 0x8000     # preto OPACO do PS1 (bit 15 ligado); 0x0000 é transparente


def _mini_offset(card_id: int) -> int:
    return (MINI_START_SECTOR + card_id - 1) * SECTOR_SIZE


def _large_offset(card_id: int) -> int:
    return (LARGE_START_SECTOR + (card_id - 1) * LARGE_SECTORS_PER_CARD) * SECTOR_SIZE


def decode_large_block(block: bytes) -> "Image.Image":
    """Decodifica o bloco de 7 setores da arte grande (102x96, CLUT de 256 cores) em RGB."""
    pal = struct.unpack_from('<256H', block, LARGE_PIXELS)
    rgb = [bgr555_to_rgb(v) for v in pal]
    img = Image.new('RGB', (LARGE_WIDTH, LARGE_HEIGHT))
    img.putdata([rgb[i] for i in block[:LARGE_PIXELS]])
    return img


def decode_large_block_rgba(block: bytes) -> "Image.Image":
    """Como decode_large_block, mas com alfa: a entrada de CLUT 0x0000 é transparente no PS1 (o preto opaco é 0x8000)."""
    pal = struct.unpack_from('<256H', block, LARGE_PIXELS)
    rgba = [bgr555_to_rgb(v) + (0 if v == 0 else 255,) for v in pal]
    img = Image.new('RGBA', (LARGE_WIDTH, LARGE_HEIGHT))
    img.putdata([rgba[i] for i in block[:LARGE_PIXELS]])
    return img


def decode_mini_block(sector: bytes) -> "Image.Image":
    """Decodifica o setor da miniatura (40x32, CLUT de 64 cores) em RGB."""
    pal = struct.unpack_from('<64H', sector, MINI_PIXELS)
    rgb = [bgr555_to_rgb(v) for v in pal]
    img = Image.new('RGB', (40, 32))
    img.putdata([rgb[i & 0x3F] for i in sector[:MINI_PIXELS]])
    return img


def diff_card_art(van_wa: bytes, mod_wa: bytes) -> Dict[int, Dict[str, bytes]]:
    """Compara, carta a carta, os setores de arte do mod com os da Vanilla. Devolve só as que diferem:
    {id: {"mini": 2048 bytes?, "large": 14336 bytes?}} (cada parte só aparece se mudou)."""
    out: Dict[int, Dict[str, bytes]] = {}
    if len(van_wa) < ART_END_SECTOR * SECTOR_SIZE or len(mod_wa) < ART_END_SECTOR * SECTOR_SIZE:
        return out
    for c in range(1, 723):
        parts: Dict[str, bytes] = {}
        a, b = _mini_offset(c), _large_offset(c)
        if van_wa[a:a + MINI_SECTOR_BYTES] != mod_wa[a:a + MINI_SECTOR_BYTES]:
            parts["mini"] = bytes(mod_wa[a:a + MINI_SECTOR_BYTES])
        if van_wa[b:b + LARGE_SECTOR_BYTES] != mod_wa[b:b + LARGE_SECTOR_BYTES]:
            parts["large"] = bytes(mod_wa[b:b + LARGE_SECTOR_BYTES])
        if parts:
            out[c] = parts
    return out


def _clut_entry(r: int, g: int, b: int) -> int:
    """BGR555 de uma entrada de CLUT; o preto puro vira 0x8000 (opaco) como na Vanilla, nunca 0x0000 (transparente)."""
    v = rgb_to_bgr555(r, g, b)
    return CLUT_OPAQUE_BLACK if v == 0 else v


class CardGraphicsDatabase:
    """
    Manages loading, extracting, caching and modifying in-game card artwork.
    """

    def __init__(self):
        self._wa_bytes: Optional[bytes] = None
        self._custom_artworks: Dict[int, Image.Image] = {}
        self._cached_images: Dict[int, Image.Image] = {}
        # Arte FIEL: setores crus (índices + CLUT + cauda) por carta, {"mini": 2048 B, "large": 14336 B}; cada parte é opcional.
        self._raw_art: Dict[int, Dict[str, bytes]] = {}

    def set_wa_data(self, wa_bytes: bytes):
        """Sets or updates the underlying WA_MRG data source."""
        self._wa_bytes = wa_bytes
        self._cached_images.clear()

    def has_data(self) -> bool:
        return self._wa_bytes is not None and len(self._wa_bytes) >= (LARGE_START_SECTOR + 722 * LARGE_SECTORS_PER_CARD) * SECTOR_SIZE

    def get_card_art(self, card_id: int) -> Optional["Image.Image"]:
        """
        Retrieves the 102x96 artwork for card_id (1..722).
        Returns custom artwork if authored, or original extracted game artwork.
        """
        if not HAS_PIL:
            return None

        if card_id in self._custom_artworks:
            return self._custom_artworks[card_id]

        raw_large = self._raw_art.get(card_id, {}).get("large")
        if raw_large is not None:
            return decode_large_block(raw_large)

        if card_id in self._cached_images:
            return self._cached_images[card_id]

        if not self.has_data():
            return None

        extracted = self._extract_large_art(card_id)
        if extracted is not None:
            self._cached_images[card_id] = extracted
        return extracted

    def get_card_art_rgba(self, card_id: int) -> Optional["Image.Image"]:
        """Arte grande 102x96 da carta na sessão, em RGBA e tamanho nativo: a própria (RGB importada ou crua) ou a original
        do WA_MRG, com a CLUT 0x0000 como alfa 0. É o que 'Exportar como PNG' grava."""
        if not HAS_PIL or not (1 <= card_id <= 722):
            return None
        if card_id in self._custom_artworks:
            return self._custom_artworks[card_id].convert('RGBA')
        raw = self._raw_art.get(card_id, {}).get("large")
        if raw is not None:
            return decode_large_block_rgba(raw)
        if not self.has_data():
            return None
        off = _large_offset(card_id)
        return decode_large_block_rgba(self._wa_bytes[off:off + LARGE_SECTOR_BYTES])

    def set_custom_art(self, card_id: int, image: "Image.Image"):
        """Stores a custom artwork image for a card."""
        if not HAS_PIL or not (1 <= card_id <= 722):
            return
        # Ensure 102x96 dimensions
        if image.size != (LARGE_WIDTH, LARGE_HEIGHT):
            resized = image.resize((LARGE_WIDTH, LARGE_HEIGHT), Image.Resampling.LANCZOS)
        else:
            resized = image.copy()
        self._custom_artworks[card_id] = resized
        self._raw_art.pop(card_id, None)       # a arte RGB nova substitui a fiel (a mini passa a ser gerada dela)

    def clear_custom_art(self, card_id: int):
        """Removes custom artwork, reverting to original game art."""
        self._custom_artworks.pop(card_id, None)
        self._raw_art.pop(card_id, None)

    def set_raw_art(self, card_id: int, mini: Optional[bytes] = None, large: Optional[bytes] = None):
        """Guarda arte FIEL (setores exatos do WA_MRG, sem requantizar). `mini`: 2048 B; `large`: 14336 B."""
        if not (1 <= card_id <= 722):
            return
        if mini is not None and len(mini) != MINI_SECTOR_BYTES:
            raise ValueError("a miniatura crua deve ter 2048 bytes")
        if large is not None and len(large) != LARGE_SECTOR_BYTES:
            raise ValueError("a arte grande crua deve ter 14336 bytes")
        entry = {k: bytes(v) for k, v in (("mini", mini), ("large", large)) if v is not None}
        if not entry:
            return
        self._custom_artworks.pop(card_id, None)
        self._raw_art[card_id] = {**self._raw_art.get(card_id, {}), **entry}

    def get_raw_art(self, card_id: int) -> Dict[str, bytes]:
        return dict(self._raw_art.get(card_id, {}))

    def has_custom_art(self, card_id: int) -> bool:
        return card_id in self._custom_artworks or card_id in self._raw_art

    def _extract_large_art(self, card_id: int) -> Optional["Image.Image"]:
        """Extracts the 102x96 256-color image for card_id directly from WA_MRG."""
        if not (1 <= card_id <= 722) or self._wa_bytes is None:
            return None

        sec = LARGE_START_SECTOR + (card_id - 1) * LARGE_SECTORS_PER_CARD
        offset = sec * SECTOR_SIZE
        end_offset = offset + LARGE_SECTORS_PER_CARD * SECTOR_SIZE

        if end_offset > len(self._wa_bytes):
            return None

        block = self._wa_bytes[offset:end_offset]
        return decode_large_block(block)

    def _extract_mini_art(self, card_id: int) -> Optional["Image.Image"]:
        """Extracts the 40x32 64-color miniature thumbnail for card_id."""
        if not (1 <= card_id <= 722) or self._wa_bytes is None:
            return None

        sec = MINI_START_SECTOR + (card_id - 1)
        offset = sec * SECTOR_SIZE
        if offset + SECTOR_SIZE > len(self._wa_bytes):
            return None

        sec_data = self._wa_bytes[offset : offset + SECTOR_SIZE]
        pixels = sec_data[:MINI_PIXELS]
        pal_data = sec_data[MINI_PIXELS : MINI_PIXELS + MINI_CLUT_COLORS * 2]

        palette = [
            bgr555_to_rgb(struct.unpack_from('<H', pal_data, i * 2)[0])
            for i in range(MINI_CLUT_COLORS)
        ]

        img = Image.new('RGB', (40, 32))
        for y in range(32):
            for x in range(40):
                idx = pixels[y * 40 + x] & 0x3F
                img.putpixel((x, y), palette[idx])

        return img

    def apply_to_wa(self, target_wa: bytearray) -> int:
        """
        Injects any modified/custom card artworks back into WA_MRG,
        updating both the 102x96 large artwork and the 40x32 miniature thumbnail.
        Faithful (raw) art is written first, sector for sector; RGB art goes through quantization.
        Returns the number of cards injected.
        """
        injected = 0
        # 1) arte FIEL: copia os setores exatos (índices, CLUT, bit 15 e cauda), sem tocar no que não veio
        for card_id, parts in self._raw_art.items():
            if not (1 <= card_id <= 722):
                continue
            wrote = False
            if "mini" in parts and _mini_offset(card_id) + SECTOR_SIZE <= len(target_wa):
                target_wa[_mini_offset(card_id):_mini_offset(card_id) + SECTOR_SIZE] = parts["mini"]
                wrote = True
            if "large" in parts and _large_offset(card_id) + LARGE_SECTOR_BYTES <= len(target_wa):
                target_wa[_large_offset(card_id):_large_offset(card_id) + LARGE_SECTOR_BYTES] = parts["large"]
                wrote = True
            injected += 1 if wrote else 0

        if not HAS_PIL or not self._custom_artworks:
            return injected

        for card_id, img in self._custom_artworks.items():
            if not (1 <= card_id <= 722):
                continue

            # 1. Prepare 102x96 256-color image
            img_large = img.convert('RGB')
            quantized_large = img_large.quantize(colors=256, method=Image.Quantize.MEDIANCUT)
            raw_pal = quantized_large.getpalette()[:256 * 3]

            # Convert RGB palette to 16-bit BGR555
            pal_bytes = bytearray(512)
            for i in range(len(raw_pal) // 3):
                r, g, b = raw_pal[i*3 : i*3 + 3]
                bgr555 = _clut_entry(r, g, b)
                struct.pack_into('<H', pal_bytes, i * 2, bgr555)

            large_pixels = quantized_large.tobytes()

            # Write large art
            sec = LARGE_START_SECTOR + (card_id - 1) * LARGE_SECTORS_PER_CARD
            offset = sec * SECTOR_SIZE
            if offset + LARGE_PIXELS + 512 <= len(target_wa):
                target_wa[offset : offset + LARGE_PIXELS] = large_pixels
                target_wa[offset + LARGE_PIXELS : offset + LARGE_PIXELS + 512] = pal_bytes

            # 2. Prepare 40x32 64-color thumbnail
            img_mini = img_large.resize((40, 32), Image.Resampling.LANCZOS)
            quantized_mini = img_mini.quantize(colors=64, method=Image.Quantize.MEDIANCUT)
            raw_mini_pal = quantized_mini.getpalette()[:64 * 3]

            mini_pal_bytes = bytearray(128)
            for i in range(len(raw_mini_pal) // 3):
                r, g, b = raw_mini_pal[i*3 : i*3 + 3]
                bgr555 = _clut_entry(r, g, b)
                struct.pack_into('<H', mini_pal_bytes, i * 2, bgr555)

            mini_pixels = quantized_mini.tobytes()

            # Write miniature art
            mini_sec = MINI_START_SECTOR + (card_id - 1)
            mini_offset = mini_sec * SECTOR_SIZE
            if mini_offset + SECTOR_SIZE <= len(target_wa):
                target_wa[mini_offset : mini_offset + MINI_PIXELS] = mini_pixels
                target_wa[mini_offset + MINI_PIXELS : mini_offset + MINI_PIXELS + 128] = mini_pal_bytes
                # Fill remaining 640 bytes with 0xFF
                target_wa[mini_offset + MINI_PIXELS + 128 : mini_offset + SECTOR_SIZE] = b'\xFF' * 640

            injected += 1

        return injected
