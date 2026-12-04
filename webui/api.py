"""Puente js_api: métodos finos sobre ``services/`` (datos simples de entrada y salida, sin objetos Tk).

pywebview expone cada método público como ``window.pywebview.api.<método>()`` (promesa en JS).
El progreso hacia la página se envía con ``window.evaluate_js`` (``emit``)."""
import json
import os
import re
import threading
from typing import Any, Callable, Dict, List, Optional

from services import i18n, prefs
from services.project_flow import ProjectFlow, file_types
from services.session import SuiteSession

MODULES_ALWAYS_OPEN = ("project", "preferences", "log")


class Api:
    def __init__(self, session: Optional[SuiteSession] = None):
        self._session = session or SuiteSession()
        self._flow = ProjectFlow(self._session)
        self._window = None
        self._log: List[str] = []
        self._close_ok = False
        self._busy = threading.Lock()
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

    def _progress(self, op: str):
        return lambda step, n, total: self.emit("progress", {"op": op, "step": step, "n": n, "total": total})

    # ------------------------------------------------------------------ estado y preferencias
    def get_state(self) -> Dict[str, Any]:
        f, p = self._flow, prefs.load_prefs()
        st = f.status()
        s = self._session
        return {
            "iso_loaded": st["loaded"],
            "iso_path": st["iso_path"],
            "language": self._language,
            "theme": self._theme,
            "languages": list(prefs.LANGUAGES),
            "themes": list(prefs.THEMES),
            "always_open": list(MODULES_ALWAYS_OPEN),
            "dirty": st["dirty"],
            "project_path": st["project_path"],
            "project_name": st["project_name"],
            "mod_name": st["mod_name"],
            "mod_version": st["mod_version"],
            "remember_session": p["remember_session"],
            "counts": ({"cards": len(s.card_db.cards), "fusions": len(s.fusion_db.fusions), "duelists": len(s.drop_db.duelists)}
                       if st["loaded"] else None),
            "default_output_path": s.default_output_path() if st["loaded"] else "",
        }

    def set_language(self, lang: str) -> Dict[str, Any]:
        self._language = prefs.save_prefs(language=lang)["language"]
        i18n.set_language(self._language)
        return self.get_state()

    def set_theme(self, theme: str) -> Dict[str, Any]:
        self._theme = prefs.save_prefs(theme=theme)["theme"]
        return self.get_state()

    def set_remember_session(self, value: bool) -> Dict[str, Any]:
        """Preferencia «recordar la ISO entre sesiones». Al apagarla se olvida la ruta guardada."""
        prefs.save_prefs(remember_session=bool(value), **({} if value else {"last_iso": ""}))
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

    def get_log(self) -> List[str]:
        return list(self._log)

    # ------------------------------------------------------------------ selectores de archivo nativos
    def _dialog(self, kind: str, types: str, save_name: str = "", directory: str = "") -> Optional[str]:
        if self._window is None:
            return None
        import webview
        mode = webview.SAVE_DIALOG if kind == "save" else webview.OPEN_DIALOG
        kw = {"file_types": file_types(types)}
        if directory and os.path.isdir(directory):
            kw["directory"] = directory
        if kind == "save":
            kw["save_filename"] = save_name
        picked = self._window.create_file_dialog(mode, **kw)
        if not picked:
            return None
        return picked if isinstance(picked, str) else picked[0]

    def choose_iso(self) -> Optional[str]:
        """Selector de imágenes de disco (ISO original, ISO de mod). None si se cancela."""
        return self._dialog("open", "iso")

    def choose_project_to_open(self) -> Optional[str]:
        return self._dialog("open", "project")

    def default_project_filename(self) -> str:
        st = self._flow.status()
        stem = st["mod_name"] or "project"
        if st["mod_version"]:
            stem += "_v" + st["mod_version"]
        return re.sub(r"[^\w.\- ]+", "_", stem).strip() + ".fmproj"

    def choose_project_save_path(self) -> Optional[str]:
        st = self._flow.status()
        folder = os.path.dirname(st["project_path"]) if st["project_path"] else os.path.dirname(st["iso_path"])
        return self._dialog("save", "project", self.default_project_filename(), folder)

    def choose_extract_output(self, name: str) -> Optional[str]:
        stem = re.sub(r"[^\w.\- ]+", "_", name or "project").strip() or "project"
        return self._dialog("save", "project", stem + ".fmproj", os.path.dirname(self._flow.status()["iso_path"]))

    def choose_rom_output(self) -> Optional[str]:
        d = self._session.default_output_path() if self._flow.loaded() else ""
        return self._dialog("save", "iso", os.path.basename(d), os.path.dirname(d))

    # ------------------------------------------------------------------ ISO original (solo Vanilla)
    def load_original_iso(self, path: str) -> Dict[str, Any]:
        """Valida la firma Vanilla y carga la base. Datos puros: ok, motivo, esperado, encontrado (+ cifras si ok)."""
        res = self._flow.load_original(path, progress=self._progress("load"), log_cb=self._log_line)
        if res.get("ok"):
            if prefs.load_prefs()["remember_session"]:
                prefs.save_prefs(last_iso=path)
            self.emit("state", self.get_state())
        return res

    def cancel_load(self) -> bool:
        self._flow.cancel()
        return True

    def peek_last_session(self) -> Dict[str, Any]:
        """Qué haría ``restore_last_session`` sin cargar nada: none | missing | ready."""
        p = prefs.load_prefs()
        path = p["last_iso"]
        if not p["remember_session"] or not path:
            return {"status": "none", "path": ""}
        return {"status": "ready" if os.path.isfile(path) else "missing", "path": path}

    def restore_last_session(self) -> Dict[str, Any]:
        """Al abrir: recarga la ISO recordada. status: none | missing (el archivo ya no existe) | loaded | failed."""
        p = prefs.load_prefs()
        path = p["last_iso"]
        if not p["remember_session"] or not path:
            return {"status": "none", "path": ""}
        if not os.path.isfile(path):
            return {"status": "missing", "path": path}
        res = self.load_original_iso(path)
        return {"status": "loaded" if res.get("ok") else "failed", "path": path, "result": res}

    def load_base(self, path: str) -> Dict[str, Any]:
        """Carga la Vanilla (valida la firma) y devuelve el resumen de la sesión."""
        res = self.load_original_iso(path)
        if not res.get("ok"):
            return res
        summary = self.get_session_summary()
        summary["ok"] = True
        summary["result"] = {k: v for k, v in res.items() if isinstance(v, (int, str, bool))}
        return summary

    # ------------------------------------------------------------------ proyecto (.fmproj)
    def get_project_status(self) -> Dict[str, Any]:
        return self._flow.status()

    def set_mod_info(self, name: Optional[str] = None, version: Optional[str] = None) -> Dict[str, Any]:
        self._flow.set_mod_info(name, version)
        return self.get_state()

    def open_project_preview(self, path: str) -> Dict[str, Any]:
        return self._flow.open_preview(path)

    def open_project_apply(self, policy: str = "keep") -> Dict[str, Any]:
        res = self._flow.open_apply(policy)
        if res.get("ok"):
            self.emit("state", self.get_state())
        return res

    def open_project_cancel(self) -> bool:
        self._flow.discard_pending()
        return True

    def save_project(self, path: str) -> Dict[str, Any]:
        res = self._flow.save_project(path)
        if res.get("ok"):
            self.emit("state", self.get_state())
        return res

    def extract_project(self, mod_path: str, name: str, out_path: str, vanilla_path: str = "") -> Dict[str, Any]:
        return self._flow.extract(mod_path, name, out_path, vanilla_path=vanilla_path, progress=self._progress("extract"))

    def generate_rom(self, out_path: str) -> Dict[str, Any]:
        def cb(prog, text):
            self.emit("progress", {"op": "generate", "value": round(float(prog) * 100, 1), "text": str(text)})
        return self._flow.generate_rom(out_path, progress_cb=cb)

    # ------------------------------------------------------------------ cierre de la ventana
    def request_close(self) -> bool:
        """True si la ventana puede cerrarse. Con cambios sin guardar avisa a la página y devuelve False."""
        if self._close_ok or not self._flow.is_dirty():
            return True
        self.emit("close_requested", None)
        return False

    def force_close(self) -> bool:
        """La página ya preguntó (descartar / guardar y continuar): permite cerrar y cierra la ventana."""
        self._close_ok = True
        if self._window is not None:
            self._window.destroy()
        return True
