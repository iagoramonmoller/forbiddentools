"""Texto del núcleo (``core/``, en español fijo) -> idioma de la interfaz.

El núcleo no se toca: sus avisos y errores se reconocen aquí por patrón (regex) y se muestran con una clave ``t()`` de los
tres catálogos. Lo que no case se devuelve tal cual (``mapped`` False) y queda listado en docs/GERACAO_MENSAGENS_NAO_MAPEADAS.md.
Los patrones del builder y del conversor de la pantalla inicial están en core_patterns.json; el resto (proyecto, conversores,
motor), en la sección «core» del mismo JSON; core_text_table.py solo lista sus claves."""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Iterable, List

from services.core_text_table import KEYS  # noqa: F401  (claves usadas: ver el docstring del módulo)
from services.i18n import msg

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "core_patterns.json"), encoding="utf-8") as _fh:
    _PATTERNS = json.load(_fh)
WARNINGS = tuple((p, k, tuple(n)) for p, k, n in _PATTERNS["warnings"])
TITLE_DETAILS = tuple((p, k, tuple(n)) for p, k, n in _PATTERNS["title_details"])
ERRORS = tuple((p, k, tuple(n)) for p, k, n in _PATTERNS["errors"])
EXTRA_TABLE = tuple((p, k, tuple(n)) for p, k, n in _PATTERNS["core"])
# Una entrada por clave con la llamada literal a msg(): así el catálogo sabe qué claves usa el código.
_RENDER = {
    "gen.warn_danger_import": lambda p: msg("gen.warn_danger_import", **p),
    "gen.warn_danger_starchip": lambda p: msg("gen.warn_danger_starchip", **p),
    "gen.warn_danger_8bit": lambda p: msg("gen.warn_danger_8bit", **p),
    "gen.warn_engine_unknown": lambda p: msg("gen.warn_engine_unknown", **p),
    "gen.warn_arena_remove": lambda p: msg("gen.warn_arena_remove", **p),
    "gen.warn_arena_busy": lambda p: msg("gen.warn_arena_busy", **p),
    "gen.warn_engine_conflict": lambda p: msg("gen.warn_engine_conflict", **p),
    "gen.warn_validation": lambda p: msg("gen.warn_validation", **p),
    "gen.warn_wa_tile": lambda p: msg("gen.warn_wa_tile", **p),
    "gen.warn_title": lambda p: msg("gen.warn_title", **p),
    "gen.warn_title_bg": lambda p: msg("gen.warn_title_bg", **p),
    "gen.title_lost": lambda p: msg("gen.title_lost", **p),
    "gen.title_colors_tile": lambda p: msg("gen.title_colors_tile", **p),
    "gen.title_colors": lambda p: msg("gen.title_colors", **p),
    "gen.title_transparent": lambda p: msg("gen.title_transparent", **p),
    "gen.title_seam": lambda p: msg("gen.title_seam", **p),
    "gen.title_dark": lambda p: msg("gen.title_dark", **p),
    "gen.title_saturate": lambda p: msg("gen.title_saturate", **p),
    "gen.err_disk": lambda p: msg("gen.err_disk", **p),
    "gen.err_validation": lambda p: msg("gen.err_validation", **p),
    "gen.err_no_su": lambda p: msg("gen.err_no_su", **p),
}
# Todo lo que pueda llegar a un aviso o error: se prueba en este orden (el primero que case gana).
ALL = WARNINGS + ERRORS + TITLE_DETAILS + EXTRA_TABLE
_DETAIL = TITLE_DETAILS + EXTRA_TABLE        # detalle de «Pantalla inicial: …» / «Fondo del título: …»
_REASON = EXTRA_TABLE                        # motivo de una EngineConflictError dentro de «El motor … NO se aplicó»


def _params(names, groups) -> Dict[str, Any]:
    return {n: g for n, g in zip(names, groups) if n != "_"}


def translate(text: str, table=None) -> Dict[str, Any]:
    """Texto de un aviso/error del núcleo en el idioma activo. ``mapped`` False = patrón desconocido (se deja el original).

    Los avisos del conversor de la pantalla inicial llevan un prefijo y un detalle: el prefijo siempre se traduce y el
    detalle solo si se conoce (si no, ``mapped`` es False y el detalle queda tal cual). Lo mismo con el motivo de un
    conflicto de motor. ``table`` None = todos los patrones conocidos."""
    raw = str(text)
    for pattern, key, names in (ALL if table is None else table):
        m = re.match(pattern, raw)
        if not m:
            continue
        params = _params(names, m.groups())
        mapped = True
        if key in ("gen.warn_title", "gen.warn_title_bg"):
            inner = translate(params["detail"], _DETAIL)
            params["detail"], mapped = inner["text"], inner["mapped"]
        elif key == "gen.warn_engine_conflict":
            inner = translate(params["reason"], _REASON)
            params["reason"], mapped = inner["text"], inner["mapped"]
        render = _RENDER.get(key)
        return {"text": str(render(params) if render else msg(key, **params)), "raw": raw, "mapped": mapped}
    return {"text": raw, "raw": raw, "mapped": False}


def translate_error(text: str) -> Dict[str, Any]:
    return translate(text, ERRORS + EXTRA_TABLE)


def local(text: Any) -> str:
    """Texto del núcleo listo para mostrar (idioma activo; si no hay patrón, el original)."""
    return translate(str(text))["text"]


def local_all(items: Iterable[Any]) -> List[str]:
    return [local(i) for i in items]


def unmapped(items: Iterable[Any]) -> List[str]:
    """Textos del núcleo que ningún patrón reconoce (para listarlos y para el test de «sin español en pantalla»)."""
    return [str(i) for i in items if not translate(str(i))["mapped"]]
