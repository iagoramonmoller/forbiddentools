"""Pantalla «Motor e recompensas» (sin Tkinter): multiplicador de drops de la sesión.

x1 = juego original (no se instala el motor); de x2 a x100 se instala el motor multi-drop de la suite.
El valor se guarda crudo en ``options.drop_multiplier`` (como lo escribe el usuario) y se valida al leerlo.
"""
from typing import Any, Dict, Optional

from services.i18n import msg

PRESETS = (1, 2, 5, 10, 15, 50, 100)
MIN_MULTIPLIER = 1
MAX_MULTIPLIER = 100


def parse_multiplier(raw: Any) -> Optional[int]:
    """Entero entre 1 y 100 o None si el texto no es un multiplicador válido (acepta «x5» y espacios)."""
    text = str(raw).strip().lower().lstrip("x").strip()
    if not text.isdigit():
        return None
    value = int(text)
    return value if MIN_MULTIPLIER <= value <= MAX_MULTIPLIER else None


def info(options) -> Dict[str, Any]:
    value = parse_multiplier(options.drop_multiplier)
    return {
        "raw": str(options.drop_multiplier),
        "value": value,
        "valid": value is not None,
        "installs_engine": bool(value and value > 1),
        "presets": list(PRESETS),
    }


def set_multiplier(options, raw: Any) -> Dict[str, Any]:
    """Guarda el multiplicador. Un valor inválido NO cambia la opción y devuelve el error traducido."""
    value = parse_multiplier(raw)
    if value is None:
        res = info(options)
        res.update(ok=False, error=str(msg("engine.multiplier_range", min=MIN_MULTIPLIER, max=MAX_MULTIPLIER)))
        return res
    options.drop_multiplier = str(value)
    res = info(options)
    res.update(ok=True, error="")
    return res


def log_line(value: int) -> str:
    return str(msg("engine.log_multiplier", value=value))
