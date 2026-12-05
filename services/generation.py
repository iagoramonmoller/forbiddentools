"""Generación de la ROM (sin Tkinter): validación previa, traducción de los mensajes del núcleo, trabajo en hilo y resultado.

El núcleo (``core.builder``) no se toca. Sus avisos y errores salen en español: aquí se reconocen los patrones conocidos y
se devuelven con una clave del catálogo (``gen.*``); lo que no se reconoce se entrega tal cual y se anota en
``docs/GERACAO_MENSAGENS_NAO_MAPEADAS.md``. El núcleo no admite cancelar una compilación en marcha (solo decidir ante las
advertencias), por eso no hay «cancelar» durante la escritura.
"""
import hashlib
import json
import os
import re
import threading
import unicodedata
from typing import Any, Callable, Dict, List, Optional

from services import cards as cards_svc
from services import i18n
from services.i18n import msg, t
from services.project_flow import ProjectFlow

STAGES = ("prepare", "write", "edc", "files")
_STAGE_FROM = ((0.92, "files"), (0.78, "edc"), (0.50, "write"), (0.0, "prepare"))
WRITE_STARTS_AT = 0.78          # a partir de aquí el núcleo ya escribe en disco
_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
IMAGE_EXTS = (".bin", ".iso")

# Patrones de los mensajes en español del núcleo -> clave del catálogo: datos en core_patterns.json (no son texto de interfaz).
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "core_patterns.json"), encoding="utf-8") as _fh:
    _PATTERNS = json.load(_fh)
_WARNINGS = tuple((p, k, tuple(n)) for p, k, n in _PATTERNS["warnings"])
_TITLE_DETAILS = tuple((p, k, tuple(n)) for p, k, n in _PATTERNS["title_details"])
_ERRORS = tuple((p, k, tuple(n)) for p, k, n in _PATTERNS["errors"])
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
_AREA_ROUTES = (
    ("validation.collect_export_errors_1", "engine"),
    ("validation.collect_export_errors_3", "cards"),
    ("validation.collect_export_errors_12", "fusions"),
    ("validation.starter_deck_problems_1", "starter"),
    ("validation.pool_sum_problems_3", "drops"),
)


def _params(names, groups) -> Dict[str, Any]:
    return {n: g for n, g in zip(names, groups) if n != "_"}


def translate(text: str, table=_WARNINGS) -> Dict[str, Any]:
    """Texto de un aviso/error del núcleo en el idioma activo. ``mapped`` False = patrón desconocido (se deja el original).

    Los avisos del conversor de la pantalla inicial llevan un prefijo y un detalle: el prefijo siempre se traduce y el
    detalle solo si se conoce (si no, ``mapped`` es False y el detalle queda tal cual)."""
    raw = str(text)
    for pattern, key, names in table:
        m = re.match(pattern, raw)
        if not m:
            continue
        params = _params(names, m.groups())
        mapped = True
        if key in ("gen.warn_title", "gen.warn_title_bg"):
            inner = translate(params["detail"], _TITLE_DETAILS)
            params["detail"], mapped = inner["text"], inner["mapped"]
        return {"text": str(_RENDER[key](params)), "raw": raw, "mapped": mapped}
    return {"text": raw, "raw": raw, "mapped": False}


def translate_error(text: str) -> Dict[str, Any]:
    return translate(text, _ERRORS)


def stage_for(progress: float) -> str:
    """Etapa de la barra para el avance (0..1) que informa el núcleo."""
    for start, stage in _STAGE_FROM:
        if progress >= start:
            return stage
    return STAGES[0]


# ---------------------------------------------------------------- formato
def number(n: int) -> str:
    """Entero con separador de millares del idioma activo (3.412 en pt/es, 3,412 en en)."""
    sep = "," if i18n.get_language() == "en" else "."
    return f"{int(n):,}".replace(",", sep)


def size_text(n: int) -> str:
    dec = "." if i18n.get_language() == "en" else ","
    if n >= 1 << 30:
        return str(msg("gen.size_gb", n=f"{n / (1 << 30):.1f}".replace(".", dec)))
    if n >= 1 << 20:
        v = n / (1 << 20)
        return str(msg("gen.size_mb", n=(f"{v:.0f}" if v >= 100 else f"{v:.1f}").replace(".", dec)))
    if n >= 1 << 10:
        return str(msg("gen.size_kb", n=f"{max(1, round(n / 1024))}"))
    return str(msg("gen.size_b", n=n))


