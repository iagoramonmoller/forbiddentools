"""Lógica del aplicador de parches (sin Tkinter, sin red): carga del parche y manifest, comprobación de la imagen base y aplicación.

Todos los resultados son datos simples con un ``code`` estable; ``describe(code, **params)`` los convierte en texto del idioma activo.
"""
import json
import os
import shutil
import zlib
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from services import bps, patchexport
from services.i18n import t

CancelCb = Optional[Callable[[], bool]]
ProgressCb = Optional[Callable[[float], None]]
FREE_MARGIN = 64 << 20


class PackError(Exception):
    """El parche o su manifest no sirven. ``code``: no_patch, no_manifest, bad_manifest, patch_changed, not_bps."""

    def __init__(self, code: str, **params: Any):
        super().__init__(code)
        self.code, self.params = code, params


@dataclass
class Pack:
    patch_path: str
    manifest_path: str
    manifest: Dict[str, Any]

    @property
    def name(self) -> str:
        return str(self.manifest["output_name"])

    @property
    def base_size(self) -> int:
        return int(self.manifest["base"]["size"])

    @property
    def output_size(self) -> int:
        return int(self.manifest["output"]["size"])


def find_patches(folder: str) -> List[str]:
    """Archivos .bps de una carpeta (el aplicador busca junto a su propio .exe)."""
    try:
        return sorted(os.path.join(folder, n) for n in os.listdir(folder) if n.lower().endswith(".bps"))
    except OSError:
        return []


def load_pack(patch_path: str) -> Pack:
    if not patch_path or not os.path.isfile(patch_path):
        raise PackError("no_patch")
    mpath = patchexport.find_manifest(patch_path)
    if not mpath:
        raise PackError("no_manifest")
    try:
        with open(mpath, encoding="utf-8") as fh:
            m = json.load(fh)
        for sect in ("base", "output"):
            for key in ("size", "crc32", "sha1", "sha256"):
                m[sect][key]
        m["output_name"], m["patch"]["crc32"], m["patch"]["size"]
        int(m["base"]["size"]), int(m["output"]["size"])
        if not isinstance(m["output_name"], str) or not m["output_name"] or os.path.basename(m["output_name"]) != m["output_name"]:
            raise ValueError("output_name")
    except (OSError, ValueError, KeyError, TypeError):
        raise PackError("bad_manifest")
    with open(patch_path, "rb") as fh:
        data = fh.read()
    if data[:4] != bps.MAGIC:
        raise PackError("not_bps")
    if len(data) != int(m["patch"]["size"]) or f"{zlib.crc32(data) & 0xFFFFFFFF:08x}" != str(m["patch"]["crc32"]).lower():
        raise PackError("patch_changed")
    return Pack(patch_path, mpath, m)


def inspect_base(pack: Pack, path: str, cancel: CancelCb = None, progress: ProgressCb = None) -> Dict[str, Any]:
    """¿Es ``path`` la imagen base del parche? ``{"ok", "code", ...}``; code: ok, not_found, iso_2048, size, hash, already_patched."""
    if not path or not os.path.isfile(path):
        return {"ok": False, "code": "not_found"}
    size, expected = os.path.getsize(path), pack.base_size
    if size != expected:
        if size % 2048 == 0 and size // 2048 == expected // 2352 and expected % 2352 == 0:
            return {"ok": False, "code": "iso_2048", "size": size, "expected": expected}
        return {"ok": False, "code": "size", "size": size, "expected": expected}
    info = patchexport.file_info(path, cancel, progress)
    base, out = pack.manifest["base"], pack.manifest["output"]
    if info["sha256"] == out["sha256"].lower():
        return {"ok": False, "code": "already_patched"}
    if (info["crc32"], info["sha1"], info["sha256"]) != (base["crc32"].lower(), base["sha1"].lower(), base["sha256"].lower()):
        return {"ok": False, "code": "hash", "found": info["crc32"], "expected": base["crc32"].lower()}
    return {"ok": True, "code": "ok", "sha256": info["sha256"]}


