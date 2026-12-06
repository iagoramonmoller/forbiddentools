"""Flujo del módulo Proyecto de la nueva interfaz (sin Tkinter ni pywebview; devuelve datos puros).

Cubre: cargar la ISO original (solo Vanilla), abrir / guardar / extraer ``.fmproj``, detectar cambios sin guardar y
generar la ROM. Reutiliza ``core.project`` y ``SuiteSession``; no contiene texto de usuario (códigos + parámetros).

Resultados: diccionarios simples con ``ok`` y, si falla, ``motivo`` (código estable que la UI traduce).
Un proyecto SIEMPRE es relativo a la Vanilla: la base cargada es la Vanilla (se valida con ``services.vanilla``).
"""
import copy
import os
import threading
from typing import Any, Callable, Dict, List, Optional

from core import project as P
from services import restore as restore_svc
from services import vanilla
from services.core_text import local, local_all
from services.i18n import msg, t
from services.session import SuiteSession
from services.title import TitleState

Progress = Optional[Callable[[str, int, int], None]]   # (etapa, n, total)


class Cancelled(Exception):
    pass


def engine_from_options(session: SuiteSession) -> Dict[str, Any]:
    """Configuración de motor del proyecto a partir de las opciones de la sesión (valores no numéricos -> por defecto)."""
    o = session.options

    def num(v, default):
        try:
            return int(str(v).strip() or default)
        except ValueError:
            return default
    return P.normalize_engine({
        "mode": o.engine_mode,
        "drop_multiplier": num(o.drop_multiplier, 1),
        "starchip_bonus": num(o.starchip_bonus, 0),
        "allow_8bit_drops": bool(o.allow_8bit),
        "restore_atan_table": bool(o.restore_atan_table),
        "remove_engine": bool(o.remove_engine),
    })


# Categorías de importación seletiva (id, unidade natural). Só aparecem as que diferem da Vanilla (o .fmproj guarda só diferenças).
CATEGORIES = ("cards", "fusions", "opponents", "drops", "starter", "art", "title", "title_background", "engine")
UNITS = {"cards": "cards", "fusions": "fusions", "opponents": "duelists", "drops": "duelists", "starter": "pools",
         "art": "cards", "title": "images", "title_background": "images", "engine": "settings"}


def _engine_diff(proj: "P.Project") -> int:
    e = proj.engine
    return sum(1 for k, v in P.ENGINE_DEFAULT.items() if k != "mode" and k in e and e[k] != v)


def describe(proj: "P.Project") -> List[Dict[str, Any]]:
    """Categorias do projeto com diferenças e a contagem na unidade natural de cada uma (ver UNITS)."""
    d = proj.data
    fus = d.get("fusions", {})
    counts = {
        "cards": len(d.get("cards", {})),                                                   # cartas editadas
        "fusions": len(fus.get("added", [])) + len(fus.get("removed", [])) + len(fus.get("changed", [])),
        "opponents": len(d.get("deck_pools", {})),                                          # duelistas com baralho (pool Deck) alterado
        "drops": len(d.get("drops", {})),                                                   # duelistas com drops alterados
        "starter": len(d.get("starter", {})),                                               # pools do baralho inicial alterados
        "art": len(set(d.get("art", {})) | set(d.get("art_raw", {}))),                                                       # cartas com arte própria
        "title": 1 if d.get("title") else 0,
        "title_background": 1 if d.get("title_background") else 0,
        "engine": _engine_diff(proj),                                                       # ajustes do motor diferentes do padrão
    }
    return [{"id": c, "count": counts[c], "unit": UNITS[c]} for c in CATEGORIES if counts[c] > 0]


def filter_project(proj: "P.Project", cats) -> "P.Project":
    """Cópia do projeto que só carrega as categorias pedidas (o resto fica como a Vanilla; o motor volta ao padrão)."""
    cats = set(cats)
    d = dict(proj.data)
    if "cards" not in cats:
        d["cards"] = {}
    if "fusions" not in cats:
        d["fusions"] = {"added": [], "removed": [], "changed": []}
    if "opponents" not in cats:
        d["deck_pools"] = {}
    if "drops" not in cats:
        d["drops"] = {}
    if "starter" not in cats:
        d["starter"] = {}
    if "art" not in cats:
        d["art"] = {}
        d["art_raw"] = {}
    if "title" not in cats:
        d["title"] = None
    if "title_background" not in cats:
        d["title_background"] = None
    if "engine" not in cats:
        d["engine"] = dict(P.ENGINE_DEFAULT)
    return P.Project(data=d, assets=proj.assets, warnings=list(proj.warnings))


