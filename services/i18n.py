"""Textos de la suite por idioma (sin Tkinter): ``t("area.clave", **params)``.

- El idioma-fuente es el español (``locales/es.json``); su texto es EXACTAMENTE el que ya veía el usuario.
- Los parámetros son siempre nombrados (``{id}``, ``{name}``) y se rellenan con ``str.format``; nunca se
  concatenan frases. Una llave literal se escribe ``{{`` / ``}}`` en el catálogo.
- Un idioma sin la clave (o con la cadena vacía) cae al español y registra un aviso (logger ``fm_suite.i18n``);
  si tampoco está en español devuelve la clave (solo posible por error de programación).
- Idioma por defecto: ``es``. Se cambia con ``set_language("pt")`` o con la variable de entorno ``FM_SUITE_LANG``.
"""
import json
import logging
import os
import string
from pathlib import Path
from typing import Dict, List, Optional

SOURCE_LANG = "es"
DEFAULT_LANG = "es"
LOCALES_DIR = Path(__file__).resolve().parent.parent / "locales"
ENV_VAR = "FM_SUITE_LANG"

log = logging.getLogger("fm_suite.i18n")
_cache: Dict[str, Dict[str, str]] = {}
_warned = set()
_lang: Optional[str] = None


def load_catalog(lang: str, locales_dir: Optional[Path] = None) -> Dict[str, str]:
    """Catálogo plano ``clave -> texto`` de un idioma ({} si el archivo no existe o está vacío)."""
    path = Path(locales_dir or LOCALES_DIR) / f"{lang}.json"
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return {}
    if not raw:
        return {}
    data = json.loads(raw)
    return {str(k): str(v) for k, v in data.items()}


def _catalog(lang: str) -> Dict[str, str]:
    if lang not in _cache:
        _cache[lang] = load_catalog(lang)
    return _cache[lang]


def clear_cache() -> None:
    _cache.clear()
    _warned.clear()


def available_languages() -> List[str]:
    return sorted(p.stem for p in LOCALES_DIR.glob("*.json"))


def get_language() -> str:
    global _lang
    if _lang is None:
        _lang = (os.environ.get(ENV_VAR) or DEFAULT_LANG).strip().lower() or DEFAULT_LANG
    return _lang


def set_language(lang: Optional[str]) -> str:
    """Cambia el idioma activo (None o vacío = el por defecto). Devuelve el idioma activo."""
    global _lang
    _lang = (lang or DEFAULT_LANG).strip().lower() or DEFAULT_LANG
    return _lang


def placeholders(text: str) -> List[str]:
    """Nombres de parámetros de una cadena de catálogo (``{id:03d}`` -> ``id``), en orden y sin repetir."""
    out: List[str] = []
    for _lit, field, _spec, _conv in string.Formatter().parse(text):
        if field is None:
            continue
        name = field.split(".")[0].split("[")[0]
        if name not in out:
            out.append(name)
    return out


def has_key(key: str, lang: str = SOURCE_LANG) -> bool:
    return bool(_catalog(lang).get(key))


def _warn_once(lang: str, key: str, fallback: str) -> None:
    if (lang, key) not in _warned:
        _warned.add((lang, key))
        log.warning("i18n: falta la clave %r en %r; se usa %s", key, lang, fallback)


def t(key: str, /, **params) -> str:
    """Texto de ``key`` en el idioma activo, con ``params`` aplicados.

    Si el idioma activo no tiene la clave (o la deja vacía) se usa el español y se registra UN aviso por
    (idioma, clave); si tampoco existe en español se registra el aviso y se devuelve la clave (solo error de
    programación: los tests impiden que ocurra)."""
    lang = get_language()
    text = _catalog(lang).get(key)
    if not text:
        text = _catalog(SOURCE_LANG).get(key)
        if lang != SOURCE_LANG:
            _warn_once(lang, key, "español" if text else "la propia clave")
        elif not text:
            _warn_once(lang, key, "la propia clave")
    if not text:
        return key
    return text.format(**params) if params or "{" in text else text


class Msg(str):
    """Texto ya traducido que además recuerda su ``code`` y ``params``.

    Es un ``str`` de verdad (se puede mostrar, comparar y concatenar sin cambios), así que la GUI actual no nota
    la diferencia; una UI nueva puede leer ``.code`` / ``.params`` y traducir por su cuenta."""
    code: str
    params: dict

    def __new__(cls, code: str = "", params: Optional[dict] = None):
        params = dict(params or {})
        self = super().__new__(cls, t(code, **params))
        self.code = code
        self.params = params
        return self

    def __reduce__(self):
        return (Msg, (self.code, self.params))


def msg(key: str, /, **params) -> Msg:
    """Como ``t`` pero devuelve un ``Msg`` (``str`` con código y parámetros)."""
    return Msg(key, params)
