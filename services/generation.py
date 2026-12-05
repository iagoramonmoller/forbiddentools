"""Generación de la ROM (sin Tkinter): validación previa, traducción de los mensajes del núcleo, trabajo en hilo y resultado.

El núcleo (``core.builder``) solo se tocó para poder cancelar (``docs/CORE_CANCELAR.md``). Sus avisos y errores salen en español: aquí se reconocen los patrones conocidos y
se devuelven con una clave del catálogo (``gen.*``); lo que no se reconoce se entrega tal cual y se anota en
``docs/GERACAO_MENSAGENS_NAO_MAPEADAS.md``.

La compilación escribe en una carpeta temporal dentro de la carpeta de salida y solo al final (tras verificar y exportar el
parche, si se pidieron) mueve los archivos a su sitio con ``os.replace``: un fallo o una cancelación no dejan nada a medias.
"""
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from core.cdrom import BuildCancelled

from services import bps
from services import cards as cards_svc
from services import i18n
from services import patcher_pack
from services import patchexport
from services import prefs as prefs_svc
from services import vanilla
from services import verify_image
from services.i18n import msg, t
from services.project_flow import ProjectFlow

STAGES = ("prepare", "write", "edc", "verify", "patch")     # verify y patch solo salen si se pidieron
_STAGE_FROM = ((0.78, "edc"), (0.50, "write"), (0.0, "prepare"))   # etapas del núcleo (avance 0..1)
TMP_PREFIX = ".fm_tmp_"
PATCH_DIR_SUFFIX = "_patch"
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


def existing_files(path: str, options: Optional["GenOptions"] = None) -> List[str]:
    """Archivos de salida que ya existen y se sobrescribirían: .bin/.iso/.cue y changelog (si se graba la imagen) y la carpeta del
    parche (si se exporta). Sin ``options`` se asume solo la imagen."""
    o = options or GenOptions()
    stem = os.path.splitext(path)[0]
    folder = os.path.dirname(path) or "."
    cands = [stem + ".bin", stem + ".cue"] if o.write_image else []
    if o.write_iso:
        cands.append(stem + ".iso")
    if o.write_changelog and os.path.isdir(folder):
        cands += [os.path.join(folder, n) for n in os.listdir(folder)
                  if n.lower().startswith(os.path.basename(stem).lower() + "_changelog")]
    if o.export_patch:
        cands.append(patch_folder(path))
    if o.save_project:
        cands.append(stem + ".fmproj")
    return [os.path.basename(p) + (os.sep if os.path.isdir(p) else "") for p in cands if os.path.exists(p)]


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
    p = prefs_svc.load_prefs()
    folder = p.get("gen_folder") or ""
    if not (folder and os.path.isdir(folder)):
        folder = default_folder(flow)        # carpeta de salida por defecto de Preferencias; si no existe, la de la ISO original
    opts = options_from(prefs=p)
    return {"ok": True, "items": items, "blocked": issues, "name": suggest_name(flow), "folder": folder,
            "options": {"write_image": opts.write_image, "write_iso": opts.write_iso, "write_changelog": opts.write_changelog,
                        "export_patch": opts.export_patch, "include_patcher": bool(p.get("gen_include_patcher", True)),
                        "save_project": opts.save_project, "verify_after": opts.verify_after, "verify_before": opts.verify_before},
            "patcher_available": patcher_pack.available()}


# ---------------------------------------------------------------- resultado
def patch_folder(out_path: str) -> str:
    return os.path.splitext(out_path)[0] + PATCH_DIR_SUFFIX


