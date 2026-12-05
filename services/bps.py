"""Parches BPS (formato de byuu/higan, versión 1) en Python puro y en streaming: sin Tkinter, sin dependencias.

Formato (https://www.romhacking.net/documents/746/):
    "BPS1" · varint(tamaño origen) · varint(tamaño destino) · varint(tamaño metadatos) · metadatos
    acciones: varint(((largo - 1) << 2) | orden)
        0 SourceRead  copia ``largo`` bytes del origen en la MISMA posición de la salida
        1 TargetRead  ``largo`` bytes literales a continuación
        2 SourceCopy  varint(desplazamiento con signo, relativo al último SourceCopy)
        3 TargetCopy  ídem sobre la salida ya escrita (puede solaparse consigo misma)
    pie: CRC32 del origen · CRC32 del destino · CRC32 del parche (sin esos últimos 4 bytes), todos little-endian.

``create_patch`` aprovecha que la imagen modificada y la base tienen el mismo tamaño: recorre ambas en bloques, y solo
los bloques que difieren se examinan byte a byte (SourceRead en lo igual, TargetRead en lo distinto). No usa SourceCopy ni
TargetCopy; ``apply_patch`` sí los entiende todos, por si el parche viene de otra herramienta.
"""
import os
import zlib
from typing import Any, Callable, Dict, Optional

MAGIC = b"BPS1"
BLOCK = 1 << 20          # tamaño de lectura
FINE = 4096              # primer nivel de comparación dentro de un bloque distinto
LEAF = 64                # segundo nivel; por debajo se compara byte a byte
MIN_COPY = 4             # un tramo igual más corto que esto se vuelca como literal (cuesta menos que la acción)
ProgressCb = Optional[Callable[[float], None]]
CancelCb = Optional[Callable[[], bool]]


class BpsError(ValueError):
    """Parche mal formado, origen distinto del esperado o destino que no coincide con el pie del parche."""

    def __init__(self, code: str, **params: Any):
        super().__init__(code)
        self.code, self.params = code, params


class BpsCancelled(Exception):
    pass


# ---------------------------------------------------------------- varint
def encode_varint(n: int) -> bytes:
    out = bytearray()
    while True:
        x = n & 0x7F
        n >>= 7
        if n == 0:
            out.append(0x80 | x)
            return bytes(out)
        out.append(x)
        n -= 1


def decode_varint(data: bytes, pos: int):
    """(valor, posición siguiente)."""
    value, shift = 0, 1
    while True:
        if pos >= len(data):
            raise BpsError("truncated")
        x = data[pos]
        pos += 1
        value += (x & 0x7F) * shift
        if x & 0x80:
            return value, pos
        shift <<= 7
        value += shift


def crc32_file(path: str, cancel: CancelCb = None) -> int:
    crc = 0
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(BLOCK), b""):
            if cancel and cancel():
                raise BpsCancelled()
            crc = zlib.crc32(block, crc)
    return crc & 0xFFFFFFFF


# ---------------------------------------------------------------- creación
class _Emitter:
    """Escribe las acciones; funde tramos contiguos del mismo tipo y vuelca como literal un tramo igual muy corto entre dos
    literales (cuesta menos que cerrar el literal y abrir otro)."""

    def __init__(self, fh, source_size: int, target_size: int, metadata: bytes):
        self.fh, self.crc, self.size = fh, 0, 0
        self.kind: Optional[str] = None       # "S" (SourceRead) | "T" (TargetRead)
        self.n = 0
        self.lit = bytearray()
        self.gap = b""                          # tramo igual corto pendiente, solo si kind == "T"
        self.put(MAGIC + encode_varint(source_size) + encode_varint(target_size) + encode_varint(len(metadata)) + metadata)

    def put(self, data: bytes) -> None:
        self.fh.write(data)
        self.crc = zlib.crc32(data, self.crc)
        self.size += len(data)

    def _close(self) -> None:
        if self.kind == "S":
            self.put(encode_varint(((self.n - 1) << 2) | 0))
        elif self.kind == "T":
            self.put(encode_varint(((self.n - 1) << 2) | 1) + bytes(self.lit))
        self.kind, self.n, self.lit = None, 0, bytearray()

    def equal(self, length: int, data: bytes) -> None:
        """``data`` solo se usa si el tramo es corto (los tramos largos no necesitan los bytes)."""
        if self.kind == "T":
            total = len(self.gap) + length
            if total < MIN_COPY:
                self.gap += data
                return
            if self.gap:
                length, self.gap = total, b""      # tramo igual que continúa tras un trozo corto: se cierra el literal
            self._close()
        if self.kind != "S":
            self.kind, self.n = "S", 0
        self.n += length

    def different(self, data: bytes) -> None:
        if self.kind != "T":
            self._close()
            self.kind = "T"
        if self.gap:
            self.lit += self.gap
            self.n += len(self.gap)
            self.gap = b""
        self.lit += data
        self.n += len(data)

    def finish(self, source_crc: int, target_crc: int) -> int:
        if self.gap:                      # igual corto al final: se cierra el literal y se añade como SourceRead
            gap = len(self.gap)
            self.gap = b""
            self._close()
            self.kind, self.n = "S", gap
        self._close()
        self.put(source_crc.to_bytes(4, "little") + target_crc.to_bytes(4, "little"))
        crc = self.crc & 0xFFFFFFFF
        self.fh.write(crc.to_bytes(4, "little"))
        self.size += 4
        return crc


