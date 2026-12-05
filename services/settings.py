"""Pantalla «Preferências» (sin Tkinter): estado de la ISO Vanilla recordada y textos de los avisos."""
import os
from typing import Any, Dict

from services import prefs, vanilla
from services.i18n import msg


def vanilla_status(path: str) -> Dict[str, Any]:
    """Verifica la ISO recordada con la firma de la Vanilla. ``code`` es el motivo estable de ``check_vanilla`` o ``none``."""
    if not path:
        return {"remembered": False, "path": "", "name": "", "ok": False, "code": "none", "text": ""}
    res = vanilla.check_vanilla(path)
    code = res["motivo"]
    text = str(msg("ui.prefs.verified")) if res["ok"] else str(msg(f"ui.prefs.verify_{code}"))
    return {"remembered": True, "path": path, "name": os.path.basename(path), "ok": bool(res["ok"]), "code": code, "text": text}


def reset_log_line() -> str:
    return str(msg("prefs.log_reset"))


def config_folder() -> str:
    return str(prefs.config_dir())
