"""Registro de la sesión (sin Tkinter): entradas con hora y nivel, filtro por nivel y texto, y volcado a texto plano.

Los niveles son códigos estables (``info`` | ``warn`` | ``error``); las etiquetas que ve el usuario salen del catálogo.
"""
import datetime
from dataclasses import dataclass
from typing import Callable, List, Optional

from services.i18n import msg

LEVELS = ("info", "warn", "error")


@dataclass
class Entry:
    time: str
    level: str
    text: str


def level_label(level: str) -> str:
    """Etiqueta corta del nivel en el idioma activo (INFO / AVISO / ERRO ...)."""
    if level == "warn":
        return str(msg("logbook.level_warn"))
    if level == "error":
        return str(msg("logbook.level_error"))
    return str(msg("logbook.level_info"))


class LogBook:
    def __init__(self, clock: Optional[Callable[[], datetime.datetime]] = None):
        self._entries: List[Entry] = []
        self._clock = clock or datetime.datetime.now

    def add(self, text: str, level: str = "info") -> Entry:
        if level not in LEVELS:
            level = "info"
        entry = Entry(self._clock().strftime("%H:%M:%S"), level, str(text))
        self._entries.append(entry)
        return entry

    def clear(self) -> None:
        self._entries.clear()

    def __len__(self) -> int:
        return len(self._entries)

    def entries(self, level: Optional[str] = None, query: str = "") -> List[Entry]:
        """Entradas filtradas: ``level`` exacto (None = todas) y ``query`` como subcadena sin distinguir mayúsculas."""
        q = (query or "").strip().lower()
        return [e for e in self._entries
                if (not level or e.level == level) and (not q or q in e.text.lower())]

    def as_text(self, level: Optional[str] = None, query: str = "") -> str:
        """Texto plano para copiar o guardar en un .log: ``HH:MM:SS  NIVEL  mensaje`` por línea."""
        return "\n".join(f"{e.time}  {level_label(e.level)}  {e.text}" for e in self.entries(level, query))