def short_hash(digest: str) -> str:
    return f"{digest[:8]}…{digest[-4:]}" if len(digest) > 14 else digest


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(8 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------- nombre y carpeta de salida
def _slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^A-Za-z0-9.]+", "_", plain).strip("_")


def suggest_name(flow: ProjectFlow) -> str:
    """Nombre de salida sugerido (sin extensión): del MOD y su versión; sin MOD, el nombre por defecto de la sesión."""
    base = _slug(flow.mod_name)
    if not base:
        return os.path.splitext(flow.session.default_output_name())[0]
    ver = _slug(flow.mod_version)
    return "_".join(p for p in ("YGO_FM", base, ver) if p)


def default_folder(flow: ProjectFlow) -> str:
    return os.path.dirname(flow.session.base_iso_path) if flow.session.base_iso_path else ""


def clean_name(name: str) -> str:
    n = (name or "").strip()
    stem, ext = os.path.splitext(n)
    return stem if ext.lower() in IMAGE_EXTS else n


def output_path(folder: str, name: str) -> Dict[str, Any]:
    """Ruta de la imagen (.bin) a partir de carpeta y nombre; ``error`` si el nombre o la carpeta no sirven."""
    stem = clean_name(name)
    if not stem or stem in (".", "..") or _BAD_NAME.search(stem):
        return {"ok": False, "error": str(msg("gen.bad_name"))}
    if not folder:
        return {"ok": False, "error": str(msg("gen.no_folder"))}
    if os.path.exists(folder) and not os.path.isdir(folder):
        return {"ok": False, "error": str(msg("gen.bad_folder", folder=folder))}
    return {"ok": True, "path": os.path.join(folder, stem + ".bin"), "stem": stem}


def existing_files(path: str) -> List[str]:
    """Archivos de salida que ya existen y la compilación sobrescribiría (.bin, .iso, .cue y el changelog)."""
    stem = os.path.splitext(path)[0]
    cands = [stem + ".bin", stem + ".iso", stem + ".cue"]
    cands += [os.path.join(os.path.dirname(path), n) for n in os.listdir(os.path.dirname(path) or ".")
              if n.lower().startswith(os.path.basename(stem).lower() + "_changelog")] if os.path.isdir(os.path.dirname(path) or ".") else []
    return [os.path.basename(p) for p in cands if os.path.exists(p)]


# ---------------------------------------------------------------- validación previa
def _area_route(area: str) -> str:
    for key, route in _AREA_ROUTES:
        if area == t(key):
            return route
    return ""


def issue_rows(issues: List[Any]) -> List[Dict[str, Any]]:
    return [{"area": str(getattr(i, "area", "")), "text": str(getattr(i, "msg", i)), "card_id": int(getattr(i, "card_id", 0) or 0),
             "route": _area_route(str(getattr(i, "area", "")))} for i in issues]


def precheck(flow: ProjectFlow) -> Dict[str, Any]:
    """Lista de comprobaciones antes de generar. ``blocked`` = errores que impiden la generación (mismos que la GUI Tk)."""
    if not flow.loaded():
        return {"ok": False, "motivo": "no_iso"}
    session = flow.session
    issues = issue_rows(session.check_export())
    drops_bad = [i for i in issues if i["route"] == "drops"]
    cap = cards_svc.text_capacity(session.card_db)
    items = [
        {"id": "base", "status": "ok", "label": str(msg("gen.check_base")), "detail": str(msg("ui.prefs.verified"))},
        {"id": "pools", "status": "error" if drops_bad else "ok", "label": str(msg("gen.check_pools")),
         "detail": str(msg("gen.check_pools_bad", n=len(drops_bad)) if drops_bad else msg("gen.check_pools_ok"))},
        {"id": "text", "status": "error" if (cap["over"] or cap["status"] != "ok") else "ok", "label": str(msg("gen.check_text")),
         "detail": (str(msg("gen.check_text_bytes", needed=number(cap["needed"]), capacity=number(cap["capacity"]))) if cap["capacity"] else "")
                   + ((" · " + str(msg("gen.check_text_over"))) if cap["over"] or cap["status"] != "ok" else "")},
    ]
    return {"ok": True, "items": items, "blocked": issues, "name": suggest_name(flow), "folder": default_folder(flow)}