def render_checks(checks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Filas de la verificación para el diálogo del resultado: ``{id, ok, label}`` (sin el hash, que va aparte)."""
    rows = []
    for c in checks:
        if c["id"] == "size":
            label = msg("gen.verify_size", size=size_text(c["size"])) if c["ok"] else msg("gen.verify_size_bad", size=size_text(c["size"]), expected=size_text(c["expected"]))
        elif c["id"] == "iso":
            label = msg("gen.verify_iso", files=c["files"]) if c["ok"] else msg("gen.verify_iso_bad")
        elif c["id"] == "sectors":
            label = msg("gen.verify_sectors", changed=number(c["changed"])) if c["ok"] else msg("gen.verify_sectors_bad", bad=number(c["bad"]), changed=number(c["changed"]))
        elif c["id"] == "files":
            label = msg("gen.verify_files") if c["ok"] else msg("gen.verify_files_bad", names=", ".join(c["outside"]) or "?")
        else:
            continue
        rows.append({"id": c["id"], "ok": bool(c["ok"]), "label": str(label)})
    return rows


def describe_success(res: Dict[str, Any], out_path: str, sha256: str = "", extra_files: Optional[List[tuple]] = None) -> Dict[str, Any]:
    files = []
    entries = [("bin", res.get("bin")), ("iso", res.get("iso")), ("cue", res.get("cue")), ("changelog", res.get("changelog"))]
    for kind, path in entries + list(extra_files or []):
        if path and os.path.isfile(path) and not any(f["path"] == path for f in files):
            size = os.path.getsize(path)
            files.append({"kind": kind, "name": os.path.basename(path), "path": path, "size": size, "size_text": size_text(size)})
    main = next((f for f in files if f["kind"] in ("bin", "iso")), None)
    digest = sha256 or (file_sha256(main["path"]) if main else "")
    return {"ok": True, "files": files, "folder": os.path.dirname(out_path), "sha256": digest, "sha256_short": short_hash(digest),
            "changelog": res.get("changelog") or "", "image": main["path"] if main else out_path,
            "verified": False, "checks": [], "patch": None}


@dataclass
class GenOptions:
    """Qué produce la generación (todo desmarcable). ``write_image``: .bin y .cue; ``write_iso``: la copia .iso; ``write_changelog``;
    ``export_patch``: parche BPS + manifest.json en ``<nombre>_patch``; ``include_patcher``: copia del aplicador junto al parche;
    ``save_project``: .fmproj junto a la salida con el mismo nombre; ``verify_before``: firma de la base antes de empezar;
    ``verify_after``: comprueba la imagen generada (aunque no se publique). Debe haber al menos una salida de imagen o parche
    (``has_output``): el changelog y el proyecto solos no cuentan."""
    write_image: bool = True
    write_iso: bool = True
    write_changelog: bool = True
    export_patch: bool = False
    include_patcher: bool = False
    save_project: bool = False
    verify_before: bool = False
    verify_after: bool = False

    def has_output(self) -> bool:
        return bool(self.write_image or self.write_iso or self.export_patch)

    def normalized(self) -> "GenOptions":
        self.include_patcher = bool(self.include_patcher and self.export_patch and patcher_pack.available())
        return self


def options_from(form: Optional[Dict[str, Any]] = None, prefs: Optional[Dict[str, Any]] = None) -> GenOptions:
    """Opciones a partir de las preferencias (``gen_*``) y de lo marcado en el formulario (que manda)."""
    p = prefs if prefs is not None else prefs_svc.load_prefs()
    f = form or {}

    def pick(key: str) -> bool:
        return bool(f.get(key, p.get("gen_" + key, prefs_svc.GEN_DEFAULTS.get("gen_" + key, False))))
    return GenOptions(write_image=pick("write_image"), write_iso=pick("write_iso"), write_changelog=pick("write_changelog"),
                      export_patch=pick("export_patch"), include_patcher=pick("include_patcher"), save_project=pick("save_project"),
                      verify_before=pick("verify_before"), verify_after=pick("verify_after")).normalized()


class _Fail(Exception):
    """Fallo de una etapa posterior al núcleo: ``text`` ya viene traducido; ``stage`` es la etapa de la barra."""

    def __init__(self, text: str, stage: str, partial: bool = False):
        super().__init__(text)
        self.text, self.stage, self.partial = text, stage, partial


class GenerationJob:
    """Una compilación en un hilo. ``emit`` recibe dicts ``{"phase": "progress"|"warnings"|"done", ...}``.

    Con advertencias el hilo se detiene hasta que ``decide(True|False)`` responde (igual que la GUI Tk: no se escribe nada
    sin que el usuario elija continuar). ``cancel()`` interrumpe en cualquier etapa: se borra lo temporal y no se publica nada."""

    def __init__(self, flow: ProjectFlow, out_path: str, emit: Callable[[Dict[str, Any]], None], extra: Optional[Dict[str, Any]] = None,
                 log: Optional[Callable[[str, str], None]] = None, options: Optional[GenOptions] = None):
        self.flow, self.out_path, self.emit, self.extra = flow, out_path, emit, extra
        self.log = log or (lambda text, level="info": None)
        self.options = (options or GenOptions()).normalized()
        self.thread: Optional[threading.Thread] = None
        self.last = 0.0
        self.result: Optional[Dict[str, Any]] = None
        self.warnings: List[Dict[str, Any]] = []
        self._answer = False
        self._event = threading.Event()
        self._cancel = threading.Event()
        self.stages = self.stage_list(self.options)
        self._span = self._spans()
        self._stage = STAGES[0]

    @staticmethod
    def stage_list(o: GenOptions) -> List[str]:
        return ["prepare", "write", "edc"] + (["verify"] if o.verify_after else []) + (["patch"] if o.export_patch else [])

    def _spans(self) -> Dict[str, tuple]:
        """Tramo (inicio, fin) de la barra (0..1) de cada bloque: el núcleo ocupa lo que dejan la verificación y el parche."""
        weights = {"core": 60.0, "verify": 10.0 if "verify" in self.stages else 0.0, "patch": 30.0 if "patch" in self.stages else 0.0}
        total, start, out = sum(weights.values()), 0.0, {}
        for k in ("core", "verify", "patch"):
            out[k] = (start / total, (start + weights[k]) / total)
            start += weights[k]
        return out

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, name="rom-build", daemon=True)
        self.thread.start()

    def join(self, timeout: Optional[float] = None) -> None:
        if self.thread:
            self.thread.join(timeout)

    def decide(self, proceed: bool) -> None:
        self._answer = bool(proceed)
        self._event.set()

    def cancel(self) -> None:
        self._cancel.set()
        self.decide(False)

    def _cancelled(self) -> bool:
        return self._cancel.is_set()

    # -- progreso
    def _emit_progress(self, block: str, frac: float, stage: str) -> None:
        a, b = self._span[block]
        self._stage = stage
        self.emit({"phase": "progress", "value": round((a + (b - a) * max(0.0, min(1.0, frac))) * 100, 1), "stage": stage})

    def _progress(self, value: float, _text: str) -> None:
        self.last = float(value)
        self._emit_progress("core", self.last, stage_for(self.last))

    def _ask(self, warnings: List[str]) -> bool:
        self.warnings = [translate(w) for w in warnings]
        for w in self.warnings:
            self.log(w["text"], "warn")
        self._event.clear()
        self.emit({"phase": "warnings", "count": len(self.warnings), "items": [w["text"] for w in self.warnings]})
        self._event.wait()
        return self._answer

    # -- hilo
    def _reference_path(self) -> str:
        s = self.flow.session
        mod = getattr(s, "imported_mod_path", "")
        return mod if (mod and getattr(s.options, "import_cpu_ai", False) and os.path.isfile(mod)) else s.base_iso_path

    def _check_base(self) -> None:
        self.emit({"phase": "progress", "value": 0.0, "stage": "prepare"})
        res = vanilla.check_vanilla(self.flow.session.base_iso_path)
        if not res["ok"]:
            raise _Fail(str(msg("gen.err_base_not_vanilla", path=self.flow.session.base_iso_path)), "prepare")

    def _run(self) -> None:
        self.log(str(msg("gen.log_start", path=self.out_path)), "info")
        try:
            self.result = self._build()
        except (BuildCancelled, bps.BpsCancelled, verify_image.VerifyCancelled):
            self.result = {"ok": False, "motivo": "cancelled", "nothing_written": True}
        except _Fail as exc:
            self.result = {"ok": False, "motivo": "failed", "error": exc.text, "stage": exc.stage, "nothing_written": not exc.partial}
        except Exception as exc:  # noqa: BLE001  - el hilo nunca debe morir sin avisar a la pantalla
            self.result = self._failed(str(exc) or exc.__class__.__name__)
        r = self.result
        if r["ok"]:
            self.log(str(msg("gen.log_done", path=r["image"])), "info")
        elif r.get("motivo") == "declined":
            self.log(str(msg("gen.log_declined")), "warn")
        elif r.get("motivo") == "cancelled":
            self.log(str(msg("gen.log_cancelled")), "warn")
        else:
            self.log(str(msg("gen.log_failed", error=r.get("error") or r.get("motivo", ""))), "error")
        self.emit({"phase": "done", "result": r})

    def _build(self) -> Dict[str, Any]:
        o = self.options
        folder = os.path.dirname(os.path.abspath(self.out_path))
        stem = os.path.splitext(os.path.basename(self.out_path))[0]
        if o.verify_before:
            self._check_base()
        os.makedirs(folder, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix=TMP_PREFIX, dir=folder)
        try:
            tmp_out = os.path.join(tmp, os.path.basename(self.out_path))
            extra = dict(self.extra or {})
            extra["cancel_cb"] = self._cancelled
            if not o.write_iso:
                extra["write_iso_copy"] = False        # el núcleo no hace la copia .iso (por defecto la hace)
            res = self.flow.generate_rom(tmp_out, progress_cb=self._progress, extra=extra, warning_cb=self._ask)
            if not res.get("ok"):
                return self._describe_failure(res)
            image = res.get("bin") or ""
            local = bool(image) and os.path.dirname(os.path.abspath(image)) == os.path.abspath(tmp)
            sha, checks = "", []
            if "verify" in self.stages and local:
                self._emit_progress("verify", 0.0, "verify")
                vr = verify_image.verify_image(image, self._reference_path(), cancel=self._cancelled,
                                               progress=lambda f: self._emit_progress("verify", f, "verify"))
                sha, checks = vr["sha256"], render_checks(vr["checks"])
                if not vr["ok"]:
                    bad = next((c for c in checks if not c["ok"]), {"label": ""})
                    raise _Fail(str(msg("gen.err_verify", check=bad["label"])), "verify")
                self.log(str(msg("gen.log_verified", sha=short_hash(sha))), "info")
            patch_info = None
            tmp_patch = os.path.join(tmp, "patch")
            if o.export_patch and local:
                self._emit_progress("patch", 0.0, "patch")
                os.makedirs(tmp_patch)
                try:
                    pe = patchexport.export_patch(self.flow.session.base_iso_path, image, tmp_patch, stem, cancel=self._cancelled,
                                                  progress=lambda f: self._emit_progress("patch", f, "patch"))
                except patchexport.PatchExportError:
                    raise _Fail(str(msg("gen.err_patch")), "patch")
                patch_info = pe
                sha = sha or pe["manifest_data"]["output"]["sha256"]
            tmp_project = ""
            if o.save_project:
                tmp_project = self._save_project(tmp, stem)
            if self._cancelled():
                raise BuildCancelled()
            return self._publish(res, tmp, folder, stem, sha, checks, patch_info, tmp_project)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _save_project(self, tmp: str, stem: str) -> str:
        """Guarda el .fmproj en la carpeta temporal (se publica con el resto); devuelve su ruta o lanza ``_Fail``."""
        flow = self.flow
        keep = (flow.project_path, flow._clean)
        r = flow.save_project(os.path.join(tmp, stem + ".fmproj"))
        flow.project_path, flow._clean = keep       # hasta publicar, el proyecto «actual» y el aviso de cambios siguen como estaban
        if not r.get("ok"):
            raise _Fail(str(msg("gen.err_project", error=str(r.get("error") or r.get("motivo") or ""))), "edc")
        return r["path"]

    def _publish(self, res: Dict[str, Any], tmp: str, folder: str, stem: str, sha: str, checks: List[Dict[str, Any]],
                 patch_info: Optional[Dict[str, Any]], tmp_project: str = "") -> Dict[str, Any]:
        """Último paso: mueve lo temporal a la carpeta de salida (reemplazando). Después de esto ya no se puede cancelar."""
        o, done_paths = self.options, []
        final = dict(res)

        def place(src: str, dst: str) -> None:
            try:
                os.replace(src, dst)
            except OSError as exc:
                raise _Fail(str(msg("gen.err_publish", file=os.path.basename(dst), error=str(exc))), "edc", partial=bool(done_paths)) from exc
            done_paths.append(dst)

        def local(p: Any) -> bool:
            return bool(p) and os.path.dirname(os.path.abspath(p)) == os.path.abspath(tmp)

        try:
            for key in ("bin", "iso", "cue", "changelog"):
                p = res.get(key)
                if not local(p):
                    continue
                wanted = {"bin": o.write_image, "cue": o.write_image, "iso": o.write_iso, "changelog": o.write_changelog}[key]
                if not wanted:
                    final[key] = ""
                    continue
                dst = os.path.join(folder, os.path.basename(p))
                place(p, dst)
                final[key] = dst
            extra_files: List[tuple] = []
            if tmp_project:
                dst = os.path.join(folder, stem + ".fmproj")
                place(tmp_project, dst)
                self.flow.project_path = dst
                self.flow.mark_clean()
                extra_files.append(("project", dst))
            patch_summary = None
            if patch_info:
                pdir = os.path.join(folder, stem + PATCH_DIR_SUFFIX)
                os.makedirs(pdir, exist_ok=True)
                for key, kind in (("patch", "patch"), ("manifest", "manifest")):
                    dst = os.path.join(pdir, os.path.basename(patch_info[key]))
                    place(patch_info[key], dst)
                    extra_files.append((kind, dst))
                patcher_exe = ""
                if o.include_patcher:
                    try:
                        patcher_exe = patcher_pack.copy_to(pdir)[0]
                    except OSError as exc:
                        raise _Fail(str(msg("gen.err_publish", file=patcher_pack.EXE_NAME, error=str(exc))), "patch", partial=True) from exc
                    extra_files.append(("patcher", patcher_exe))
                patch_summary = {"folder": pdir, "patch": os.path.join(pdir, os.path.basename(patch_info["patch"])),
                                 "patch_size": patch_info["patch_size"], "patch_size_text": size_text(patch_info["patch_size"]),
                                 "patcher": bool(patcher_exe)}
                self.log(str(msg("gen.log_patch", path=patch_summary["patch"], size=patch_summary["patch_size_text"])), "info")
        except _Fail:
            raise
        out_path = self.out_path if (o.write_image or o.write_iso) else os.path.join(folder, stem + ".bin")
        desc = describe_success(final, out_path, sha256=sha, extra_files=extra_files)
        desc["verified"] = bool(checks) and all(c["ok"] for c in checks)
        desc["checks"] = checks
        desc["patch"] = patch_summary
        desc["folder"] = folder
        desc["options"] = {"write_image": o.write_image, "write_iso": o.write_iso, "write_changelog": o.write_changelog,
                           "export_patch": o.export_patch, "save_project": o.save_project, "verify_after": "verify" in self.stages}
        if not (o.write_image or o.write_iso):
            desc["image"] = ""
        return desc

    def _failed(self, error: str) -> Dict[str, Any]:
        return {"ok": False, "motivo": "failed", "error": translate_error(error)["text"], "stage": stage_for(self.last) if self._stage in
                ("prepare", "write", "edc") else self._stage, "nothing_written": True}

    def _describe_failure(self, res: Dict[str, Any]) -> Dict[str, Any]:
        motivo = res.get("motivo")
        if motivo == "warnings":
            if self._cancelled():
                return {"ok": False, "motivo": "cancelled", "nothing_written": True}
            return {"ok": False, "motivo": "declined", "nothing_written": True, "warnings": [w["text"] for w in self.warnings]}
        if motivo == "blocked":
            raw = res.get("issues") or []
            return {"ok": False, "motivo": "blocked", "nothing_written": True,
                    "issues": [translate_error(str(i))["text"] for i in raw]}
        if motivo == "no_iso":
            return {"ok": False, "motivo": "no_iso", "nothing_written": True}
        return self._failed(str(res.get("error") or motivo or ""))
