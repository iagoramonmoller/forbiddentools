"""Puente js_api: métodos finos sobre ``services/`` (datos simples de entrada y salida, sin objetos Tk).

pywebview expone cada método público como ``window.pywebview.api.<método>()`` (promesa en JS).
El progreso hacia la página se envía con ``window.evaluate_js`` (``emit``)."""
import json
import os
import re
import threading
from typing import Any, Callable, Dict, List, Optional

from services import cards as cards_svc
from services import fusions as fusions_svc
from services import i18n, prefs
from services import restore as restore_svc
from services import starter as starter_svc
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
        self._restore_undo: Optional[Dict[str, Any]] = None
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
            self._restore_undo = None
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

    # ------------------------------------------------------------------ cambios (aviso de «no guardado» al instante)
    def _touch(self) -> None:
        self.emit("dirty", self._flow.status())

    # ------------------------------------------------------------------ pantalla Cartas
    def cards_list(self, query: str = "", type_id: Optional[int] = None) -> Dict[str, Any]:
        s = self._session
        if type_id is not None and int(type_id) < 0:
            type_id = None
        rows = cards_svc.card_rows(s.card_db, query or "", None if type_id is None else int(type_id))
        return {"rows": rows, "total": len(s.card_db.cards)}

    def card_get(self, cid: int) -> Optional[Dict[str, Any]]:
        s = self._session
        form = cards_svc.card_form(s.card_db, int(cid))
        if form is None:
            return None
        return {"form": form, "view": cards_svc.card_view(s.card_db, s.graphics_db, int(cid)),
                "capacity": cards_svc.text_capacity(s.card_db), "counters": cards_svc.form_counters(form)}

    def card_check(self, cid: int, values: Dict[str, Any]) -> Dict[str, Any]:
        """Validación en vivo del formulario + datos para redibujar la carta (sin ilustración)."""
        s = self._session
        return {"issues": cards_svc.form_issues(s.card_db, int(cid), values), "counters": cards_svc.form_counters(values),
                "view": cards_svc.card_view(s.card_db, s.graphics_db, int(cid), values, with_art=False)}

    def card_save(self, cid: int, values: Dict[str, Any], gs1: int, gs2: int, force: bool = False) -> Dict[str, Any]:
        s = self._session
        res = cards_svc.save_card(s.card_db, int(cid), values, int(gs1), int(gs2), bool(force))
        if res["status"] == "ok":
            res["view"] = cards_svc.card_view(s.card_db, s.graphics_db, int(cid))
            self._log_line(i18n.t("cards.save_card_changes_6", card_id=int(cid), name=res["form"]["name"],
                                  atk=res["form"]["atk"], def_=res["form"]["def"]))
            self._touch()
        return res

    def card_choose_art(self) -> Optional[str]:
        return self._dialog("open", "image")

    def card_set_art(self, cid: int, path: str) -> Dict[str, Any]:
        s = self._session
        res = cards_svc.set_art(s.graphics_db, int(cid), path)
        if res["status"] == "ok":
            res["view"] = cards_svc.card_view(s.card_db, s.graphics_db, int(cid))
            self._touch()
        return res

    def card_clear_art(self, cid: int) -> Dict[str, Any]:
        s = self._session
        cards_svc.clear_art(s.graphics_db, int(cid))
        self._touch()
        return {"view": cards_svc.card_view(s.card_db, s.graphics_db, int(cid))}

    def card_export_png(self, cid: int, path: str = "") -> Optional[Dict[str, Any]]:
        """Exporta la carta guardada. Sin `path` abre el selector nativo (None si se cancela)."""
        s = self._session
        if not path:
            path = self._dialog("save", "png", cards_svc.default_png_name(s.card_db, int(cid)))
            if not path:
                return None
        res = cards_svc.export_png(s.card_db, s.graphics_db, int(cid), path)
        if res["status"] == "ok":
            self._log_line(i18n.t("cards.export_card_png_5", out_path=path))
        return res

    def card_names(self) -> List[Dict[str, Any]]:
        """Id y nombre de las 722 cartas (selectores de los diálogos)."""
        s = self._session
        return [{"id": cid, "name": cards_svc.card_display_name(s.card_db, cid)} for cid in range(1, 723)]

    def starter_add_defaults(self, cid: int) -> Dict[str, Any]:
        s = self._session
        info = starter_svc.prompt_info(s.starter_deck_db, s.card_db, int(cid), None)
        return {"pool": info.pool_index, "pools": len(s.starter_deck_db.pools), "weight": info.default_weight,
                "preview": starter_svc.add_preview(s.starter_deck_db, int(cid), info.pool_index, info.default_weight)}

    def starter_add_preview(self, cid: int, pool: int, weight: int) -> Dict[str, Any]:
        return starter_svc.add_preview(self._session.starter_deck_db, int(cid), int(pool), int(weight))

    def starter_add_card(self, cid: int, pool: int, weight: Any) -> Dict[str, Any]:
        s = self._session
        res = starter_svc.prompt_confirm(s.starter_deck_db, s.card_db, int(cid), int(pool), str(weight))
        if res.ok:
            self._log_line(res.message)
            self._touch()
        return {"ok": res.ok, "error": res.error.text if res.error else "", "message": res.message}

    # ------------------------------------------------------------------ restaurar originales (cartas / fusiones)
    def restore_info(self, scope: str) -> Dict[str, Any]:
        snap = self._flow.restore_snap
        return {"available": snap is not None, "size": restore_svc.scope_size(snap, scope), "can_undo": self._restore_undo is not None}

    def restore_run(self, scope: str, selection: Optional[List[Any]] = None) -> Dict[str, Any]:
        """Restaura el alcance completo o solo `selection` (ids de carta / pares [a, b])."""
        snap = self._flow.restore_snap
        if snap is None or scope not in restore_svc.SCOPES:
            return {"ok": False, "motivo": "no_original"}
        kw = {}
        if selection:
            if scope == "cards":
                kw["ids"] = [int(i) for i in selection]
            else:
                kw["pairs"] = [(int(a), int(b)) for a, b in selection]
        res = restore_svc.restore(self._session, snap, scope, **kw)
        self._restore_undo = res.pop("undo")
        self._log_line(restore_svc.log_line(scope, res["changed"], res["examined"]))
        self._touch()
        res["can_undo"] = True
        return res

    def restore_undo(self) -> Dict[str, Any]:
        if self._restore_undo is None:
            return {"ok": False, "motivo": "nothing_to_undo"}
        scope = self._restore_undo["scope"]
        restore_svc.undo(self._session, self._restore_undo)
        self._restore_undo = None
        self._touch()
        return {"ok": True, "scope": scope, "can_undo": False}

    # ------------------------------------------------------------------ pantalla Fusiones
    def fusions_pairs(self, query: str = "", offset: int = 0, limit: int = 200) -> Dict[str, Any]:
        s = self._session
        return fusions_svc.list_pairs(s.fusion_db, s.card_db, query or "", int(offset), int(limit))

    def fusion_pair_info(self, a: int, b: int) -> Dict[str, Any]:
        s = self._session
        return fusions_svc.pair_info(s.fusion_db, s.card_db, int(a), int(b))

    def fusion_create(self, a: int, b: int, result: int) -> Dict[str, Any]:
        s = self._session
        res = fusions_svc.create_fusion(s.fusion_db, s.card_db, str(a), str(b), str(result))
        if res.ok:
            self._log_line(res.status_message)
            self._touch()
        return {"ok": res.ok, "error": res.error.text if res.error else "", "message": res.status_message}

    def fusion_change_result(self, pairs: List[Any], result: int) -> Dict[str, Any]:
        s = self._session
        res = fusions_svc.change_results(s.fusion_db, s.card_db, [(int(a), int(b)) for a, b in pairs], str(result))
        if res["ok"]:
            self._log_line(res["status_message"])
            self._touch()
        return res

    def fusion_delete(self, pairs: List[Any]) -> Dict[str, Any]:
        s = self._session
        res = fusions_svc.delete_pairs(s.fusion_db, s.card_db, [(int(a), int(b)) for a, b in pairs])
        self._log_line(res["status_message"])
        self._touch()
        return res

    def fusion_results(self, query: str = "", sort: str = "count", only_phantoms: bool = False) -> List[Dict[str, Any]]:
        s = self._session
        return fusions_svc.result_index(s.fusion_db, s.card_db, query or "", sort, bool(only_phantoms))

    def fusion_result_detail(self, result_id: int, query: str = "") -> Dict[str, Any]:
        s = self._session
        return fusions_svc.pairs_for_result(s.fusion_db, s.card_db, int(result_id), query or "")

    def card_view(self, cid: int) -> Optional[Dict[str, Any]]:
        """Carta dibujable (con ilustración): la usa la vista previa de la fusión."""
        s = self._session
        return cards_svc.card_view(s.card_db, s.graphics_db, int(cid))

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