class ProjectFlow:
    def __init__(self, session: Optional[SuiteSession] = None, title: Optional[TitleState] = None):
        self.session = session or SuiteSession()
        self.title = title if title is not None else TitleState()   # logo/fundo da tela inicial (a interface compartilha este objeto)
        self.signature: Optional[Dict[str, str]] = None   # firma de la Vanilla cargada
        self.project_path = ""
        self.mod_name = ""
        self.mod_version = ""
        self._van_state: Optional[Dict[str, Any]] = None
        self.restore_snap: Optional[Dict[str, Any]] = None   # valores de la Vanilla recién cargada (para «Restaurar originales»)
        self._clean: Any = None
        self._pending: Optional[Dict[str, Any]] = None
        self._cancel = threading.Event()

    # ------------------------------------------------------------------ estado
    def loaded(self) -> bool:
        return self.signature is not None and self.session.base_ready()

    def _state(self) -> Dict[str, Any]:
        s = self.session
        return P.capture_state(card_db=s.card_db, fusion_db=s.fusion_db, deck_db=s.deck_db, drop_db=s.drop_db,
                               starter_deck_db=s.starter_deck_db, graphics_db=s.graphics_db,
                               field_spells_db=s.field_spells_db)

    def _token(self):
        t_ = self.title
        return (self._state(), engine_from_options(self.session), self.mod_name, self.mod_version,
                (t_.logo_name, t_.logo_dither, t_.logo_write_wa, id(t_.logo_picture)),
                (t_.bg_name, t_.bg_prebrighten, t_.bg_seam, t_.bg_write_wa, id(t_.bg_spec)))

    def mark_clean(self) -> None:
        self._clean = self._token() if self.loaded() else None

    def is_dirty(self) -> bool:
        """Hay cambios respecto a lo último cargado / guardado / abierto (cartas, fusiones, pools, motor, datos del MOD)."""
        return bool(self.loaded() and self._clean is not None and self._token() != self._clean)

    def status(self) -> Dict[str, Any]:
        return {"loaded": self.loaded(), "dirty": self.is_dirty(), "project_path": self.project_path,
                "project_name": os.path.basename(self.project_path) if self.project_path else "",
                "mod_name": self.mod_name, "mod_version": self.mod_version,
                "iso_path": self.session.base_iso_path if self.loaded() else ""}

    def set_mod_info(self, name: Optional[str] = None, version: Optional[str] = None) -> Dict[str, Any]:
        if name is not None:
            self.mod_name = str(name).strip()
        if version is not None:
            self.mod_version = str(version).strip()
        return self.status()

    # ------------------------------------------------------------------ cargar la ISO original (solo Vanilla)
    def cancel(self) -> None:
        self._cancel.set()

    def _check_cancel(self) -> None:
        if self._cancel.is_set():
            raise Cancelled()

    def load_original(self, path: str, progress: Progress = None, log_cb=None) -> Dict[str, Any]:
        """Valida la firma Vanilla y, solo si coincide, carga la base. No toca la sesión si falla o se cancela."""
        self._cancel.clear()
        step = (lambda name, n: progress(name, n, 3)) if progress else (lambda *_: None)
        try:
            step("verify", 1)
            chk = vanilla.check_vanilla(path)
            self._check_cancel()
            if not chk["ok"]:
                return dict(chk, path=path)
            step("read", 2)
            nuevo = SuiteSession()
            res = nuevo.load_base(path, log_cb=log_cb)
            if self._cancel.is_set():   # cancelado durante la lectura (atómica): se descarta
                raise Cancelled()
            self.session.__dict__.update(nuevo.__dict__)
            self.signature = chk["encontrado"]
            self._van_state = self._state()
            self.restore_snap = restore_svc.take_original(self.session)
            # La Vanilla cargada ES la ISO original: la prévia, a simulação e o changelog comparam contra ela.
            self.session.apply_original(self.session.baseline_snapshot, path)
            self.project_path = ""
            self._pending = None
            self.mark_clean()
            step("done", 3)
            return dict(chk, path=path, cards=res.card_count, fusions=res.fusion_count, drops=res.drop_count,
                        starter=res.starter_count)
        except Cancelled:
            return {"ok": False, "motivo": "cancelled", "esperado": list(vanilla.VANILLA_SIGNATURES), "encontrado": None, "path": path}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "motivo": "read_error", "esperado": list(vanilla.VANILLA_SIGNATURES), "encontrado": None,
                    "path": path, "error": local(exc)}

    # ------------------------------------------------------------------ guardar
    def save_project(self, path: str) -> Dict[str, Any]:
        if not self.loaded():
            return {"ok": False, "motivo": "no_iso"}
        base_hash = {"slus_sha256": self.signature["slus"], "wa_mrg_sha256": self.signature["wa"]}
        name = self.mod_name or os.path.splitext(os.path.basename(path))[0]
        try:
            ti = self.title
            proj, warns = P.build_project(self._van_state, self._state(), engine=engine_from_options(self.session),
                                          base_hash=base_hash, name=name,
                                          title_picture=ti.logo_picture, title_dither=ti.logo_dither,
                                          title_write_wa=ti.logo_write_wa, title_background=ti.bg_spec)
            if self.mod_version:
                proj.data["mod_version"] = self.mod_version
            out = P.save_project(path, proj)
        except P.ProjectError as exc:
            return {"ok": False, "motivo": "write_error", "error": local(exc)}
        except OSError as exc:
            return {"ok": False, "motivo": "write_error", "error": local(exc)}
        self.project_path = out
        self.mark_clean()
        return {"ok": True, "path": out, "summary": proj.summary(), "warnings": local_all(warns)}

    # ------------------------------------------------------------------ abrir (vista previa + aplicar)
    def open_preview(self, path: str) -> Dict[str, Any]:
        """Lee el proyecto y simula aplicarlo sobre una COPIA de la sesión para listar conflictos; no cambia nada."""
        if not self.loaded():
            return {"ok": False, "motivo": "no_iso"}
        try:
            proj = P.load_project(path)
        except P.ProjectError as exc:
            return {"ok": False, "motivo": "invalid_project", "error": local(exc)}
        want = proj.data.get("base", {})
        got = {"slus_sha256": self.signature["slus"], "wa_mrg_sha256": self.signature["wa"]}
        mismatch = None
        if want.get("slus_sha256") and (want.get("slus_sha256") != got["slus_sha256"]
                                        or want.get("wa_mrg_sha256") != got["wa_mrg_sha256"]):
            mismatch = {"proyecto": {"slus": want.get("slus_sha256"), "wa": want.get("wa_mrg_sha256")},
                        "cargada": {"slus": got["slus_sha256"], "wa": got["wa_mrg_sha256"]}}
        s = self.session
        rep = P.apply_project(proj, card_db=copy.deepcopy(s.card_db), fusion_db=copy.deepcopy(s.fusion_db),
                              deck_db=copy.deepcopy(s.deck_db), drop_db=copy.deepcopy(s.drop_db),
                              starter_deck_db=copy.deepcopy(s.starter_deck_db), graphics_db=copy.deepcopy(s.graphics_db),
                              field_spells_db=None, conflict_policy="keep")
        self._pending = {"project": proj, "path": path, "selected": None}
        return {"ok": True, "path": path, "categories": describe(proj), "name": proj.data.get("name", ""), "mod_version": proj.data.get("mod_version", ""),
                "summary": proj.summary(), "base_mismatch": mismatch,
                "old_version": bool(proj.data.get("fields")),
                "conflicts": [{k: c[k] for k in ("section", "key", "expected", "actual")} for c in rep.conflicts],
                "applied": sum(rep.applied.values()), "warnings": _clean_warnings(proj.warnings + rep.warnings)}

    @staticmethod
    def categories(proj: "P.Project") -> List[Dict[str, Any]]:
        return describe(proj)

    def categories_pending(self) -> List[Dict[str, Any]]:
        return describe(self._pending["project"]) if self._pending else []

    def open_select(self, selected) -> Dict[str, Any]:
        """Escolhe as categorias a importar e recalcula os conflitos só dessa seleção (nada muda na sessão)."""
        if self._pending is None:
            return {"ok": False, "motivo": "no_pending"}
        sel = [str(c) for c in (selected or [])]
        if not sel:
            return {"ok": False, "motivo": "nothing_selected"}
        avail = {c["id"] for c in self.categories_pending()}
        if any(c not in avail for c in sel):
            return {"ok": False, "motivo": "bad_category"}
        s = self.session
        rep = P.apply_project(filter_project(self._pending["project"], sel), card_db=copy.deepcopy(s.card_db),
                              fusion_db=copy.deepcopy(s.fusion_db), deck_db=copy.deepcopy(s.deck_db),
                              drop_db=copy.deepcopy(s.drop_db), starter_deck_db=copy.deepcopy(s.starter_deck_db),
                              graphics_db=copy.deepcopy(s.graphics_db), field_spells_db=None, conflict_policy="keep")
        self._pending["selected"] = [c["id"] for c in self.categories_pending() if c["id"] in sel]
        return {"ok": True, "selected": list(self._pending["selected"]), "applied": sum(rep.applied.values()),
                "conflicts": [{k: c[k] for k in ("section", "key", "expected", "actual")} for c in rep.conflicts]}

    def open_apply(self, policy: str = "keep") -> Dict[str, Any]:
        """Aplica o projeto da última vista prévia (só as categorias escolhidas; sem escolha = todas, como antes).
        policy: keep (conservar a sessão) | overwrite (usar o projeto)."""
        if self._pending is None:
            return {"ok": False, "motivo": "no_pending"}
        if policy not in ("keep", "overwrite"):
            return {"ok": False, "motivo": "bad_policy"}
        full_proj, path = self._pending["project"], self._pending["path"]
        chosen = self._pending.get("selected")
        avail = [c["id"] for c in describe(full_proj)]
        partial = bool(chosen) and set(chosen) != set(avail)
        proj = filter_project(full_proj, chosen) if partial else full_proj
        s = self.session
        rep = P.apply_project(proj, card_db=s.card_db, fusion_db=s.fusion_db, deck_db=s.deck_db, drop_db=s.drop_db,
                              starter_deck_db=s.starter_deck_db, graphics_db=s.graphics_db, field_spells_db=None,
                              conflict_policy=policy)
        o = s.options
        if not partial or "engine" in chosen:
            e = rep.engine
            o.engine_mode, o.drop_multiplier = "suite", str(e["drop_multiplier"])
            o.starchip_bonus, o.allow_8bit = str(e["starchip_bonus"]), bool(e["allow_8bit_drops"])
            o.remove_engine, o.restore_atan_table = bool(e["remove_engine"]), bool(e["restore_atan_table"])
        if not partial:
            self.mod_name = str(proj.data.get("name", "") or "")
            self.mod_version = str(proj.data.get("mod_version", "") or "")
            self.project_path = path
        title_warnings = self._apply_title(rep)
        self._pending = None
        if not partial:
            self.mark_clean()
        return {"ok": True, "path": path, "partial": partial, "applied": dict(rep.applied), "conflicts": len(rep.conflicts),
                "warnings": _clean_warnings(proj.warnings + rep.warnings + title_warnings), "export_errors": list(rep.export_errors),
                "title": self.title.summary()}

    def _apply_title(self, rep: "P.ApplyReport") -> List[str]:
        """Passa o logo/fundo do projeto ao estado da tela inicial (antes só ficavam no relatório e se perdiam).
        Converte na hora para que a aba já mostre as prévias renderizadas; um erro vira aviso, nunca derruba a importação."""
        warns: List[str] = []
        iso = self.session.base_iso_path
        if rep.title_picture is not None:
            r = self.title.load_logo_from_project(iso, rep.title_picture, rep.title_dither, rep.title_write_wa)
            if not r["ok"]:
                warns.append(str(msg("project.title_load_failed", error=r["error"])))
        if rep.title_background is not None:
            r = self.title.load_background_from_project(iso, rep.title_background)
            if not r["ok"]:
                warns.append(str(msg("project.title_bg_load_failed", error=r["error"])))
        return warns

    def discard_pending(self) -> None:
        self._pending = None

    # ------------------------------------------------------------------ extraer de una ISO de mod
    def extract(self, mod_path: str, name: str, out_path: str, vanilla_path: str = "",
                progress: Progress = None) -> Dict[str, Any]:
        """Crea un .fmproj comparando ``mod_path`` con la Vanilla (la cargada o ``vanilla_path``)."""
        van = vanilla_path or (self.session.base_iso_path if self.loaded() else "")
        if not van:
            return {"ok": False, "motivo": "no_iso"}
        if vanilla_path:
            chk = vanilla.check_vanilla(vanilla_path)
            if not chk["ok"]:
                return dict(chk, path=vanilla_path, quien="vanilla")
        step = (lambda n: progress("extract", n, 2)) if progress else (lambda *_: None)
        if not os.path.isfile(mod_path):
            return {"ok": False, "motivo": "not_found", "quien": "mod"}
        try:
            step(1)
            proj, rep = P.extract_project(mod_path, van, name=name)
            step(2)
            out = P.save_project(out_path, proj)
        except ValueError:
            return {"ok": False, "motivo": "not_an_image", "quien": "mod"}
        except (P.ProjectError, OSError) as exc:
            return {"ok": False, "motivo": "write_error", "error": local(exc)}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "motivo": "read_error", "error": local(exc), "quien": "mod"}
        return {"ok": True, "path": out, "summary": proj.summary(), "complete": rep.complete,
                "warnings": local_all(rep.warnings) + [str(msg(k, **prm)) for k, prm in rep.notes], "unmapped": len(rep.unmapped),
                "unmapped_bytes": sum(r["size"] for r in rep.unmapped), "engine_state": rep.engine_state,
                "mult": proj.engine["drop_multiplier"]}

    # ------------------------------------------------------------------ generar la ROM (diálogo simple, etapa 7 lo amplía)
    def generate_rom(self, out_path: str, progress_cb=None, extra=None, warning_cb=None) -> Dict[str, Any]:
        """``warning_cb(lista) -> bool`` decide si se sigue con advertencias; sin él (por defecto) no se escribe nada."""
        if not self.loaded():
            return {"ok": False, "motivo": "no_iso"}
        issues = self.session.check_export()
        if issues:
            return {"ok": False, "motivo": "blocked", "issues": [getattr(i, "text", str(i)) for i in issues]}
        warned: List[str] = []

        def ask(warnings):   # sin warning_cb el criterio sigue siendo conservador: con advertencias no se escribe nada
            warned.extend(str(w) for w in warnings)
            return bool(warning_cb(list(warnings))) if warning_cb else False
        try:
            res = self.session.build(out_path, progress_cb=progress_cb, warning_cb=ask, extra=extra)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "motivo": "build_error", "error": local(exc)}
        if getattr(res, "aborted", False):
            return {"ok": False, "motivo": "warnings", "warnings": warned}
        if getattr(res, "blocked", False):
            return {"ok": False, "motivo": "blocked", "issues": local_all(getattr(res, "errors", []))}
        if not getattr(res, "success", False):
            return {"ok": False, "motivo": "build_error", "error": "; ".join(local_all(getattr(res, "errors", [])))}
        return {"ok": True, "iso": res.output_iso, "bin": getattr(res, "output_bin", ""), "cue": res.output_cue,
                "changelog": res.output_changelog, "warnings": warned}


def _clean_warnings(items: List[str]) -> List[str]:
    """Sin el aviso de los campos de duelo: el diálogo de proyecto antiguo ya lo explica."""
    return local_all(w for w in items if "duelo" not in w.lower())


def file_types(kind: str):
    """Etiquetas traducidas de los filtros de los selectores nativos: ``iso`` | ``project`` | ``image`` | ``png`` | ``any``."""
    if kind == "iso":
        return (t("ui.files.disc_images"), t("ui.files.all"))
    if kind == "project":
        return (t("ui.files.project"), t("ui.files.all"))
    if kind == "image":
        return (t("ui.files.images"), t("ui.files.all"))
    if kind == "png":
        return (t("ui.files.png"), t("ui.files.all"))
    if kind == "log":
        return (t("ui.files.log"), t("ui.files.all"))
    if kind == "markdown":
        return (t("ui.files.markdown"), t("ui.files.all"))
    return (t("ui.files.all"),)
