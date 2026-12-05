"""Pantalla «Preferências» (sin Tkinter): estado de la ISO Vanilla recordada y textos de los avisos."""
import os
from typing import Any, Dict

from services import prefs, vanilla
from services.i18n import msg


def _verify_message(code: str):
    return {
        "ok": lambda: msg("ui.prefs.verified"),
        "not_found": lambda: msg("ui.prefs.verify_not_found"),
        "not_an_image": lambda: msg("ui.prefs.verify_not_an_image"),
        "missing_files": lambda: msg("ui.prefs.verify_missing_files"),
        "not_vanilla": lambda: msg("ui.prefs.verify_not_vanilla"),
    }.get(code, lambda: msg("ui.prefs.verify_read_error"))()


def vanilla_status(path: str) -> Dict[str, Any]:
    """Verifica la ISO recordada con la firma de la Vanilla. ``code`` es el motivo estable de ``check_vanilla`` o ``none``."""
    if not path:
        return {"remembered": False, "path": "", "name": "", "ok": False, "code": "none", "text": ""}
    res = vanilla.check_vanilla(path)
    code = res["motivo"]
    text = str(_verify_message(code))
    return {"remembered": True, "path": path, "name": os.path.basename(path), "ok": bool(res["ok"]), "code": code, "text": text}


def reset_log_line() -> str:
    return str(msg("prefs.log_reset"))


def config_folder() -> str:
    return str(prefs.config_dir())
