"""Exportación del parche BPS y del manifest.json (sin Tkinter, sin red).

El parche siempre convierte la imagen BASE en la imagen generada, ambas como .bin crudo de 2352 bytes por sector (EDC/ECC
incluidos), así que quien lo aplique obtiene la ROM idéntica byte a byte. Tras crearlo se aplica a una copia temporal y se
compara con la salida: si no coincide no se publica nada.

manifest.json (datos, no texto de interfaz): ``format``, ``suite{name,version}``, ``created`` (UTC), ``base`` y ``output``
(``name, size, crc32, sha1, sha256``), ``patch`` (``name, size, crc32``) y ``output_name`` (nombre sin extensión que usará el
aplicador para el .bin/.cue). Los CRC32 van en hexadecimal de 8 dígitos.
"""
import datetime
import hashlib
import json
import os
import shutil
import tempfile
import zlib
from typing import Any, Callable, Dict, Optional

from services import bps
from services.version import SUITE_NAME, SUITE_VERSION

FORMAT = 1
MANIFEST_NAME = "manifest.json"          # nombre fijo, dentro de la carpeta <nombre>_patch
LEGACY_SUFFIX = ".manifest.json"         # nombre de las primeras versiones (<nombre>.manifest.json): todavía se acepta al leer
BLOCK = 8 << 20
CancelCb = Optional[Callable[[], bool]]
ProgressCb = Optional[Callable[[float], None]]


class PatchExportError(Exception):
    """``code``: ``verify_failed`` (el parche aplicado no reproduce la salida)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def file_info(path: str, cancel: CancelCb = None, progress: ProgressCb = None) -> Dict[str, Any]:
    """Tamaño, CRC32, SHA-1 y SHA-256 en una sola lectura."""
    sha1, sha256, crc, size = hashlib.sha1(), hashlib.sha256(), 0, os.path.getsize(path)
    done = 0
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(BLOCK), b""):
            if cancel and cancel():
                raise bps.BpsCancelled()
            sha1.update(block); sha256.update(block); crc = zlib.crc32(block, crc)
            done += len(block)
            if progress:
                progress(done / max(1, size))
    return {"size": size, "crc32": f"{crc & 0xFFFFFFFF:08x}", "sha1": sha1.hexdigest(), "sha256": sha256.hexdigest()}


def manifest_name(stem: str) -> str:
    return MANIFEST_NAME


def cue_text(bin_name: str) -> str:
    return f'FILE "{bin_name}" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n'


def build_manifest(stem: str, base_path: str, base: Dict[str, Any], output: Dict[str, Any], patch_name: str,
                   patch: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "format": FORMAT,
        "suite": {"name": SUITE_NAME, "version": SUITE_VERSION},
        "created": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "output_name": stem,
        "base": {"name": os.path.basename(base_path), **base},
        "output": {"name": stem + ".bin", **output},
        "patch": {"name": patch_name, "size": patch["patch_size"], "crc32": f"{patch['file_crc32']:08x}"},   # CRC32 del .bps entero
    }


def export_patch(base_path: str, image_path: str, out_dir: str, stem: str, cancel: CancelCb = None, progress: ProgressCb = None,
                 output_info: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Crea ``<stem>.bps`` y ``<stem>.manifest.json`` en ``out_dir`` (que debe existir) y comprueba el parche aplicándolo.

    ``progress(0..1)`` cubre las tres fases: hashes (0-.2), creación (.2-.6), comprobación (.6-1). Devuelve
    ``{patch, manifest, patch_size, manifest_data}``. Si algo falla (o se cancela) no queda ningún archivo en ``out_dir``."""
    def span(a: float, b: float) -> ProgressCb:
        return (lambda v: progress(a + (b - a) * v)) if progress else None

    patch_name = stem + ".bps"
    work = tempfile.mkdtemp(prefix=".fm_patch_", dir=out_dir)
    try:
        base_info = file_info(base_path, cancel, span(0.0, 0.1))
        out_info = output_info or file_info(image_path, cancel, span(0.1, 0.2))
        tmp_patch = os.path.join(work, patch_name)
        pinfo = bps.create_patch(base_path, image_path, tmp_patch, cancel=cancel, progress=span(0.2, 0.6))
        pinfo["file_crc32"] = bps.crc32_file(tmp_patch)
        # comprobación: el parche aplicado a la base debe dar exactamente la salida
        check = os.path.join(work, "check.bin")
        bps.apply_patch(base_path, tmp_patch, check, cancel=cancel, progress=span(0.6, 0.95), check_source=False)
        got = file_info(check, cancel)
        os.remove(check)
        if got["sha256"] != out_info["sha256"] or got["size"] != out_info["size"]:
            raise PatchExportError("verify_failed")
        manifest = build_manifest(stem, base_path, base_info, out_info, patch_name, pinfo)
        tmp_manifest = os.path.join(work, manifest_name(stem))
        with open(tmp_manifest, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, ensure_ascii=False, indent=2)
        final_patch, final_manifest = os.path.join(out_dir, patch_name), os.path.join(out_dir, manifest_name(stem))
        os.replace(tmp_patch, final_patch)
        os.replace(tmp_manifest, final_manifest)
        if progress:
            progress(1.0)
        return {"patch": final_patch, "manifest": final_manifest, "patch_size": pinfo["patch_size"], "manifest_data": manifest}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def find_manifest(patch_path: str) -> str:
    """Manifest junto al parche: ``manifest.json`` o, si no existe, el antiguo ``<nombre>.manifest.json``; "" si no hay."""
    folder, name = os.path.split(os.path.abspath(patch_path))
    for cand in (MANIFEST_NAME, os.path.splitext(name)[0] + LEGACY_SUFFIX):
        p = os.path.join(folder, cand)
        if os.path.isfile(p):
            return p
    return ""
