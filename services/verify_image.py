"""Verificación de la imagen generada (sin Tkinter): se reabre la salida y se comprueba, contra la imagen de la que parte la
compilación, que es una imagen coherente y que solo cambió lo esperado.

Comprobaciones (``checks``, cada una ``{"id", "ok", ...datos}``):
- ``size``: mismo tamaño que la imagen de referencia y múltiplo de 2352 (bytes por sector del .bin crudo).
- ``sectors``: todo sector distinto de la referencia es Mode 2 Form 1 con EDC y ECC (P/Q) correctos (se recalculan y comparan).
- ``iso``: el ISO 9660 de la salida se lee y su tabla de archivos (nombre, LBA y tamaño) coincide con la de la referencia.
- ``files``: los sectores distintos pertenecen solo a SLUS, WA_MRG.MRG y SU.MRG (nada más del disco cambió) y esos tres se
  releen enteros del sistema de archivos de la salida.
- ``hash``: SHA-256 de la imagen entera (se calcula en la misma pasada).
"""
import hashlib
import os
from typing import Any, Callable, Dict, List, Optional

from core.cdrom import PS1DiscImage, encode_mode2_form1_sector

SECTOR = 2352
CHUNK_SECTORS = 3584                    # ~8 MB por lectura
EDITABLE = ("SLUS_", "SLES_", "SLPM_", "WA_MRG.MRG", "SU.MRG")
CancelCb = Optional[Callable[[], bool]]
ProgressCb = Optional[Callable[[float], None]]


class VerifyCancelled(Exception):
    pass


def _is_editable(name: str) -> bool:
    up = name.upper()
    return any(k in up for k in EDITABLE)


def _table(disc: PS1DiscImage) -> Dict[str, tuple]:
    return {k: (e.lba, e.size, e.is_dir) for k, e in disc.file_table.items()}


def verify_image(image_path: str, reference_path: str, cancel: CancelCb = None, progress: ProgressCb = None) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    size, ref_size = os.path.getsize(image_path), os.path.getsize(reference_path)
    checks.append({"id": "size", "ok": size == ref_size and size % SECTOR == 0, "size": size, "expected": ref_size})
    result: Dict[str, Any] = {"ok": False, "sha256": "", "size": size, "checks": checks}
    if not checks[0]["ok"]:
        return result
    # -- ISO 9660 de la salida frente al de la referencia
    try:
        out_disc, ref_disc = PS1DiscImage(image_path), PS1DiscImage(reference_path)
        out_t, ref_t = _table(out_disc), _table(ref_disc)
        iso_ok = out_disc.is_raw_2352 and out_t == ref_t
        checks.append({"id": "iso", "ok": iso_ok, "files": sum(1 for v in out_t.values() if not v[2])})
    except (ValueError, OSError):
        checks.append({"id": "iso", "ok": False, "files": 0})
        return result
    ranges = sorted((lba, lba + (sz + 2047) // 2048, name) for name, (lba, sz, isdir) in out_t.items() if not isdir)
    # -- barrido: hash + sectores distintos
    sha = hashlib.sha256()
    changed = bad_sectors = outside = 0
    outside_names: set = set()
    total_sectors = size // SECTOR
    done = 0
    with open(image_path, "rb") as fo, open(reference_path, "rb") as fr:
        while done < total_sectors:
            if cancel and cancel():
                raise VerifyCancelled()
            n = min(CHUNK_SECTORS, total_sectors - done)
            a, b = fo.read(n * SECTOR), fr.read(n * SECTOR)
            sha.update(a)
            if a != b:
                for i in range(n):
                    sa, sb = a[i * SECTOR:(i + 1) * SECTOR], b[i * SECTOR:(i + 1) * SECTOR]
                    if sa == sb:
                        continue
                    changed += 1
                    lba = done + i
                    enc = bytearray(sa)
                    encode_mode2_form1_sector(enc)
                    if bytes(enc) != sa or sa[:12] != sb[:12]:
                        bad_sectors += 1
                    owner = next((nm for lo, hi, nm in ranges if lo <= lba < hi), "")
                    if not owner or not _is_editable(owner):
                        outside += 1
                        outside_names.add(owner or f"LBA {lba}")
            done += n
            if progress:
                progress(done / total_sectors)
    result["sha256"] = sha.hexdigest()
    checks.append({"id": "sectors", "ok": bad_sectors == 0, "changed": changed, "bad": bad_sectors})
    # -- archivos editados releídos
    reread_ok = True
    for name in out_t:
        if not out_t[name][2] and _is_editable(name):
            try:
                reread_ok = reread_ok and len(out_disc.extract_file(name)) == out_t[name][1]
            except (ValueError, OSError, FileNotFoundError):
                reread_ok = False
    checks.append({"id": "files", "ok": outside == 0 and reread_ok, "outside": sorted(outside_names)[:5], "count": outside})
    checks.append({"id": "hash", "ok": True, "sha256": result["sha256"]})
    result["ok"] = all(c["ok"] for c in checks)
    return result