# ---------------------------------------------------------------- resultado
def describe_success(res: Dict[str, Any], out_path: str) -> Dict[str, Any]:
    files = []
    for kind, path in (("bin", res.get("bin")), ("iso", res.get("iso")), ("cue", res.get("cue")), ("changelog", res.get("changelog"))):
        if path and os.path.isfile(path) and not any(f["path"] == path for f in files):
            size = os.path.getsize(path)
            files.append({"kind": kind, "name": os.path.basename(path), "path": path, "size": size, "size_text": size_text(size)})
    main = next((f for f in files if f["kind"] in ("bin", "iso")), None)
    digest = file_sha256(main["path"]) if main else ""
    return {"ok": True, "files": files, "folder": os.path.dirname(out_path), "sha256": digest, "sha256_short": short_hash(digest),
            "changelog": res.get("changelog") or "", "image": main["path"] if main else out_path}


class GenerationJob:
    """Una compilación en un hilo. ``emit`` recibe dicts ``{"phase": "progress"|"warnings"|"done", ...}``.

    Con advertencias el hilo se detiene hasta que ``decide(True|False)`` responde (igual que la GUI Tk: no se escribe nada
    sin que el usuario elija continuar)."""

    def __init__(self, flow: ProjectFlow, out_path: str, emit: Callable[[Dict[str, Any]], None], extra: Optional[Dict[str, Any]] = None,
                 log: Optional[Callable[[str, str], None]] = None):
        self.flow, self.out_path, self.emit, self.extra = flow, out_path, emit, extra
        self.log = log or (lambda text, level="info": None)
        self.thread: Optional[threading.Thread] = None
        self.last = 0.0
        self.result: Optional[Dict[str, Any]] = None
        self.warnings: List[Dict[str, Any]] = []
        self._answer = False
        self._event = threading.Event()

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, name="rom-build", daemon=True)
        self.thread.start()

    def join(self, timeout: Optional[float] = None) -> None:
        if self.thread:
            self.thread.join(timeout)

    def decide(self, proceed: bool) -> None:
        self._answer = bool(proceed)
        self._event.set()

    # -- hilo
    def _progress(self, value: float, _text: str) -> None:
        self.last = float(value)
        self.emit({"phase": "progress", "value": round(self.last * 100, 1), "stage": stage_for(self.last)})

    def _ask(self, warnings: List[str]) -> bool:
        self.warnings = [translate(w) for w in warnings]
        for w in self.warnings:
            self.log(w["text"], "warn")
        self._event.clear()
        self.emit({"phase": "warnings", "count": len(self.warnings), "items": [w["text"] for w in self.warnings]})
        self._event.wait()
        return self._answer

    def _run(self) -> None:
        self.log(str(msg("gen.log_start", path=self.out_path)), "info")
        try:
            res = self.flow.generate_rom(self.out_path, progress_cb=self._progress, extra=self.extra, warning_cb=self._ask)
            self.result = self._describe(res)
        except Exception as exc:  # noqa: BLE001  - el hilo nunca debe morir sin avisar a la pantalla
            self.result = self._failed(str(exc) or exc.__class__.__name__)
        r = self.result
        if r["ok"]:
            self.log(str(msg("gen.log_done", path=r["image"])), "info")
        elif r.get("motivo") == "declined":
            self.log(str(msg("gen.log_declined")), "warn")
        else:
            self.log(str(msg("gen.log_failed", error=r.get("error") or r.get("motivo", ""))), "error")
        self.emit({"phase": "done", "result": r})

    def _failed(self, error: str) -> Dict[str, Any]:
        written = self.last >= WRITE_STARTS_AT
        return {"ok": False, "motivo": "failed", "error": translate_error(error)["text"], "stage": stage_for(self.last),
                "nothing_written": not written}

    def _describe(self, res: Dict[str, Any]) -> Dict[str, Any]:
        if res.get("ok"):
            return describe_success(res, self.out_path)
        motivo = res.get("motivo")
        if motivo == "warnings":
            return {"ok": False, "motivo": "declined", "nothing_written": True, "warnings": [w["text"] for w in self.warnings]}
        if motivo == "blocked":
            raw = res.get("issues") or []
            return {"ok": False, "motivo": "blocked", "nothing_written": True,
                    "issues": [translate_error(str(i))["text"] for i in raw]}
        if motivo == "no_iso":
            return {"ok": False, "motivo": "no_iso", "nothing_written": True}
        return self._failed(str(res.get("error") or motivo or ""))
