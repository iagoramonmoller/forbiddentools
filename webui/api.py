"""Puente js_api: métodos finos sobre ``services/`` (datos simples de entrada y salida, sin objetos Tk).

pywebview expone cada método público como ``window.pywebview.api.<método>()`` (promesa en JS).
El progreso hacia la página se envía con ``window.evaluate_js`` (``emit``)."""
import json
import os
from typing import Any, Callable, Dict, List, Optional

from services import i18n, prefs
from services.session import SuiteSession

MODULES_ALWAYS_OPEN = ("project", "preferences", "log")


class Api:
    def __init__(self, session: Optional[SuiteSession] = None):
        self._session = session or SuiteSession()
        self._window = None
        self._log: List[str] = []
        p = prefs.load_prefs()
        self._language = p["language"]
        self._theme = p["theme"]
        i18n.set_language(self._language)

    # ------------------------------------------------------------------ interno
    def attach_window(self, window) -> None:
        self._window = window

    def emit(self, event: str, payload: Any = None) -> None:
        """Avisa a la página (``window.onBackendEvent(event, payload)``); sin ventana no hace nada."""
        if self._window is None:
            return
        self._window.evaluate_js(f"window.onBackendEvent && window.onBackendEvent({json.dumps(event)}, {json.dumps(payload)})")

    def _log_line(self, text: str) -> None:
        self._log.append(str(text))
        self.emit("log", str(text))

    # ------------------------------------------------------------------ estado y preferencias
    def get_state(self) -> Dict[str, Any]:
        s = self._session
        return {
            "iso_loaded": s.base_ready(),
            "iso_path": s.base_iso_path or "",
            "language": self._language,
            "theme": self._theme,
            "languages": list(prefs.LANGUAGES),
            "themes": list(prefs.THEMES),
            "always_open": list(MODULES_ALWAYS_OPEN),
        }

    def set_language(self, lang: str) -> Dict[str, Any]:
        self._language = prefs.save_prefs(language=lang)["language"]
        i18n.set_language(self._language)
        return self.get_state()

    def set_theme(self, theme: str) -> Dict[str, Any]:
        self._theme = prefs.save_prefs(theme=theme)["theme"]
        return self.get_state()

    def get_texts(self, locale: Optional[str] = None) -> Dict[str, str]:
        """Catálogo plano ``clave -> texto`` del idioma pedido, con respaldo en español clave a clave."""
        lang = locale or self._language
        texts = dict(i18n.load_catalog(i18n.SOURCE_LANG))
        if lang != i18n.SOURCE_LANG:
            texts.update({k: v for k, v in i18n.load_catalog(lang).items() if v})
        return texts

    # ------------------------------------------------------------------ sesión (lectura de services)
    def get_session_summary(self) -> Dict[str, Any]:
        s = self._session
        return {
            "iso_loaded": s.base_ready(),
            "iso_name": os.path.basename(s.base_iso_path) if s.base_iso_path else "",
            "cards": len(s.card_db.cards),
            "fusions": len(s.fusion_db.fusions),
            "duelists": len(s.drop_db.duelists),
            "default_output_name": s.default_output_name(),
        }

    def load_base(self, path: str) -> Dict[str, Any]:
        """Carga la ISO Vanilla con ``SuiteSession.load_base`` (bloquea hasta terminar) y devuelve el resumen."""
        res = self._session.load_base(path, log_cb=self._log_line)
        summary = self.get_session_summary()
        summary["ok"] = True
        summary["result"] = {k: v for k, v in getattr(res, "__dict__", {}).items() if isinstance(v, (int, str, bool))}
        self.emit("state", self.get_state())
        return summary

    def choose_base_iso(self) -> Optional[Dict[str, Any]]:
        """Abre el selector de archivos del sistema y carga la ISO elegida (None si se cancela)."""
        if self._window is None:
            return None
        import webview
        picked = self._window.create_file_dialog(webview.OPEN_DIALOG, file_types=("Disc images (*.iso;*.bin;*.img)", "All files (*.*)"))
        if not picked:
            return None
        return self.load_base(picked[0])

    def get_log(self) -> List[str]:
        return list(self._log)