def _scan(em: _Emitter, s: bytes, t: bytes) -> None:
    """Recorre un bloque s/t de igual longitud: lo igual por tramos grandes y lo distinto byte a byte."""
    n = len(t)
    pos = 0
    while pos < n:
        end = min(pos + FINE, n)
        if s[pos:end] == t[pos:end]:
            em.equal(end - pos, t[pos:end] if end - pos < MIN_COPY else b"")
            pos = end
            continue
        p = pos
        while p < end:
            q = min(p + LEAF, end)
            if s[p:q] == t[p:q]:
                em.equal(q - p, t[p:q] if q - p < MIN_COPY else b"")
            else:
                i = p
                while i < q:
                    j = i
                    eq = s[i] == t[i]
                    while j < q and (s[j] == t[j]) == eq:
                        j += 1
                    if eq:
                        em.equal(j - i, t[i:j] if j - i < MIN_COPY else b"")
                    else:
                        em.different(t[i:j])
                    i = j
            p = q
        pos = end


def create_patch(source_path: str, target_path: str, patch_path: str, metadata: str = "", progress: ProgressCb = None,
                 cancel: CancelCb = None) -> Dict[str, Any]:
    """Genera ``patch_path`` para convertir ``source_path`` en ``target_path``. Devuelve tamaños y CRC32 de los tres archivos."""
    src_size, dst_size = os.path.getsize(source_path), os.path.getsize(target_path)
    src_crc = tgt_crc = 0
    with open(source_path, "rb") as fs, open(target_path, "rb") as ft, open(patch_path, "wb") as fp:
        em = _Emitter(fp, src_size, dst_size, metadata.encode("utf-8"))
        pos = 0
        while pos < dst_size:
            if cancel and cancel():
                raise BpsCancelled()
            t = ft.read(BLOCK)
            if not t:
                break
            s = fs.read(len(t)) if pos < src_size else b""
            src_crc = zlib.crc32(s, src_crc)
            tgt_crc = zlib.crc32(t, tgt_crc)
            if s == t:
                em.equal(len(t), t if len(t) < MIN_COPY else b"")
            else:
                common = len(s)
                if common:
                    _scan(em, s, t[:common])
                em.different(t[common:]) if common < len(t) else None
            pos += len(t)
            if progress:
                progress(pos / max(1, dst_size))
        # el origen puede ser más largo que el destino: su CRC cubre todos sus bytes
        for block in iter(lambda: fs.read(BLOCK), b""):
            if cancel and cancel():
                raise BpsCancelled()
            src_crc = zlib.crc32(block, src_crc)
        patch_crc = em.finish(src_crc & 0xFFFFFFFF, tgt_crc & 0xFFFFFFFF)
        size = em.size
    return {"source_size": src_size, "target_size": dst_size, "source_crc32": src_crc & 0xFFFFFFFF,
            "target_crc32": tgt_crc & 0xFFFFFFFF, "patch_size": size, "patch_crc32": patch_crc}


# ---------------------------------------------------------------- aplicación
def _zigzag(v: int) -> int:
    return -(v >> 1) if v & 1 else v >> 1


def parse_header(patch: bytes) -> Dict[str, Any]:
    """Cabecera y pie del parche; valida la firma, el largo y el CRC32 del propio parche."""
    if len(patch) < 4 + 3 + 12 or patch[:4] != MAGIC:
        raise BpsError("not_bps")
    stored = int.from_bytes(patch[-4:], "little")
    if zlib.crc32(patch[:-4]) & 0xFFFFFFFF != stored:
        raise BpsError("patch_crc")
    src_size, pos = decode_varint(patch, 4)
    dst_size, pos = decode_varint(patch, pos)
    meta_len, pos = decode_varint(patch, pos)
    if pos + meta_len > len(patch) - 12:
        raise BpsError("truncated")
    return {"source_size": src_size, "target_size": dst_size, "metadata": patch[pos:pos + meta_len], "actions_at": pos + meta_len,
            "source_crc32": int.from_bytes(patch[-12:-8], "little"), "target_crc32": int.from_bytes(patch[-8:-4], "little"),
            "patch_crc32": stored}


