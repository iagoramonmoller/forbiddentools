"""Pantalla «Zona de perigo» (sin Tkinter): opciones avanzadas sin verificación en juego."""
from typing import Any, Dict

from services.i18n import msg

STARCHIP_MAX = 0x7FFF


def _starchip_value(raw: Any):
    text = str(raw).strip() or "0"
    if not text.isdigit() or int(text) > STARCHIP_MAX:
        return None
    return int(text)


def info(options) -> Dict[str, Any]:
    value = _starchip_value(options.starchip_bonus)
    return {
        "starchip_enabled": bool(value),
        "starchip_value": str(options.starchip_bonus),
        "starchip_valid": value is not None,
        "starchip_max": STARCHIP_MAX,
        "allow_8bit": bool(options.allow_8bit),
    }


def set_starchip(options, enabled: bool, raw: Any) -> Dict[str, Any]:
    """Activa o apaga el bono de starchips. Apagado guarda 0; un valor fuera de 0..32767 no cambia nada."""
    if not enabled:
        options.starchip_bonus = "0"
        res = info(options)
        res.update(ok=True, error="")
        return res
    value = _starchip_value(raw)
    if value is None:
        res = info(options)
        res.update(ok=False, error=str(msg("danger.starchip_range", max=STARCHIP_MAX)))
        return res
    options.starchip_bonus = str(value)
    res = info(options)
    res.update(ok=True, error="")
    return res


def set_allow_8bit(options, allow: bool) -> Dict[str, Any]:
    options.allow_8bit = bool(allow)
    res = info(options)
    res.update(ok=True, error="")
    return res


def starchip_log_line(value: Any) -> str:
    return str(msg("danger.log_starchip", value=value))


def bits8_log_line(allow: bool) -> str:
    return str(msg("danger.log_8bit", state=msg("danger.state_on" if allow else "danger.state_off")))
