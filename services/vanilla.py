"""Validación de la base: ¿la imagen cargada es la Vanilla de SLUS-01411? (sin Tkinter, datos puros).

Firma estable = SHA-256 de tres ARCHIVOS leídos del sistema de archivos ISO 9660 del disco (no del .bin entero, para no
depender del layout de pistas/subcanales del volcado): ``SLUS_014.11``, ``DATA/WA_MRG.MRG`` y ``DATA/SU.MRG``.
La firma combinada es el SHA-256 de la concatenación de los tres digests binarios, en ese orden. Ver docs/VANILLA_FIRMA.md.

``check_vanilla(path)`` devuelve ``{ok, esperado, encontrado, motivo}``:
- ``ok``: True si la firma combinada está en ``VANILLA_SIGNATURES``.
- ``esperado``: lista de firmas combinadas válidas (hoy una; puede haber más de una Vanilla/dump válida).
- ``encontrado``: ``{"firma", "slus", "wa", "su"}`` de la imagen (None si no se pudo leer).
- ``motivo``: código estable para que la UI lo traduzca: ``ok``, ``not_found``, ``not_an_image``, ``missing_files``,
  ``not_vanilla``, ``read_error``.
"""
import hashlib
import os
from typing import Any, Dict, List, Optional

# Firmas combinadas de las Vanilla válidas (SLUS-01411, NTSC-U). Agregar aquí otro dump verificado si aparece.
VANILLA_SIGNATURES: List[str] = [
    "b754384147227690ed60a1cd21ac5981400f9fc61b41e8f916a38559de78a921",
]

ENV_VANILLA = "FM_VANILLA_IMG"
MOTIVOS = ("ok", "not_found", "not_an_image", "missing_files", "not_vanilla", "read_error")


def _sha(data: bytes) -> str:
    return hashlib.sha256(bytes(data)).hexdigest()


def combine(slus: str, wa: str, su: str) -> str:
    return hashlib.sha256(bytes.fromhex(slus) + bytes.fromhex(wa) + bytes.fromhex(su)).hexdigest()


def _find(disc, needle: str) -> Optional[str]:
    for k in disc.file_table:
        if needle in k.upper():
            return k
    return None


def compute_signature(path: str) -> Dict[str, str]:
    """Firma de la imagen. Lanza ``ValueError`` si no es una imagen PS1 o le faltan los archivos, ``OSError`` si no se lee."""
    from core.cdrom import PS1DiscImage
    disc = PS1DiscImage(path)
    slus_k = next((k for k in disc.file_table if any(x in k.upper() for x in ("SLUS_", "SLES_", "SLPM_"))), None)
    wa_k, su_k = _find(disc, "WA_MRG.MRG"), _find(disc, "SU.MRG")
    if not (slus_k and wa_k and su_k):
        raise FileNotFoundError("missing_files")
    slus, wa, su = _sha(disc.extract_file(slus_k)), _sha(disc.extract_file(wa_k)), _sha(disc.extract_file(su_k))
    return {"firma": combine(slus, wa, su), "slus": slus, "wa": wa, "su": su}


def check_vanilla(path: str, signatures: Optional[List[str]] = None) -> Dict[str, Any]:
    esperado = list(VANILLA_SIGNATURES if signatures is None else signatures)
    res: Dict[str, Any] = {"ok": False, "esperado": esperado, "encontrado": None, "motivo": "read_error"}
    if not path or not os.path.isfile(path):
        res["motivo"] = "not_found"
        return res
    try:
        found = compute_signature(path)
    except FileNotFoundError:
        res["motivo"] = "missing_files"
        return res
    except ValueError:  # cabecera ISO 9660 inválida: no es una imagen de PS1
        res["motivo"] = "not_an_image"
        return res
    except Exception:  # lectura truncada u otro error de disco
        res["motivo"] = "read_error"
        return res
    res["encontrado"] = found
    res["ok"] = found["firma"] in esperado
    res["motivo"] = "ok" if res["ok"] else "not_vanilla"
    return res
