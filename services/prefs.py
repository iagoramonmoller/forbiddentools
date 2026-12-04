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
DEFAULTS: Dict[str, Any] = {"language": "pt", "theme": "light"}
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
    return prefs


def save_prefs(**changes: Any) -> Dict[str, Any]:
    """Actualiza (y valida) idioma/tema y escribe el archivo. Devuelve las preferencias resultantes."""
    prefs = load_prefs()
    if "language" in changes:
        if changes["language"] not in LANGUAGES:
            raise ValueError(f"idioma no soportado: {changes['language']!r}")
        prefs["language"] = changes["language"]
    if "theme" in changes:
        if changes["theme"] not in THEMES:
            raise ValueError(f"tema no soportado: {changes['theme']!r}")
        prefs["theme"] = changes["theme"]
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return prefs
