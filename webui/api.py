"""Puente js_api: métodos finos sobre ``services/`` (datos simples de entrada y salida, sin objetos Tk).

pywebview expone cada método público como ``window.pywebview.api.<método>()`` (promesa en JS).
El progreso hacia la página se envía con ``window.evaluate_js`` (``emit``)."""
import json
import os
import re
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from core.drops import POOL_NAMES
from services import cards as cards_svc
from services import drops as drops_svc
from services import fusions as fusions_svc
from services import danger as danger_svc
from services import engine as engine_svc
from services import generation as gen_svc
from services import patcher_pack
from services import i18n, logbook, opponents as opp_svc, prefs
from services import updates as upd_svc
from services.version import SUITE_VERSION
from services import preview as preview_svc
from services import restore as restore_svc
from services import settings as settings_svc
from services import starter as starter_svc
from services import title as title_svc
from services.project_flow import ProjectFlow, file_types
from services.session import SuiteSession

MODULES_ALWAYS_OPEN = ("project", "preferences", "log")


class Api:
    def __init__(self, session: Optional[SuiteSession] = None):
        self._session = session or SuiteSession()
        self._title = title_svc.TitleState()
        self._flow = ProjectFlow(self._session, title=self._title)
        self._window = None
        self._log_book = logbook.LogBook()
        self._close_ok = False
        self._restore_undo: Optional[Dict[str, Any]] = None
        self._drops_undo: Optional[Dict[str, Any]] = None
        self._busy = threading.Lock()
        self._job: Optional[gen_svc.GenerationJob] = None
        self._update: Optional[Dict[str, Any]] = None      # último resultado de upd_svc.check
        self._update_file: Optional[str] = None            # instalador baixado e verificado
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

    def _log_line(self, text: str, level: str = "info") -> None:
        e = self._log_book.add(str(text), level)
        self.emit("log", {"time": e.time, "level": e.level, "label": logbook.level_label(e.level), "text": e.text})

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
        return [e.text for e in self._log_book.entries()]

    # ------------------------------------------------------------------ Registro e console
    def log_entries(self, level: str = "", query: str = "") -> Dict[str, Any]:
        """Entradas del registro con filtro por nivel («info»|«warn»|«error», vacío = todas) y texto."""
        rows = [{"time": e.time, "level": e.level, "label": logbook.level_label(e.level), "text": e.text}
                for e in self._log_book.entries(level or None, query)]
        return {"entries": rows, "total": len(self._log_book)}

    def log_text(self, level: str = "", query: str = "") -> str:
        return self._log_book.as_text(level or None, query)

    def log_clear(self) -> Dict[str, Any]:
        self._log_book.clear()
        return self.log_entries()

    def log_save(self, path: str, level: str = "", query: str = "") -> Dict[str, Any]:
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(self._log_book.as_text(level or None, query) + "\n")
        except OSError as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}
        return {"ok": True, "error": "", "path": path}

    def choose_log_output(self) -> Optional[str]:
        return self._dialog("save", "log", "forbidden-tools.log")

    # ------------------------------------------------------------------ Motor e recompensas
    def engine_get(self) -> Dict[str, Any]:
        return engine_svc.info(self._session.options)

    def engine_set(self, raw: Any) -> Dict[str, Any]:
        res = engine_svc.set_multiplier(self._session.options, raw)
        if res["ok"]:
            self._log_line(engine_svc.log_line(res["value"]))
            self._touch()
        return res

    # ------------------------------------------------------------------ Zona de perigo
    def danger_get(self) -> Dict[str, Any]:
        return danger_svc.info(self._session.options)

    def danger_set_starchip(self, enabled: bool, value: Any) -> Dict[str, Any]:
        res = danger_svc.set_starchip(self._session.options, bool(enabled), value)
        if res["ok"]:
            self._log_line(danger_svc.starchip_log_line(self._session.options.starchip_bonus))
            self._touch()
        return res

    def danger_set_8bit(self, allow: bool) -> Dict[str, Any]:
        res = danger_svc.set_allow_8bit(self._session.options, bool(allow))
        self._log_line(danger_svc.bits8_log_line(res["allow_8bit"]))
        self._touch()
        return res

    # ------------------------------------------------------------------ Tela inicial
    def _iso(self) -> str:
        return self._session.base_iso_path

    def title_get(self) -> Dict[str, Any]:
        return self._title.summary()

    def title_previews(self) -> Dict[str, Any]:
        """Prévias já renderizadas (logo/fundo próprios) e a tela inicial da ISO carregada; a aba as pede ao abrir."""
        return self._title.previews(self._iso())

    def title_choose_image(self) -> Optional[str]:
        return self._dialog("open", "image")

    def title_set_logo(self, path: str, fit: str = "stretch", dither: bool = False, write_wa: bool = False) -> Dict[str, Any]:
        res = self._title.set_logo(self._iso(), path, fit, dither, write_wa)
        if res["ok"]:
            self._log_line(title_svc.logo_log_line(os.path.basename(path)))
        return res

    def title_logo_options(self, fit: Optional[str] = None, dither: Optional[bool] = None, write_wa: Optional[bool] = None) -> Dict[str, Any]:
        return self._title.set_logo_options(self._iso(), fit, dither, write_wa)

    def title_clear_logo(self) -> Dict[str, Any]:
        return self._title.clear_logo()

    def title_set_background(self, path: str, prebrighten: Any = None, seam: Any = None, write_wa: Optional[bool] = None) -> Dict[str, Any]:
        res = self._title.set_background(self._iso(), path, prebrighten=prebrighten, seam=seam, write_wa=write_wa)
        if res["ok"]:
            self._log_line(title_svc.background_log_line(os.path.basename(path)))
        return res

    def title_background_options(self, prebrighten: Any = None, seam: Any = None, write_wa: Optional[bool] = None) -> Dict[str, Any]:
        return self._title.set_background_options(self._iso(), prebrighten=prebrighten, seam=seam, write_wa=write_wa)

    def title_clear_background(self) -> Dict[str, Any]:
        return self._title.clear_background()

    # ------------------------------------------------------------------ Prévia de alterações
    def preview_categories(self) -> Dict[str, Any]:
        return preview_svc.categories(self._session, self._title.summary())

    def preview_rows(self, category: str) -> Dict[str, Any]:
        return preview_svc.rows(self._session, category, self._title.summary())

    def preview_simulate(self) -> Dict[str, Any]:
        res = preview_svc.simulate(self._session, self._title.build_extra())
        self._log_line(preview_svc.log_line(res), "info" if res.get("ok") else "error")
        return res

    def choose_markdown_output(self) -> Optional[str]:
        return self._dialog("save", "markdown", "previa.md")

    def preview_save_markdown(self, path: str) -> Dict[str, Any]:
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(preview_svc.markdown(self._session))
        except OSError as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}
        return {"ok": True, "error": "", "path": path}

    # ------------------------------------------------------------------ Preferências
    def prefs_get(self) -> Dict[str, Any]:
        p = prefs.load_prefs()
        return {"language": self._language, "theme": self._theme, "languages": list(prefs.LANGUAGES),
                "themes": list(prefs.THEMES), "remember_session": p["remember_session"], "last_iso": p["last_iso"],
                "config_folder": settings_svc.config_folder(), "patcher_available": patcher_pack.available(),
                **{k: p[k] for k in prefs.GEN_DEFAULTS}}

    def prefs_set_generation(self, changes: Dict[str, Any]) -> Dict[str, Any]:
        """Guarda preferencias de generación (solo claves ``gen_*`` válidas) y devuelve las preferencias resultantes."""
        prefs.save_prefs(**{k: v for k, v in (changes or {}).items() if k in prefs.GEN_DEFAULTS})
        return self.prefs_get()

    def prefs_vanilla_status(self) -> Dict[str, Any]:
        """Verifica en disco la ISO Vanilla recordada (lee 3 archivos de la imagen: se pide aparte para no frenar la pantalla)."""
        return settings_svc.vanilla_status(prefs.load_prefs()["last_iso"])

    # ------------------------------------------------------------------ Atualizações (releases do GitHub; nunca automáticas)
    def update_info(self) -> Dict[str, Any]:
        p = prefs.load_prefs()
        return {"current": SUITE_VERSION, "check_on_start": p["update_check_on_start"], "last_check": p["update_last_check"],
                "result": self._update, "downloaded": bool(self._update_file)}

    def _update_run_check(self) -> Dict[str, Any]:
        res = upd_svc.check()
        if res["status"] != "error":
            prefs.save_prefs(update_last_check=int(time.time()))
        if res["status"] != "available" or (self._update or {}).get("tag") != res["tag"]:
            self._update_file = None
        self._update = res
        return res

    def update_check(self) -> Dict[str, Any]:
        """Conferência pedida pelo usuário (bloqueia até responder; sem internet devolve ``status: error``)."""
        return self._update_run_check()

    def update_startup_check(self) -> bool:
        """Conferência silenciosa ao abrir (em segundo plano, no máximo uma por dia); avisa a página só se houver versão nova."""
        p = prefs.load_prefs()
        if not p["update_check_on_start"] or time.time() - p["update_last_check"] < upd_svc.CHECK_INTERVAL_S:
            return False

        def work():
            try:
                res = self._update_run_check()
                if res["status"] == "available":
                    self.emit("update_available", res)
            except Exception:   # noqa: BLE001 (nunca atrapalhar o app)
                pass
        threading.Thread(target=work, daemon=True).start()
        return True

    def update_set_check_on_start(self, value: bool) -> Dict[str, Any]:
        prefs.save_prefs(update_check_on_start=bool(value))
        return self.update_info()

    def update_download(self) -> Dict[str, Any]:
        """Baixa o instalador da versão encontrada e confere o SHA-256. ``error``: ``no_asset`` | ``bad_asset`` | ``hash_mismatch`` | ``network``."""
        res = self._update
        asset = res.get("asset") if res and res.get("status") == "available" else None
        if not asset:
            return {"ok": False, "error": "no_asset"}
        try:
            self._update_file = upd_svc.download(asset, progress=lambda d, n: self.emit("update_progress", {"done": d, "total": n}))
        except ValueError as exc:
            return {"ok": False, "error": str(exc) if str(exc) in ("bad_asset", "hash_mismatch") else "bad_asset"}
        except OSError:
            return {"ok": False, "error": "network"}
        return {"ok": True, "error": ""}

    def update_install(self) -> Dict[str, Any]:
        """Abre o instalador baixado e fecha o app (com alterações sem salvar recusa: ``error: dirty``)."""
        if not self._update_file:
            return {"ok": False, "error": "no_asset"}
        if self._flow.is_dirty():
            return {"ok": False, "error": "dirty"}
        try:
            upd_svc.launch_installer(self._update_file)
        except (OSError, ValueError):
            return {"ok": False, "error": "launch"}
        threading.Timer(0.6, self.force_close).start()
        return {"ok": True, "error": ""}

    def update_open_page(self) -> Dict[str, Any]:
        url = (self._update or {}).get("page_url") or upd_svc.RELEASES_PAGE
        if not url.startswith(upd_svc.RELEASES_PAGE):
            url = upd_svc.RELEASES_PAGE
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception as exc:   # noqa: BLE001
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}
        return {"ok": True, "error": ""}

    def _open_path(self, path: str) -> None:
        if sys.platform == "win32":
            os.startfile(path)   # noqa: S606
        else:
            import subprocess
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])

    def prefs_open_folder(self) -> Dict[str, Any]:
        folder = settings_svc.config_folder()
        try:
            os.makedirs(folder, exist_ok=True)
            self._open_path(folder)
        except OSError as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}
        return {"ok": True, "error": ""}

    def prefs_reset(self) -> Dict[str, Any]:
        p = prefs.reset_prefs()
        self._language, self._theme = p["language"], p["theme"]
        i18n.set_language(self._language)
        self._log_line(settings_svc.reset_log_line())
        st = self.get_state()
        self.emit("state", st)
        return st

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

    def open_project_select(self, categories) -> Dict[str, Any]:
        return self._flow.open_select(list(categories or []))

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
        return self._flow.generate_rom(out_path, progress_cb=cb, extra=self._title.build_extra())

    # ------------------------------------------------------------------ generación de la ROM (hilo + eventos «generate»)
    def generate_prepare(self) -> Dict[str, Any]:
        """Comprobaciones previas (base, pools, textos), errores que bloquean y nombre/carpeta sugeridos."""
        return gen_svc.precheck(self._flow)

    def choose_output_folder(self, start: str = "") -> Optional[str]:
        if self._window is None:
            return None
        import webview
        kw = {"directory": start} if start and os.path.isdir(start) else {}
        picked = self._window.create_file_dialog(webview.FileDialog.FOLDER, **kw)
        if not picked:
            return None
        return picked if isinstance(picked, str) else picked[0]

    def generate_check_output(self, folder: str, name: str, options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Valida nombre y carpeta y lista los archivos que ya existen y se sobrescribirían (según lo que se va a producir)."""
        out = gen_svc.output_path(folder, name)
        if out["ok"]:
            opts = gen_svc.options_from(options)
            if not opts.has_output():
                return {"ok": False, "motivo": "no_output", "error": str(i18n.t("gen.err_no_output"))}
            out["exists"] = gen_svc.existing_files(out["path"], opts)
            out["stages"] = gen_svc.GenerationJob.stage_list(opts)
        return out

    def generate_start(self, folder: str, name: str, options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Lanza la compilación en un hilo; el avance llega por ``emit("generate", {phase, ...})``."""
        if self._job is not None and self._job.thread is not None and self._job.thread.is_alive():
            return {"ok": False, "motivo": "busy"}
        out = gen_svc.output_path(folder, name)
        if not out["ok"]:
            return out
        opts = gen_svc.options_from(options)
        if not opts.has_output():
            return {"ok": False, "motivo": "no_output", "error": str(i18n.t("gen.err_no_output"))}
        self._job = gen_svc.GenerationJob(self._flow, out["path"], lambda ev: self.emit("generate", ev),
                                          extra=self._title.build_extra(), log=self._log_line, options=opts)
        self._job.start()
        return {"ok": True, "path": out["path"], "stages": self._job.stages}

    def generate_cancel(self) -> bool:
        """Cancela la generación en marcha (borra lo temporal y no publica nada)."""
        if self._job is None or self._job.thread is None or not self._job.thread.is_alive():
            return False
        self._job.cancel()
        return True

    def generate_decide(self, proceed: bool) -> bool:
        """Respuesta del diálogo de advertencias: continuar (True) o volver (False)."""
        if self._job is None:
            return False
        self._job.decide(bool(proceed))
        return True

    def open_path(self, path: str) -> Dict[str, Any]:
        """Abre una carpeta o archivo (resultado de la generación) con el programa del sistema."""
        try:
            self._open_path(path)
        except OSError as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}
        return {"ok": True, "error": ""}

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

    def restore_run(self, scope: str, selection: Optional[List[Any]] = None, pools: Optional[List[str]] = None) -> Dict[str, Any]:
        """Restaura el alcance completo o solo `selection` (ids de carta / duelista / pool, o pares [a, b] de fusiones).
        En ``drops`` se puede limitar además a `pools` (SA-POW, BCD, SA-TEC)."""
        snap = self._flow.restore_snap
        if snap is None or scope not in restore_svc.SCOPES:
            return {"ok": False, "motivo": "no_original"}
        kw = {}
        if selection:
            if scope == "fusions":
                kw["pairs"] = [(int(a), int(b)) for a, b in selection]
            else:
                kw["ids"] = [int(i) for i in selection]
        if scope == "drops" and pools:
            kw["pools"] = [str(p) for p in pools]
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
    def fusions_pairs(self, query: str = "", offset: int = 0, limit: int = 200, sort_key: str = "", sort_dir: int = 1) -> Dict[str, Any]:
        s = self._session
        return fusions_svc.list_pairs(s.fusion_db, s.card_db, query or "", int(offset), int(limit), str(sort_key or ""), int(sort_dir or 1))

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

    # ------------------------------------------------------------------ pantalla Oponentes (pool Deck + fusiones del CPU)
    def _opp_reply(self, did: int, res, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        s = self._session
        if res.ok:
            self._log_line(res.message)
            self._touch()
        out = {"ok": res.ok, "error": res.error.text if res.error else "", "message": res.message,
               "pool": opp_svc.pool_rows(s.drop_db, s.card_db, int(did))}
        out.update(extra or {})
        return out

    def opp_duelists(self, query: str = "") -> List[Dict[str, Any]]:
        return opp_svc.duelist_rows(self._session.drop_db, query or "")

    def opp_pool(self, did: int, query: str = "") -> Optional[Dict[str, Any]]:
        s = self._session
        return opp_svc.pool_rows(s.drop_db, s.card_db, int(did), query or "")

    def opp_set_weight(self, did: int, cid: int, weight: Any) -> Dict[str, Any]:
        d = self._session.drop_db.get_duelist(int(did))
        if d is None:
            return {"ok": False, "error": "", "message": "", "pool": None}
        return self._opp_reply(did, opp_svc.set_pool_weight(d, int(cid), str(weight)))

    def opp_add(self, did: int, card: Any, weight: Any) -> Dict[str, Any]:
        d = self._session.drop_db.get_duelist(int(did))
        if d is None:
            return {"ok": False, "error": "", "message": "", "pool": None}
        return self._opp_reply(did, opp_svc.add_to_pool(d, str(card), str(weight)))

    def opp_remove(self, did: int, cid: int) -> Dict[str, Any]:
        d = self._session.drop_db.get_duelist(int(did))
        if d is None:
            return {"ok": False, "error": "", "message": "", "pool": None}
        return self._opp_reply(did, opp_svc.remove_from_pool(d, int(cid)))

    def opp_normalize(self, did: int) -> Dict[str, Any]:
        d = self._session.drop_db.get_duelist(int(did))
        if d is None:
            return {"ok": False, "error": "", "message": "", "pool": None}
        return self._opp_reply(did, opp_svc.normalize_pool(d))

    def opp_cpu_fusions(self, did: int, query: str = "") -> Dict[str, Any]:
        """Fusiones que el CPU puede hacer con su pool Deck (solo informativo). Hasta 250 filas."""
        s = self._session
        v = opp_svc.cpu_fusions(s.fusion_db, s.card_db, s.drop_db, int(did), opp_svc.FILTER_BOTH, query or "")
        return {"count": v.count, "shown": len(v.rows),
                "rows": [{"a": r.a, "b": r.b, "result": r.result, "atk": r.atk, "name_a": r.name_a, "name_b": r.name_b, "name_r": r.name_r} for r in v.rows]}

    # ------------------------------------------------------------------ pantalla Drops
    def drops_overview(self) -> Dict[str, Any]:
        s = self._session
        return {"pools": list(POOL_NAMES), "duelists": [{"id": d["id"], "name": d["name"]} for d in opp_svc.duelist_rows(s.drop_db)],
                "missing": len(s.drop_db.cards_without_drop()), "can_undo": self._drops_undo is not None}

    def drops_table(self, did: int, pool: str, query: str = "") -> Optional[Dict[str, Any]]:
        s = self._session
        if pool not in POOL_NAMES:
            return None
        return drops_svc.table_rows(s.drop_db, s.card_db, int(did), pool, query or "")

    def drops_save(self, did: int, pool: str, cid: int, weight: Any) -> Dict[str, Any]:
        """Guarda el peso de una carta en el pool (en memoria: entra en la ISO al generar la ROM). Devuelve el estado real."""
        s = self._session
        snap = self._drops_snap(did)
        res = drops_svc.save_weight(s.drop_db, int(did), pool, int(cid), str(weight))
        if res.error or not res.ok:
            return {"ok": False, "error": res.error.text if res.error else "", "summary": None, "table": None, "can_undo": self._drops_undo is not None}
        self._drops_undo = snap
        self._log_line(res.message)
        self._touch()
        return {"ok": True, "error": "", "summary": drops_svc.save_summary(s.drop_db, int(did), pool, int(cid)),
                "table": drops_svc.table_rows(s.drop_db, s.card_db, int(did), pool), "can_undo": True}

    def drops_union(self, did: int, query: str = "") -> Optional[Dict[str, Any]]:
        """Tabla con TODOS los drops del duelista (unión de los 3 pools), una fila por carta."""
        s = self._session
        return drops_svc.union_table(s.drop_db, s.card_db, int(did), query or "")

    def drops_save_cells(self, did: int, edits: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Guarda varias celdas de la tabla unificada de una vez (un solo «Desfazer»). Todo o nada."""
        s = self._session
        snap = self._drops_snap(did)
        res = drops_svc.save_cells(s.drop_db, int(did), edits or [])
        if res.error or not res.ok:
            return {"ok": False, "error": res.error.text if res.error else "", "table": None, "can_undo": self._drops_undo is not None}
        if res.count:
            self._drops_undo = snap
            self._log_line(res.message)
            self._touch()
        return {"ok": True, "error": "", "changed": res.count, "table": drops_svc.union_table(s.drop_db, s.card_db, int(did)),
                "can_undo": self._drops_undo is not None}

    def drops_normalize(self, did: int, pool: str) -> Dict[str, Any]:
        s = self._session
        snap = self._drops_snap(did)
        res = drops_svc.normalize_pool(s.drop_db, int(did), pool)
        if res.ok:
            self._drops_undo = snap
            self._log_line(res.message)
            self._touch()
        return {"ok": res.ok, "error": res.error.text if res.error else "", "table": drops_svc.table_rows(s.drop_db, s.card_db, int(did), pool),
                "can_undo": self._drops_undo is not None}

    def drops_replace(self, did: int, pool: str, old_cid: int, card: Any) -> Dict[str, Any]:
        s = self._session
        snap = self._drops_snap(did)
        res = drops_svc.replace_card(s.drop_db, int(did), pool, int(old_cid), str(card))
        if res.ok:
            self._drops_undo = snap
            self._log_line(res.message)
            self._touch()
        return {"ok": res.ok, "error": res.error.text if res.error else "", "card_id": res.card_id,
                "table": drops_svc.table_rows(s.drop_db, s.card_db, int(did), pool), "can_undo": self._drops_undo is not None}

    def _drops_snap(self, did: int):
        """Copia de los pools de drop del duelista (para «Desfazer»); None si no existe."""
        d = self._session.drop_db.get_duelist(int(did))
        return drops_svc.snapshot_pools([d]) if d else None

    def _eq_plan(self, op: str, pool: str, all_duelists: bool, did: int):
        return drops_svc.equalize_plan(self._session.drop_db, op, pool, bool(all_duelists), int(did))

    def drops_equalize_info(self, op: str, pool: str, all_duelists: bool, did: int) -> Dict[str, Any]:
        plan, err = self._eq_plan(op, pool, all_duelists, did)
        if err:
            return {"ok": False, "error": err.text, "targets": 0, "scope": ""}
        if op == "weights":
            desc = i18n.t("drops.equalize_plan_7", pool_name=pool)
        else:
            desc = i18n.t({"categories": "drops.equalize_plan_3", "tec_pow": "drops.equalize_plan_5"}.get(op, "drops.equalize_plan_3"))
        out = {"ok": True, "error": "", "targets": len(plan.targets), "scope": plan.scope, "title": plan.title, "desc": desc}
        if op == "weights":     # vista previa do oponente selecionado: N cartas, peso base e quantas recebem +1 (as de menor ID)
            d = self._session.drop_db.get_duelist(int(did))
            n = len([w for w in (d._pool(pool) or []) if w > 0]) if d else 0
            base, rem = divmod(2048, n) if n else (0, 0)
            out["preview"] = {"n": n, "base": base, "remainder": rem}
        return out

    def drops_equalize(self, op: str, pool: str, all_duelists: bool, did: int) -> Dict[str, Any]:
        plan, err = self._eq_plan(op, pool, all_duelists, did)
        if err:
            return {"ok": False, "error": err.text, "can_undo": self._drops_undo is not None}
        self._drops_undo, touched, message = drops_svc.apply_equalize(plan, op, pool)
        self._log_line(message)
        self._touch()
        return {"ok": True, "error": "", "touched": touched, "message": message, "can_undo": True,
                "table": drops_svc.table_rows(self._session.drop_db, self._session.card_db, int(did), pool)}

    def drops_align_info(self, pools: List[str], all_duelists: bool, did: int) -> Dict[str, Any]:
        """Vista previa de «Igualar al mazo»: cartas distintas del mazo, peso resultante y suma antes/después."""
        return drops_svc.align_deck_info(self._session.drop_db, int(did), bool(all_duelists), pools or [])

    def drops_align_deck(self, pools: List[str], all_duelists: bool, did: int) -> Dict[str, Any]:
        """REEMPLAZA las categorías elegidas por las cartas del mazo de cada duelista (peso igual, suma 2048). Un nivel de deshacer."""
        s = self._session
        undo, touched, err, message = drops_svc.apply_align_deck(s.drop_db, int(did), bool(all_duelists), pools or [])
        if err:
            return {"ok": False, "error": err.text, "can_undo": self._drops_undo is not None}
        self._drops_undo = undo
        self._log_line(message)
        self._touch()
        return {"ok": True, "error": "", "touched": touched, "message": message, "can_undo": True}

    def drops_missing_list(self, query: str = "", type_id: int = -1, buy: str = "all") -> Dict[str, Any]:
        """Cartas sin drop (lista filtrable) para la pantalla «Ausentes»."""
        s = self._session
        return drops_svc.missing_list(s.drop_db, s.card_db, s.fusion_db, query or "", int(type_id), buy or "all")

    def drops_missing_info(self, items: List[Dict[str, Any]], all_duelists: bool, did: int) -> Dict[str, Any]:
        """Vista previa de la asignación carta a carta: por pool, cartas elegidas y suma antes -> después."""
        return drops_svc.missing_plan(self._session.drop_db, int(did), bool(all_duelists), items or [])

    def drops_missing_apply(self, items: List[Dict[str, Any]], all_duelists: bool, did: int) -> Dict[str, Any]:
        """Aplica la asignación (cada carta a sus pools con su peso; un solo «Desfazer»)."""
        undo, added, err, message = drops_svc.apply_missing_assignments(self._session.drop_db, int(did), bool(all_duelists), items or [])
        if err:
            return {"ok": False, "error": err.text, "can_undo": self._drops_undo is not None}
        self._drops_undo = undo
        self._log_line(message)
        self._touch()
        return {"ok": True, "error": "", "added": added, "message": message, "can_undo": True,
                "missing": len(self._session.drop_db.cards_without_drop())}

    def drops_undo(self) -> Dict[str, Any]:
        if self._drops_undo is None:
            return {"ok": False, "can_undo": False}
        drops_svc.restore_pools(self._session.drop_db, self._drops_undo)
        n = len(self._drops_undo)
        self._drops_undo = None
        self._log_line(drops_svc.undo_message(n))
        self._touch()
        return {"ok": True, "can_undo": False}

    def drops_reverse(self, query: str = "") -> Dict[str, Any]:
        return drops_svc.reverse_hits(self._session.drop_db, query or "")

    def drops_missing_add(self, pools: List[str], all_duelists: bool, did: int) -> Dict[str, Any]:
        """Añade TODAS las cartas ausentes en drops a los pools elegidos (peso por carta 16, como en la pantalla anterior)."""
        s = self._session
        cards = s.drop_db.cards_without_drop()
        duelists = list(s.drop_db.duelists) if all_duelists else [d for d in [s.drop_db.get_duelist(int(did))] if d]
        pools = [p for p in POOL_NAMES if p in (pools or [])]
        w = drops_svc.parse_missing_weight(str(self.MISSING_WEIGHT))
        problem = drops_svc.missing_add_problem(cards, duelists, pools, w)
        if problem:
            return {"ok": False, "error": problem[1].text, "can_undo": self._drops_undo is not None}
        self._drops_undo, added, message = drops_svc.missing_add(cards, duelists, pools, w)
        self._log_line(message)
        self._touch()
        return {"ok": True, "error": "", "added": added, "cards": len(cards), "duelists": len(duelists), "pools": len(pools),
                "weight": w, "can_undo": True}

    MISSING_WEIGHT = 16

    # ------------------------------------------------------------------ pantalla Baralho inicial
    def _starter_pool(self, pool: int) -> Optional[Dict[str, Any]]:
        s = self._session
        return starter_svc.pool_rows(s.starter_deck_db, s.card_db, int(pool))

    def starter_pools(self) -> List[Dict[str, Any]]:
        return starter_svc.pool_overview(self._session.starter_deck_db)

    def starter_pool(self, pool: int, query: str = "") -> Optional[Dict[str, Any]]:
        s = self._session
        return starter_svc.pool_rows(s.starter_deck_db, s.card_db, int(pool), query or "")

    def _starter_reply(self, pool: int, res) -> Dict[str, Any]:
        if res.ok:
            self._log_line(res.message)
            self._touch()
        return {"ok": res.ok, "error": res.error.text if res.error else "", "message": res.message,
                "weight": res.weight, "pool": self._starter_pool(pool), "pools": self.starter_pools()}

    def starter_set_weight(self, pool: int, cid: int, weight: Any) -> Dict[str, Any]:
        s = self._session
        res = starter_svc.save_weight(s.starter_deck_db, s.card_db, int(cid), f"Pool {int(pool)}", str(weight))
        return self._starter_reply(pool, res)

    def starter_add(self, pool: int, cid: int, weight: Any) -> Dict[str, Any]:
        s = self._session
        res = starter_svc.prompt_confirm(s.starter_deck_db, s.card_db, int(cid), int(pool), str(weight))
        return self._starter_reply(pool, res)

    def starter_remove(self, pool: int, cid: int) -> Dict[str, Any]:
        s = self._session
        message = starter_svc.remove_card(s.starter_deck_db, s.card_db, int(cid), f"Pool {int(pool)}")
        self._log_line(message)
        self._touch()
        return {"ok": True, "error": "", "message": message, "pool": self._starter_pool(pool), "pools": self.starter_pools()}

    def starter_normalize(self, pool: Optional[int] = None) -> Dict[str, Any]:
        s = self._session
        message = starter_svc.normalize(s.starter_deck_db, None if pool is None else int(pool))
        self._log_line(message)
        self._touch()
        return {"ok": True, "error": "", "message": message, "pool": None if pool is None else self._starter_pool(pool), "pools": self.starter_pools()}

    def starter_reset(self) -> Dict[str, Any]:
        starter_svc.reset_to_vanilla(self._session.starter_deck_db)
        message = starter_svc.reset_done_status()
        self._log_line(message)
        self._touch()
        return {"ok": True, "message": message, "pools": self.starter_pools()}

    def starter_pct_to_weight(self, pool: int, pct: Any) -> Dict[str, Any]:
        """Probabilidad deseada (%) -> peso entero 1..2048 de un pool."""
        w = starter_svc.weight_from_pct(self._session.starter_deck_db, int(pool), str(pct))
        if w is None:
            return {"ok": False, "error": starter_svc.pct_invalid_text()}
        return {"ok": True, "error": "", "weight": w, "resulting": w, "target": 2048}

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
