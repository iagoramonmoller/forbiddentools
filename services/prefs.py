"""Preferencias del usuario (idioma y tema), fuera del .fmproj y sin Tkinter.

Se guardan en un JSON en la carpeta de datos del usuario del sistema (``%APPDATA%\\ForbiddenTools`` en Windows,
``~/Library/Application Support/ForbiddenTools`` en macOS, ``$XDG_CONFIG_HOME/ForbiddenTools`` en Linux).
La variable de entorno ``FM_SUITE_CONFIG_DIR`` fuerza otra carpeta (tests).
"""
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict

APP_DIR_NAME = "ForbiddenTools"
FILE_NAME = "config.json"
LANGUAGES = ("pt", "en", "es")
THEMES = ("light", "dark")
# Geración: carpeta de salida por defecto ("" = la carpeta de la ISO original), exportar el parche BPS por defecto, incluir el
# aplicador junto al parche, comprobar la firma de la base antes de generar y verificar la imagen al terminar.
GEN_DEFAULTS: Dict[str, Any] = {"gen_folder": "", "gen_write_image": True, "gen_write_iso": True, "gen_write_changelog": True,
                                "gen_export_patch": False, "gen_include_patcher": True, "gen_save_project": False,
                                "gen_verify_before": True, "gen_verify_after": True}
# Atualizações: conferir no início (no máximo uma vez por dia) e quando foi a última conferência (segundos desde a época).
UPDATE_DEFAULTS: Dict[str, Any] = {"update_check_on_start": True, "update_last_check": 0}
_EXTRA_DEFAULTS: Dict[str, Any] = {**GEN_DEFAULTS, **UPDATE_DEFAULTS}
DEFAULTS: Dict[str, Any] = {"language": "pt", "theme": "light", "remember_session": True, "last_iso": "", **_EXTRA_DEFAULTS}
_ALWAYS_SAVED = ("language", "theme")   # las demás claves solo se escriben cuando se cambian
ENV_DIR = "FM_SUITE_CONFIG_DIR"


def config_dir() -> Path:
    forced = os.environ.get(ENV_DIR)
    if forced:
        return Path(forced)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / APP_DIR_NAME


def config_path() -> Path:
    return config_dir() / FILE_NAME


def load_prefs() -> Dict[str, Any]:
    """Preferencias guardadas con valores por defecto; un archivo ausente o roto devuelve los valores por defecto."""
    prefs = dict(DEFAULTS)
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return prefs
    if isinstance(data, dict):
        if data.get("language") in LANGUAGES:
            prefs["language"] = data["language"]
        if data.get("theme") in THEMES:
            prefs["theme"] = data["theme"]
        if isinstance(data.get("remember_session"), bool):
            prefs["remember_session"] = data["remember_session"]
        if isinstance(data.get("last_iso"), str):
            prefs["last_iso"] = data["last_iso"]
        for key, default in _EXTRA_DEFAULTS.items():
            if isinstance(data.get(key), type(default)):
                prefs[key] = data[key]
    return prefs


def _stored() -> Dict[str, Any]:
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_prefs(**changes: Any) -> Dict[str, Any]:
    """Actualiza (y valida) idioma, tema, «recordar sesión», última ISO y las preferencias de generación (``gen_*``), y escribe el archivo. Devuelve las preferencias resultantes."""
    prefs = load_prefs()
    if "language" in changes:
        if changes["language"] not in LANGUAGES:
            raise ValueError(f"idioma no soportado: {changes['language']!r}")
        prefs["language"] = changes["language"]
    if "theme" in changes:
        if changes["theme"] not in THEMES:
            raise ValueError(f"tema no soportado: {changes['theme']!r}")
        prefs["theme"] = changes["theme"]
    if "remember_session" in changes:
        if not isinstance(changes["remember_session"], bool):
            raise ValueError(f"remember_session={changes['remember_session']!r}")
        prefs["remember_session"] = changes["remember_session"]
    if "last_iso" in changes:
        if not isinstance(changes["last_iso"], str):
            raise ValueError(f"last_iso={changes['last_iso']!r}")
        prefs["last_iso"] = changes["last_iso"]
    for key, default in _EXTRA_DEFAULTS.items():
        if key in changes:
            if not isinstance(changes[key], type(default)):
                raise ValueError(f"{key}={changes[key]!r}")
            prefs[key] = changes[key]
    stored = _stored()
    to_write = {k: prefs[k] for k in _ALWAYS_SAVED}
    for k in ("remember_session", "last_iso", *_EXTRA_DEFAULTS):
        if k in stored or k in changes:
            to_write[k] = prefs[k]
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(to_write, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return prefs


def reset_prefs() -> Dict[str, Any]:
    """Apaga el archivo de preferencias (vuelven los valores por defecto) y devuelve las preferencias resultantes."""
    try:
        config_path().unlink()
    except FileNotFoundError:
        pass
    return load_prefs()