def output_files(pack: Pack, out_dir: str) -> Dict[str, str]:
    return {"bin": os.path.join(out_dir, pack.name + ".bin"), "cue": os.path.join(out_dir, pack.name + ".cue")}


def existing_outputs(pack: Pack, out_dir: str) -> List[str]:
    return [os.path.basename(p) for p in output_files(pack, out_dir).values() if os.path.exists(p)]


def apply_pack(pack: Pack, base_path: str, out_dir: str, cancel: CancelCb = None, progress: ProgressCb = None) -> Dict[str, Any]:
    """Aplica el parche: escribe ``<nombre>.bin`` (vía ``.part``) y ``<nombre>.cue`` en ``out_dir`` y comprueba el SHA-256 del resultado.

    Devuelve ``{"ok", "code", ...}``; code: ok, disk, cancelled, patch_error (``detail``), result_mismatch, write_error (``detail``)."""
    files = output_files(pack, out_dir)
    try:
        os.makedirs(out_dir, exist_ok=True)
        free = shutil.disk_usage(out_dir).free
    except OSError as exc:
        return {"ok": False, "code": "write_error", "detail": str(exc)}
    need = pack.output_size + FREE_MARGIN
    if free < need:
        return {"ok": False, "code": "disk", "free": free, "need": need}
    part = files["bin"] + ".part"
    try:
        bps.apply_patch(base_path, pack.patch_path, part, progress=(lambda f: progress(f * 0.85)) if progress else None, cancel=cancel,
                        check_source=False)
        got = patchexport.file_info(part, cancel, (lambda f: progress(0.85 + f * 0.15)) if progress else None)
        out = pack.manifest["output"]
        if got["sha256"] != out["sha256"].lower() or got["size"] != pack.output_size:
            os.remove(part)
            return {"ok": False, "code": "result_mismatch", "found": got["sha256"], "expected": out["sha256"].lower()}
        os.replace(part, files["bin"])
        with open(files["cue"], "w", encoding="utf-8") as fh:
            fh.write(patchexport.cue_text(os.path.basename(files["bin"])))
    except bps.BpsCancelled:
        _drop(part)
        return {"ok": False, "code": "cancelled"}
    except bps.BpsError as exc:
        _drop(part)
        return {"ok": False, "code": "patch_error", "detail": exc.code}
    except OSError as exc:
        _drop(part)
        return {"ok": False, "code": "write_error", "detail": str(exc)}
    return {"ok": True, "code": "ok", "bin": files["bin"], "cue": files["cue"], "sha256": got["sha256"]}


def _drop(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _mb(n: int) -> str:
    return f"{n / (1 << 20):,.0f}"


def describe(code: str, **p: Any) -> str:
    """Texto del idioma activo para un código de ``PackError``, ``inspect_base`` o ``apply_pack`` (claves literales: ver locales)."""
    table = {
        "no_patch": lambda: t("patcher.err_no_patch"),
        "no_manifest": lambda: t("patcher.err_no_manifest"),
        "bad_manifest": lambda: t("patcher.err_bad_manifest"),
        "not_bps": lambda: t("patcher.err_not_bps"),
        "patch_changed": lambda: t("patcher.err_patch_changed"),
        "not_found": lambda: t("patcher.err_not_found"),
        "iso_2048": lambda: t("patcher.err_iso_2048"),
        "size": lambda: t("patcher.err_size", size=f"{p.get('size', 0):,}", expected=f"{p.get('expected', 0):,}"),
        "hash": lambda: t("patcher.err_hash", found=p.get("found", ""), expected=p.get("expected", "")),
        "already_patched": lambda: t("patcher.err_already_patched"),
        "ok": lambda: t("patcher.base_ok"),
        "disk": lambda: t("patcher.err_disk", free=_mb(p.get("free", 0)), need=_mb(p.get("need", 0))),
        "cancelled": lambda: t("patcher.cancelled"),
        "patch_error": lambda: t("patcher.err_patch_error", detail=p.get("detail", "")),
        "result_mismatch": lambda: t("patcher.err_result_mismatch"),
        "write_error": lambda: t("patcher.err_write", detail=p.get("detail", "")),
    }
    return table.get(code, lambda: code)()