def apply_patch(source_path: str, patch_path: str, out_path: str, progress: ProgressCb = None, cancel: CancelCb = None,
                check_source: bool = True) -> Dict[str, Any]:
    """Aplica el parche a ``source_path`` y escribe ``out_path`` (que se borra si algo falla). Comprueba tamaño y CRC32 del origen
    antes de empezar y el CRC32 del resultado al final. Lanza ``BpsError`` (``code``: not_bps, patch_crc, truncated, source_size,
    source_crc, target_size, target_crc, bad_action) o ``BpsCancelled``."""
    with open(patch_path, "rb") as fh:
        patch = fh.read()
    head = parse_header(patch)
    if os.path.getsize(source_path) != head["source_size"]:
        raise BpsError("source_size", expected=head["source_size"], found=os.path.getsize(source_path))
    if check_source and crc32_file(source_path, cancel) != head["source_crc32"]:
        raise BpsError("source_crc")
    end = len(patch) - 12
    pos, out_pos, src_rel, tgt_rel, crc = head["actions_at"], 0, 0, 0, 0
    size = head["target_size"]
    try:
        with open(source_path, "rb") as fs, open(out_path, "w+b") as fo:
            while out_pos < size:
                if cancel and cancel():
                    raise BpsCancelled()
                if pos >= end:
                    raise BpsError("truncated")
                data, pos = decode_varint(patch, pos)
                command, length = data & 3, (data >> 2) + 1
                if out_pos + length > size:
                    raise BpsError("bad_action")
                if command == 0:                                        # SourceRead
                    fs.seek(out_pos)
                    left = length
                    while left:
                        block = fs.read(min(left, BLOCK))
                        if not block:
                            raise BpsError("bad_action")
                        fo.write(block)
                        crc = zlib.crc32(block, crc)
                        left -= len(block)
                elif command == 1:                                      # TargetRead
                    if pos + length > end:
                        raise BpsError("truncated")
                    block = patch[pos:pos + length]
                    pos += length
                    fo.write(block)
                    crc = zlib.crc32(block, crc)
                elif command == 2:                                      # SourceCopy
                    off, pos = decode_varint(patch, pos)
                    src_rel += _zigzag(off)
                    if src_rel < 0:
                        raise BpsError("bad_action")
                    fs.seek(src_rel)
                    left = length
                    while left:
                        block = fs.read(min(left, BLOCK))
                        if not block:
                            raise BpsError("bad_action")
                        fo.write(block)
                        crc = zlib.crc32(block, crc)
                        left -= len(block)
                        src_rel += len(block)
                else:                                                   # TargetCopy (puede solaparse con lo que va escribiendo)
                    off, pos = decode_varint(patch, pos)
                    tgt_rel += _zigzag(off)
                    if tgt_rel < 0 or tgt_rel >= out_pos:
                        raise BpsError("bad_action")
                    left = length
                    while left:
                        avail = out_pos + length - left - tgt_rel        # bytes ya escritos a partir de tgt_rel
                        n = min(left, avail, BLOCK)
                        cur = fo.tell()
                        fo.seek(tgt_rel)
                        block = fo.read(n)
                        fo.seek(cur)
                        if len(block) < n:
                            raise BpsError("bad_action")
                        fo.write(block)
                        crc = zlib.crc32(block, crc)
                        tgt_rel += n
                        left -= n
                out_pos += length
                if progress:
                    progress(out_pos / max(1, size))
        if pos != end:
            raise BpsError("bad_action")
        if crc & 0xFFFFFFFF != head["target_crc32"]:
            raise BpsError("target_crc")
    except BaseException:
        try:
            os.remove(out_path)
        except OSError:
            pass
        raise
    return {"target_size": size, "target_crc32": crc & 0xFFFFFFFF, "source_crc32": head["source_crc32"]}


def apply_bytes(source: bytes, patch: bytes) -> bytes:
    """Versión en memoria de ``apply_patch`` (para pruebas con vectores pequeños)."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        a, p, o = (os.path.join(d, n) for n in ("a", "p", "o"))
        with open(a, "wb") as fh:
            fh.write(source)
        with open(p, "wb") as fh:
            fh.write(patch)
        apply_patch(a, p, o)
        with open(o, "rb") as fh:
            return fh.read()
