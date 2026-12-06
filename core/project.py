"""
Proyecto de la suite (.fmproj): guarda el progreso de edición SIN compilar una ROM.

Un .fmproj es un zip con `project.json` y `assets/*` (PNG de arte, tela inicial, ...). Guarda las
EDICIONES de forma semántica y por campo, siempre relativas a la ISO Vanilla (SLUS-01411), no bytes:
  - cartas (nombre, ATK, DEF, guardian stars, password, costo, descripción): [de, a]
  - fusiones añadidas / eliminadas / con resultado cambiado
  - pesos de los pools Deck y de drop de los 39 duelistas y del mazo inicial (solo cartas cambiadas)
  - campos de duelo, arte de cartas (PNG), tela inicial (PNG) y configuración del motor
  - cabecera: versión del formato y hash SHA-256 del SLUS y WA_MRG de la Vanilla

Como no depende del layout de bytes, un proyecto se puede recargar sobre una Vanilla limpia y compilar con
otro motor, sin heredar nada de una compilación anterior.

El cambio de TIPO de carta queda bloqueado en la suite: no se guarda ni se aplica (se avisa al extraer).
No se ofrece el motor «Vanilla X5 original»: un X5 detectado se mapea al motor de la suite con multiplicador 5.

Módulo Python puro (sin Tkinter). Pillow solo se necesita para arte / tela inicial.
"""

import base64
import datetime
import hashlib
import io
import json
import os
import struct
import tempfile
import zipfile
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.cards import TOTAL_CARDS
from core.drops import DECK_POOL_NAME, NUM_DUELISTS, POOL_NAMES, POOL_TARGET_SUM

FORMAT_NAME = "fmproj"
FORMAT_VERSION = 1
PROJECT_JSON = "project.json"
EXTENSION = ".fmproj"
BASE_NAME = "Yu-Gi-Oh! Forbidden Memories (SLUS-01411)"

# Campos de carta que viajan en el proyecto (el tipo está bloqueado por ahora).
CARD_FIELDS = ("name", "atk", "def", "gs1", "gs2", "password", "star_cost", "description")
LOCKED_CARD_FIELDS = ("type_id",)

ENGINE_DEFAULT: Dict[str, Any] = {
    "mode": "suite",
    "drop_multiplier": 1,
    "starchip_bonus": 0,
    "allow_8bit_drops": False,
    "restore_atan_table": False,
    "remove_engine": False,
}


class ProjectError(Exception):
    """El archivo no es un proyecto válido o no se puede guardar/leer."""


@dataclass
class Project:
    data: Dict[str, Any]
    assets: Dict[str, bytes] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)   # avisos al cargar/extraer

    @property
    def engine(self) -> Dict[str, Any]:
        return self.data.get("engine", dict(ENGINE_DEFAULT))

    def summary(self) -> Dict[str, int]:
        d = self.data
        fus = d.get("fusions", {})
        return {
            "cards": len(d.get("cards", {})),
            "fusions_added": len(fus.get("added", [])),
            "fusions_removed": len(fus.get("removed", [])),
            "fusions_changed": len(fus.get("changed", [])),
            "drop_pools": sum(len(v) for v in d.get("drops", {}).values()),
            "deck_pools": len(d.get("deck_pools", {})),
            "starter_pools": len(d.get("starter", {})),
            "fields": len(d.get("fields", {})),
            "art": len(set(d.get("art", {})) | set(d.get("art_raw", {}))),
            "title": 1 if d.get("title") else 0,
            "title_background": 1 if d.get("title_background") else 0,
        }


# ----------------------------------------------------------------------
# Hash de la base
# ----------------------------------------------------------------------

def hash_base(exe: bytes, wa: bytes) -> Dict[str, str]:
    return {"slus_sha256": hashlib.sha256(bytes(exe)).hexdigest(),
            "wa_mrg_sha256": hashlib.sha256(bytes(wa)).hexdigest()}


def check_base(project: Project, exe: bytes, wa: bytes) -> Optional[str]:
    """None si el SLUS/WA_MRG cargados son los de la Vanilla del proyecto; si no, un aviso legible."""
    want = project.data.get("base", {})
    if not want.get("slus_sha256"):
        return None
    got = hash_base(exe, wa)
    if got["slus_sha256"] == want["slus_sha256"] and got["wa_mrg_sha256"] == want.get("wa_mrg_sha256"):
        return None
    return ("La ISO cargada NO es la Vanilla con la que se creó el proyecto (el hash del SLUS/WA_MRG difiere). "
            "Las ediciones se comprueban una a una: las que no coincidan se informan como conflictos.")


# ----------------------------------------------------------------------
# Captura del estado
# ----------------------------------------------------------------------

def _png_bytes(img: Any) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def picture_to_png(pic: Any) -> bytes:
    from PIL import Image
    im = Image.new("RGBA", (pic.width, pic.height))
    im.putdata([tuple(p) for p in pic.pixels])
    return _png_bytes(im)


def png_to_picture(data: bytes) -> Any:
    from PIL import Image
    from core.title_screen import Picture
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    return Picture(im.width, im.height, [tuple(p) for p in im.getdata()])


def capture_state(card_db=None, fusion_db=None, deck_db=None, drop_db=None, starter_deck_db=None,
                  graphics_db=None, field_spells_db=None) -> Dict[str, Any]:
    """Foto completa y comparable del estado editable (como changelog.take_snapshot, pero con las imágenes)."""
    from core.changelog import take_snapshot
    snap = take_snapshot(card_db=card_db, fusion_db=fusion_db, deck_db=deck_db, drop_db=drop_db,
                         starter_deck_db=starter_deck_db)
    # take_snapshot solo guarda un hash de las imágenes; aquí van completas.
    snap["fields_full"] = {}
    if field_spells_db is not None:
        for fid, f in field_spells_db.fields.items():
            snap["fields_full"][fid] = f.to_dict()
    snap["art_png"] = {}
    snap["art_raw"] = {}
    if graphics_db is not None:
        for cid, img in getattr(graphics_db, "_custom_artworks", {}).items():
            snap["art_png"][cid] = _png_bytes(img)
        for cid, parts in getattr(graphics_db, "_raw_art", {}).items():
            snap["art_raw"][cid] = dict(parts)
    return snap


def default_fields_state() -> Dict[int, Dict[str, Any]]:
    from core.field_spells import FieldSpellDatabase
    return {fid: f.to_dict() for fid, f in FieldSpellDatabase().fields.items()}


# ----------------------------------------------------------------------
# Construcción del proyecto (diff contra la Vanilla)
# ----------------------------------------------------------------------

def _weight_edits(wb: List[int], wa: List[int]) -> Dict[str, List[int]]:
    return {str(i + 1): [wb[i], wa[i]] for i in range(min(len(wb), len(wa))) if wb[i] != wa[i]}


def build_project(base: Dict[str, Any], current: Dict[str, Any], *, engine: Optional[Dict[str, Any]] = None,
                  title_picture: Any = None, title_dither: bool = False, title_write_wa: bool = False,
                  title_background: Any = None,
                  base_hash: Optional[Dict[str, str]] = None, name: str = "",
                  notes: str = "") -> Tuple[Project, List[str]]:
    """
    Compara `current` con `base` (estado de la Vanilla, ambos de `capture_state`) y arma el proyecto.
    Devuelve (proyecto, avisos). Los avisos listan lo que NO se pudo guardar (p. ej. cambios de tipo).
    """
    warnings: List[str] = []
    assets: Dict[str, bytes] = {}
    data: Dict[str, Any] = {
        "format": FORMAT_NAME,
        "format_version": FORMAT_VERSION,
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "name": name,
        "notes": notes,
        "base": dict({"name": BASE_NAME}, **(base_hash or {})),
    }

    # Cartas
    cards: Dict[str, Dict[str, List[Any]]] = {}
    locked: List[int] = []
    for cid in sorted(current["cards"]):
        a, b = current["cards"][cid], base["cards"].get(cid)
        if b is None:
            warnings.append(f"Carta #{cid:03d}: no existe en la Vanilla (carta nueva); no se guarda.")
            continue
        ch = {k: [b[k], a[k]] for k in CARD_FIELDS if a[k] != b[k]}
        if any(a[k] != b[k] for k in LOCKED_CARD_FIELDS):
            locked.append(cid)
        if ch:
            cards[str(cid)] = ch
    if locked:
        warnings.append(f"Cambio de tipo/clase en {len(locked)} carta(s) (p. ej. #{locked[0]:03d}): la suite bloquea "
                        "esa edición, así que no se guarda en el proyecto.")
    data["cards"] = cards

    # Fusiones
    bf, af = base["fusions"], current["fusions"]
    data["fusions"] = {
        "added": [[a, b, af[(a, b)]] for (a, b) in sorted(af) if (a, b) not in bf],
        "removed": [[a, b, bf[(a, b)]] for (a, b) in sorted(bf) if (a, b) not in af],
        "changed": [[a, b, bf[(a, b)], af[(a, b)]] for (a, b) in sorted(af) if (a, b) in bf and af[(a, b)] != bf[(a, b)]],
    }

    # Drops y pool Deck
    drops: Dict[str, Dict[str, Dict[str, List[int]]]] = {}
    for did in sorted(current["drops"]):
        b = base["drops"].get(did)
        if b is None:
            continue
        per = {}
        for pool in POOL_NAMES:
            e = _weight_edits(b["pools"].get(pool, []), current["drops"][did]["pools"].get(pool, []))
            if e:
                per[pool] = e
        if per:
            drops[str(did)] = per
    data["drops"] = drops
    deck_pools: Dict[str, Dict[str, List[int]]] = {}
    for did in sorted(current.get("deck_pools", {})):
        b = base.get("deck_pools", {}).get(did)
        if b is None:
            continue
        e = _weight_edits(b["weights"], current["deck_pools"][did]["weights"])
        if e:
            deck_pools[str(did)] = e
    data["deck_pools"] = deck_pools

    # Mazo inicial
    starter: Dict[str, Dict[str, Any]] = {}
    for idx in sorted(current["starter"]):
        a, b = current["starter"][idx], base["starter"].get(idx)
        if b is None:
            continue
        entry: Dict[str, Any] = {}
        if a["draws"] != b["draws"]:
            entry["draws"] = [b["draws"], a["draws"]]
        e = _weight_edits(b["weights"], a["weights"])
        if e:
            entry["weights"] = e
        if entry:
            starter[str(idx)] = entry
    data["starter"] = starter

    # Campos de duelo (la imagen va como asset de texto base64, tal cual la guarda la suite)
    fields: Dict[str, Dict[str, List[Any]]] = {}
    base_fields = base.get("fields_full") or default_fields_state()
    for fid, a in sorted(current.get("fields_full", {}).items()):
        b = base_fields.get(fid)
        if b is None:
            continue
        ch: Dict[str, List[Any]] = {}
        for k in a:
            if k in ("custom_image_path", "custom_image_b64", "field_id", "wa_offset"):
                continue
            if a[k] != b.get(k):
                ch[k] = [b.get(k), a[k]]
        if a.get("custom_image_b64") != b.get("custom_image_b64"):
            if a.get("custom_image_b64"):
                path = f"assets/field_{fid}.b64"
                assets[path] = a["custom_image_b64"].encode("ascii")
                ch["custom_image"] = [None, path]
            else:
                ch["custom_image"] = [None, None]
        if ch:
            fields[str(fid)] = ch
    data["fields"] = fields

    # Arte de cartas
    art: Dict[str, str] = {}
    for cid, png in sorted(current.get("art_png", {}).items()):
        path = f"assets/art_{cid:03d}.png"
        assets[path] = png
        art[str(cid)] = path
    # Arte fiel (campo OPCIONAL, sem mudar a versão do formato): setores crus; só existe se o projeto tiver arte desse tipo.
    # Cada carta leva, ao lado, uma prévia PNG da arte grande para que suítes antigas (que ignoram `art_raw`) ainda a mostrem.
    art_raw: Dict[str, Dict[str, str]] = {}
    for cid, parts in sorted(current.get("art_raw", {}).items()):
        ent: Dict[str, str] = {}
        for kind in ("mini", "large"):
            if kind in parts:
                path = f"assets/art_raw/{cid:03d}_{kind}.bin"
                assets[path] = bytes(parts[kind])
                ent[kind] = path
        if ent:
            art_raw[str(cid)] = ent
        if "large" in parts and str(cid) not in art:
            try:
                from core.card_graphics import decode_large_block
                ppath = f"assets/art_{cid:03d}.png"
                assets[ppath] = _png_bytes(decode_large_block(parts["large"]))
                art[str(cid)] = ppath
            except ImportError:
                pass
    data["art"] = art
    if art_raw:
        data["art_raw"] = art_raw

    # Tela inicial
    if title_picture is not None:
        assets["assets/title.png"] = picture_to_png(title_picture)
        data["title"] = {"asset": "assets/title.png", "dither": bool(title_dither), "write_wa": bool(title_write_wa)}
    else:
        data["title"] = None

    # Fondo de la tela inicial (core.title_background.BackgroundSpec: imagen 256x240 + opciones del conversor)
    if title_background is not None:
        assets["assets/title_bg.png"] = picture_to_png(title_background.picture)
        data["title_background"] = {
            "asset": "assets/title_bg.png", "dither": bool(title_background.dither),
            "prebrighten": float(title_background.prebrighten), "seamless": int(title_background.seamless),
            "write_wa": bool(title_background.write_wa)}
    else:
        data["title_background"] = None

    data["engine"] = normalize_engine(engine)
    return Project(data=data, assets=assets, warnings=list(warnings)), warnings


def normalize_engine(engine: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Configuración del motor con valores por defecto. El modo «x5» original ya no existe: pasa al motor de la suite x5."""
    out = dict(ENGINE_DEFAULT)
    if engine:
        out.update({k: engine[k] for k in ENGINE_DEFAULT if k in engine})
        if str(out.get("mode")) == "x5":
            out["mode"] = "suite"
            out["drop_multiplier"] = 5
    out["mode"] = "suite"
    out["drop_multiplier"] = int(out["drop_multiplier"])
    out["starchip_bonus"] = int(out["starchip_bonus"])
    for k in ("allow_8bit_drops", "restore_atan_table", "remove_engine"):
        out[k] = bool(out[k])
    return out


# ----------------------------------------------------------------------
# Guardar / cargar / validar
# ----------------------------------------------------------------------

def save_project(path: str, project: Project) -> str:
    """Escribe el .fmproj (zip) de forma atómica. Devuelve la ruta final."""
    if not path.lower().endswith(EXTENSION):
        path += EXTENSION
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".tmp", dir=folder)
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w") as z:
            z.writestr(PROJECT_JSON, json.dumps(project.data, ensure_ascii=False, indent=1, sort_keys=True),
                       compress_type=zipfile.ZIP_DEFLATED)
            for name, blob in sorted(project.assets.items()):
                z.writestr(name, blob, compress_type=zipfile.ZIP_STORED if name.endswith(".png") else zipfile.ZIP_DEFLATED)
        os.replace(tmp, path)
    except Exception as exc:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise ProjectError(f"No se pudo guardar el proyecto: {exc}") from exc
    return path


def _bad(msg: str):
    raise ProjectError(msg)


def _check_weights(section: str, edits: Any) -> None:
    if not isinstance(edits, dict):
        _bad(f"{section}: formato inválido.")
    for cid, pair in edits.items():
        if not (str(cid).isdigit() and 1 <= int(cid) <= TOTAL_CARDS):
            _bad(f"{section}: carta {cid!r} fuera de rango (1-{TOTAL_CARDS}).")
        if (not isinstance(pair, list) or len(pair) != 2
                or not all(isinstance(v, int) and 0 <= v <= POOL_TARGET_SUM for v in pair)):
            _bad(f"{section}: peso inválido para la carta {cid} (debe ser [de, a] entre 0 y {POOL_TARGET_SUM}).")


def validate_project_data(data: Any, assets: Dict[str, bytes]) -> List[str]:
    """Lanza ProjectError si la estructura es inválida; devuelve avisos (no bloqueantes)."""
    warns: List[str] = []
    if not isinstance(data, dict) or data.get("format") != FORMAT_NAME:
        _bad("El archivo no es un proyecto de la suite (.fmproj).")
    ver = data.get("format_version")
    if not isinstance(ver, int) or ver < 1:
        _bad("Versión de formato inválida.")
    if ver > FORMAT_VERSION:
        _bad(f"El proyecto usa el formato v{ver}, más nuevo que el que entiende esta suite (v{FORMAT_VERSION}). "
             "Actualiza la suite.")
    for sec in ("cards", "fusions", "drops", "deck_pools", "starter", "fields", "art"):
        if sec not in data:
            _bad(f"Falta la sección «{sec}».")

    for cid, ch in data["cards"].items():
        if not (str(cid).isdigit() and 1 <= int(cid) <= TOTAL_CARDS) or not isinstance(ch, dict):
            _bad(f"cards: entrada inválida {cid!r}.")
        for k, pair in ch.items():
            if k not in CARD_FIELDS:
                warns.append(f"Carta {cid}: campo «{k}» desconocido o bloqueado; se ignora.")
                continue
            if not isinstance(pair, list) or len(pair) != 2:
                _bad(f"Carta {cid}.{k}: debe ser [de, a].")
    fus = data["fusions"]
    for kind, n in (("added", 3), ("removed", 3), ("changed", 4)):
        for row in fus.get(kind, []):
            if (not isinstance(row, list) or len(row) != n
                    or not all(isinstance(v, int) and 1 <= v <= TOTAL_CARDS for v in row)):
                _bad(f"fusions.{kind}: fila inválida {row!r}.")
    for did, per in data["drops"].items():
        if not (str(did).isdigit() and 1 <= int(did) <= NUM_DUELISTS) or not isinstance(per, dict):
            _bad(f"drops: duelista inválido {did!r}.")
        for pool, e in per.items():
            if pool not in POOL_NAMES:
                _bad(f"drops: pool desconocido {pool!r}.")
            _check_weights(f"drops[{did}][{pool}]", e)
    for did, e in data["deck_pools"].items():
        if not (str(did).isdigit() and 1 <= int(did) <= NUM_DUELISTS):
            _bad(f"deck_pools: duelista inválido {did!r}.")
        _check_weights(f"deck_pools[{did}]", e)
    for idx, e in data["starter"].items():
        if not str(idx).isdigit() or not isinstance(e, dict):
            _bad(f"starter: pool inválido {idx!r}.")
        _check_weights(f"starter[{idx}]", e.get("weights", {}))
        if "draws" in e and not (isinstance(e["draws"], list) and len(e["draws"]) == 2):
            _bad(f"starter[{idx}].draws: debe ser [de, a].")
    refs = [p for p in data["art"].values()]
    if data.get("title"):
        refs.append(data["title"].get("asset"))
    if data.get("title_background"):          # sección opcional: los proyectos anteriores no la tienen
        tb_ = data["title_background"]
        refs.append(tb_.get("asset"))
        if not (isinstance(tb_.get("seamless"), int) and 0 <= tb_["seamless"] <= 256
                and isinstance(tb_.get("prebrighten"), (int, float))):
            _bad("title_background: opciones inválidas (seamless 0-256, prebrighten numérico).")
    for fid, ch in data["fields"].items():
        ci = ch.get("custom_image")
        if ci and ci[1]:
            refs.append(ci[1])
    for ref in refs:
        if ref not in assets:
            _bad(f"Falta el recurso «{ref}» dentro del proyecto.")
    for cid in data["art"]:
        if not (str(cid).isdigit() and 1 <= int(cid) <= TOTAL_CARDS):
            _bad(f"art: carta inválida {cid!r}.")
    raw = data.get("art_raw") or {}                  # seção opcional: os projetos anteriores não a têm
    if not isinstance(raw, dict):
        _bad("art_raw: formato inválido.")
    sizes = {"mini": 2048, "large": 7 * 2048}
    for cid, ent in raw.items():
        if not (str(cid).isdigit() and 1 <= int(cid) <= TOTAL_CARDS):
            _bad(f"art_raw: carta inválida {cid!r}.")
        if not isinstance(ent, dict) or not ent or set(ent) - set(sizes):
            _bad(f"art_raw[{cid}]: deve ter «mini» e/ou «large».")
        for kind, ref in ent.items():
            if ref not in assets:
                _bad(f"Falta o recurso «{ref}» dentro do projeto.")
            if len(assets[ref]) != sizes[kind]:
                _bad(f"art_raw[{cid}].{kind}: tamanho {len(assets[ref])} em vez de {sizes[kind]} bytes.")

    eng = data.get("engine", {})
    if not isinstance(eng, dict):
        _bad("engine: formato inválido.")
    if str(eng.get("mode", "suite")) == "x5":
        warns.append("El proyecto pedía el motor «Vanilla X5 original», que ya no se ofrece: se usa el motor de la "
                     "suite con multiplicador x5.")
    mult = eng.get("drop_multiplier", 1)
    if not isinstance(mult, int) or not (1 <= mult <= 100):
        _bad("engine.drop_multiplier debe estar entre 1 y 100.")
    sb = eng.get("starchip_bonus", 0)
    if not isinstance(sb, int) or not (0 <= sb <= 0x7FFF):
        _bad("engine.starchip_bonus fuera de rango (0-32767).")
    return warns


def load_project(path: str) -> Project:
    """Lee y valida un .fmproj. Lanza ProjectError si está dañado o es de una versión no soportada."""
    try:
        with zipfile.ZipFile(path) as z:
            if PROJECT_JSON not in z.namelist():
                _bad("El archivo no contiene project.json: no es un proyecto de la suite.")
            data = json.loads(z.read(PROJECT_JSON).decode("utf-8"))
            assets = {n: z.read(n) for n in z.namelist() if n.startswith("assets/") and not n.endswith("/")}
    except ProjectError:
        raise
    except (zipfile.BadZipFile, OSError, ValueError, UnicodeDecodeError) as exc:
        raise ProjectError(f"No se pudo leer el proyecto: {exc}") from exc
    warns = validate_project_data(data, assets)
    data["engine"] = normalize_engine(data.get("engine"))
    return Project(data=data, assets=assets, warnings=warns)


# ----------------------------------------------------------------------
# Aplicar sobre bases de datos cargadas (normalmente desde la Vanilla)
# ----------------------------------------------------------------------

@dataclass
class ApplyReport:
    applied: Dict[str, int] = field(default_factory=dict)
    conflicts: List[Dict[str, Any]] = field(default_factory=list)   # {section, key, expected, actual, resolved}
    warnings: List[str] = field(default_factory=list)
    export_errors: List[str] = field(default_factory=list)          # lo que bloquearía la exportación
    engine: Dict[str, Any] = field(default_factory=dict)
    title_picture: Any = None
    title_dither: bool = False
    title_write_wa: bool = False
    title_background: Any = None            # core.title_background.BackgroundSpec o None

    def _n(self, section: str, k: int = 1) -> None:
        self.applied[section] = self.applied.get(section, 0) + k


def apply_project(project: Project, *, card_db=None, fusion_db=None, deck_db=None, drop_db=None,
                  starter_deck_db=None, graphics_db=None, field_spells_db=None,
                  conflict_policy: str = "keep") -> ApplyReport:
    """
    Aplica las ediciones del proyecto a las bases en memoria.

    Cada edición lleva el valor «de»: si el valor actual no coincide es un CONFLICTO (la base no es la que se
    usó al guardar). `conflict_policy`: "keep" conserva el valor actual y solo informa; "overwrite" aplica la
    edición igualmente. Los conflictos se listan siempre en el informe.
    """
    if conflict_policy not in ("keep", "overwrite"):
        raise ValueError("conflict_policy debe ser 'keep' u 'overwrite'")
    rep = ApplyReport()
    d = project.data
    overwrite = conflict_policy == "overwrite"

    def conflict(section: str, key: str, expected: Any, actual: Any) -> bool:
        """Registra el conflicto; devuelve True si hay que aplicar de todos modos."""
        rep.conflicts.append({"section": section, "key": key, "expected": expected, "actual": actual,
                              "resolved": "overwritten" if overwrite else "kept"})
        return overwrite

    # Cartas
    if d["cards"] and card_db is None:
        rep.warnings.append("Hay ediciones de cartas pero no hay base de cartas cargada: se omiten.")
    elif card_db is not None:
        for cid_s, ch in d["cards"].items():
            card = card_db.cards.get(int(cid_s))
            if card is None:
                rep.warnings.append(f"Carta #{int(cid_s):03d} no existe en la base cargada; se omite.")
                continue
            for k, (old, new) in ((k, v) for k, v in ch.items() if k in CARD_FIELDS):
                attr = "def_" if k == "def" else k
                cur = getattr(card, attr)
                if cur == new:
                    continue
                if cur != old and not conflict("Cartas", f"#{int(cid_s):03d}.{k}", old, cur):
                    continue
                setattr(card, attr, new)
                rep._n("cards")

    # Fusiones
    fus = d["fusions"]
    if (fus["added"] or fus["removed"] or fus["changed"]) and fusion_db is None:
        rep.warnings.append("Hay ediciones de fusiones pero no hay base de fusiones cargada: se omiten.")
    elif fusion_db is not None:
        for a, b, old in fus["removed"]:
            cur = fusion_db.fusions.get((a, b))
            if cur is None:
                continue
            if cur != old and not conflict("Fusiones", f"{a}+{b}", old, cur):
                continue
            if fusion_db.delete_fusion(a, b):
                rep._n("fusions_removed")
        for a, b, old, new in fus["changed"]:
            cur = fusion_db.fusions.get((a, b))
            if cur == new:
                continue
            if cur is None:
                if conflict("Fusiones", f"{a}+{b}", old, None) and fusion_db.add_fusion(a, b, new):
                    rep._n("fusions_changed")
                continue
            if cur != old and not conflict("Fusiones", f"{a}+{b}", old, cur):
                continue
            if fusion_db.modify_fusion(a, b, new):
                rep._n("fusions_changed")
        for a, b, new in fus["added"]:
            cur = fusion_db.fusions.get((a, b))
            if cur == new:
                continue
            if cur is not None and not conflict("Fusiones", f"{a}+{b}", None, cur):
                continue
            if fusion_db.add_fusion(a, b, new):
                rep._n("fusions_added")
            else:
                rep.warnings.append(f"Fusión {a}+{b}→{new}: la tabla no admitió la entrada (¿sin espacio?).")

    def apply_weights(section: str, label: str, weights: List[int], edits: Dict[str, List[int]]) -> None:
        for cid_s, (old, new) in edits.items():
            i = int(cid_s) - 1
            cur = weights[i]
            if cur == new:
                continue
            if cur != old and not conflict(section, f"{label} #{int(cid_s):03d}", old, cur):
                continue
            weights[i] = new
            rep._n(section)

    # Drops y pool Deck
    if (d["drops"] or d["deck_pools"]) and drop_db is None:
        rep.warnings.append("Hay ediciones de drops/mazos pero no hay base de drops cargada: se omiten.")
    elif drop_db is not None:
        for did_s, per in d["drops"].items():
            duel = drop_db.get_duelist(int(did_s))
            for pool, edits in per.items():
                apply_weights("Drops", f"{duel.name} [{pool}]", duel.pools[pool], edits)
        for did_s, edits in d["deck_pools"].items():
            duel = drop_db.get_duelist(int(did_s))
            apply_weights("Mazo del duelista", f"{duel.name} [{DECK_POOL_NAME}]", duel.deck_pool, edits)

    # Mazo inicial
    if d["starter"] and starter_deck_db is None:
        rep.warnings.append("Hay ediciones del mazo inicial pero no hay base cargada: se omiten.")
    elif starter_deck_db is not None:
        pools = {p.index: p for p in starter_deck_db.pools}
        for idx_s, entry in d["starter"].items():
            pool = pools.get(int(idx_s))
            if pool is None:
                rep.warnings.append(f"Pool de mazo inicial {idx_s} no existe; se omite.")
                continue
            if "draws" in entry:
                old, new = entry["draws"]
                if pool.draws != new and (pool.draws == old or conflict("Mazo inicial", f"pool {idx_s} extracciones", old, pool.draws)):
                    pool.draws = new
                    rep._n("Mazo inicial")
            apply_weights("Mazo inicial", f"pool {idx_s}", pool.weights, entry.get("weights", {}))

    # Campos de duelo
    if d["fields"] and field_spells_db is None:
        rep.warnings.append("Hay ediciones de campos de duelo pero no hay base de campos: se omiten.")
    elif field_spells_db is not None:
        for fid_s, ch in d["fields"].items():
            f = field_spells_db.fields.get(int(fid_s))
            if f is None:
                continue
            for k, (old, new) in ch.items():
                if k == "custom_image":
                    f.custom_image_b64 = project.assets[new].decode("ascii") if new else None
                    rep._n("Campos de duelo")
                    continue
                cur = getattr(f, k, None)
                if cur == new:
                    continue
                if cur != old and not conflict("Campos de duelo", f"{fid_s}.{k}", old, cur):
                    continue
                setattr(f, k, new)
                rep._n("Campos de duelo")

    # Arte fiel (setores crus; tem prioridade sobre a prévia PNG da mesma carta)
    raw_art = d.get("art_raw") or {}
    if raw_art:
        if graphics_db is None:
            rep.warnings.append("Hay arte de cartas pero no hay base de gráficos: se omite.")
        else:
            for cid_s, ent in raw_art.items():
                graphics_db.set_raw_art(int(cid_s), **{k: project.assets[ref] for k, ref in ent.items()})
                rep._n("Arte de cartas")

    # Arte
    art_png = {c: p for c, p in d["art"].items() if not (c in raw_art and "large" in raw_art[c])}
    if art_png:
        if graphics_db is None:
            rep.warnings.append("Hay arte de cartas pero no hay base de gráficos: se omite.")
        else:
            try:
                from PIL import Image
                for cid_s, path in art_png.items():
                    graphics_db.set_custom_art(int(cid_s), Image.open(io.BytesIO(project.assets[path])).convert("RGBA"))
                    rep._n("Arte de cartas")
            except ImportError:
                rep.warnings.append("Pillow no está instalado: no se puede cargar el arte del proyecto.")

    # Tela inicial
    t = d.get("title")
    if t:
        try:
            rep.title_picture = png_to_picture(project.assets[t["asset"]])
            rep.title_dither = bool(t.get("dither"))
            rep.title_write_wa = bool(t.get("write_wa"))
            rep._n("Tela inicial")
        except ImportError:
            rep.warnings.append("Pillow no está instalado: no se puede cargar la tela inicial del proyecto.")

    tbg = d.get("title_background")
    if tbg:
        try:
            from core.title_background import BackgroundSpec
            rep.title_background = BackgroundSpec(
                picture=png_to_picture(project.assets[tbg["asset"]]), dither=bool(tbg.get("dither")),
                prebrighten=float(tbg.get("prebrighten", 0.0)), seamless=int(tbg.get("seamless", 0)),
                write_wa=bool(tbg.get("write_wa")))
            rep._n("Fondo de la tela inicial")
        except ImportError:
            rep.warnings.append("Pillow no está instalado: no se puede cargar el fondo de la tela inicial.")

    rep.engine = dict(project.engine)

    # Validación de exportación sobre el resultado (no bloquea aquí: la GUI/builder deciden)
    try:
        from core.validation import collect_export_errors
        issues = collect_export_errors(card_db=card_db, fusion_db=fusion_db, deck_db=deck_db, drop_db=drop_db,
                                       starter_deck_db=starter_deck_db,
                                       drop_multiplier=max(1, rep.engine.get("drop_multiplier", 1)),
                                       allow_8bit_drops=rep.engine.get("allow_8bit_drops", False))
        rep.export_errors = [str(i) for i in issues]
    except Exception as exc:  # pragma: no cover
        rep.warnings.append(f"No se pudo validar el resultado: {exc}")
    return rep


# ----------------------------------------------------------------------
# Extraer un proyecto de una ISO ya modificada (p. ej. un mod) comparándola con la Vanilla
# ----------------------------------------------------------------------

@dataclass
class ExtractReport:
    engine_state: str = ""
    unmapped: List[Dict[str, Any]] = field(default_factory=list)   # rangos de bytes sin función conocida en la suite
    warnings: List[str] = field(default_factory=list)
    notes: List[Tuple[str, Dict[str, Any]]] = field(default_factory=list)   # avisos con código (la capa de servicios los traduce)
    complete: bool = True   # False si hay diferencias que el proyecto NO puede reproducir


def _find_keys(disc) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    slus = wa = su = None
    for k in disc.file_table:
        ku = k.upper()
        if any(x in ku for x in ("SLUS_", "SLES_", "SLPM_")):
            slus = k
        elif "WA_MRG.MRG" in ku:
            wa = k
        elif "SU.MRG" in ku:
            su = k
    return slus, wa, su


def _load_iso(path: str):
    from core.cdrom import PS1DiscImage
    from core.cards import CardDatabase
    from core.fusions import FusionDatabase
    from core.decks import DeckDatabase
    from core.drops import DropDatabase
    from core.starter_deck import StarterDeckDatabase
    from core.field_spells import FieldSpellDatabase

    disc = PS1DiscImage(path)
    slus, wa_k, su_k = _find_keys(disc)
    exe = disc.extract_file(slus or "SLUS_014.11")
    wa = disc.extract_file(wa_k or "DATA/WA_MRG.MRG")
    su = disc.extract_file(su_k) if su_k else b""
    cdb, fdb, ddb, drdb, sdb = CardDatabase(), FusionDatabase(), DeckDatabase(), DropDatabase(), StarterDeckDatabase()
    cdb.load_from_exe_and_wa(exe, wa)
    fdb.load_from_wa(wa)
    ddb.load_from_wa_and_exe(wa, exe)
    drdb.load_from_wa(wa, exe)
    sdb.load_from_wa(wa)
    state = capture_state(card_db=cdb, fusion_db=fdb, deck_db=ddb, drop_db=drdb, starter_deck_db=sdb,
                          field_spells_db=FieldSpellDatabase())
    return state, bytes(exe), bytes(wa), bytes(su)


def detect_engine_config(exe: bytes) -> Tuple[Dict[str, Any], str, List[str]]:
    """Lee del SLUS la configuración de motor equivalente (siempre expresada con el motor de la suite)."""
    from core import engine_patches as E
    from core.gte_tables import atan_table_is_vanilla
    EP = E.EnginePatchManager
    cfg = dict(ENGINE_DEFAULT)
    notes: List[str] = []
    state = EP.detect_state(exe)
    if state == EP.ENGINE_INSTALLED:
        cfg["drop_multiplier"] = max(1, min(E.MAX_DROPS, exe[E.MULT_OFF]))
    elif state == EP.ENGINE_X5:
        cfg["drop_multiplier"] = E.X5_MULTIPLIER
        notes.append("Motor Vanilla X5 original detectado: se mapea al motor de la suite con multiplicador x5.")
    elif state == EP.ENGINE_VANILLA:
        pass
    else:
        notes.append(f"Motor de drops no reconocido ({state}): no se puede reproducir con el motor de la suite; "
                     "el proyecto no lo incluye (x1).")
    word = struct.unpack_from("<I", exe, E.STARCHIP_OFF)[0]
    if word:
        marker = E._i(0x09, E._V1, E._V1, 0) >> 16
        if word >> 16 == marker and 0 < (word & 0xFFFF) <= 0x7FFF:
            cfg["starchip_bonus"] = word & 0xFFFF
        else:
            notes.append(f"Hay un parche de código desconocido en SLUS 0x{E.STARCHIP_OFF:X} (0x{word:08X}); no se guarda.")
    if not atan_table_is_vanilla(exe):
        notes.append("La tabla atan (libgte) del ejecutable no es la vanilla; el proyecto no la guarda (puede "
                     "restaurarse a vanilla al compilar).")
    return cfg, state, notes


# ----------------------------------------------------------------------
# Tela inicial: lectura inversa (logo y fondo) desde la SU.MRG / WA_MRG de la ISO de un mod
# ----------------------------------------------------------------------

@dataclass
class TitleExtraction:
    """Lo que se pudo reconstruir de la tela inicial de una ISO de mod (todo lo demás son avisos con código)."""
    logo: Any = None                 # core.title_screen.Picture 320x240 RGBA, solo las 7 tiras del logo (None = igual a la Vanilla)
    logo_write_wa: bool = False
    background: Any = None           # core.title_screen.Picture 256x240 RGBA (None = igual a la Vanilla)
    background_write_wa: bool = False
    notes: List[Tuple[str, Dict[str, Any]]] = field(default_factory=list)
    complete: bool = True
    wa_handled: bool = False         # los rangos de WA_MRG de la tela inicial (8103..8151) están cubiertos por logo/fondo


# Sectores de SU.MRG de la tela inicial que se comparan aparte: atlas 32..63 y tile del fondo 80..95 (las CLUT 96..97 se comparan con máscara)
_SU_TITLE_SECTORS = set(range(32, 64)) | set(range(80, 96))
_WA_TITLE_FIRST, _WA_TITLE_LAST = 8103, 8151


def _su_sector_diff(a: bytes, b: bytes, ignore: Optional[List[Tuple[int, int]]] = None) -> List[int]:
    """Sectores de 2048 B donde `a` y `b` difieren, sin contar los rangos de bytes `ignore`."""
    if len(a) != len(b):
        return list(range(min(len(a), len(b)) // 2048, max(len(a), len(b)) // 2048 + 1))
    out = []
    for sec in range(len(a) // 2048):
        x, y = bytearray(a[sec * 2048:(sec + 1) * 2048]), bytearray(b[sec * 2048:(sec + 1) * 2048])
        if x == y:
            continue
        for lo, hi in (ignore or []):
            lo2, hi2 = max(lo - sec * 2048, 0), min(hi - sec * 2048, 2048)
            if lo2 < hi2:
                x[lo2:hi2] = b"\0" * (hi2 - lo2)
                y[lo2:hi2] = b"\0" * (hi2 - lo2)
        if x != y:
            out.append(sec)
    return out


def extract_title_screen(van_su: bytes, van_wa: bytes, mod_su: bytes, mod_wa: bytes) -> TitleExtraction:
    """Lee la tela inicial del mod y la compara con la Vanilla. Solo devuelve imagen si DIFIERE de la Vanilla.

    La imagen es RECONSTRUIDA a partir del disco (la imagen de origen del usuario no se puede recuperar): para el logo, las
    7 tiras en RGBA (transparente donde la CLUT vale 0x0000); para el fondo, los 256x240 píxeles del tile con la CLUT 244.
    Reconvertirlas con el conversor actual da los mismos colores píxel a píxel (no necesariamente los mismos bytes: el
    orden de la paleta cambia). Una SU.MRG sin el layout retail se rechaza con un aviso, no se lee nada.
    """
    from core import title_screen as T
    from core import title_background as TB

    ex = TitleExtraction()
    if mod_su == van_su and mod_wa[_WA_TITLE_FIRST * 2048:(_WA_TITLE_LAST + 1) * 2048] == van_wa[_WA_TITLE_FIRST * 2048:(_WA_TITLE_LAST + 1) * 2048]:
        return ex
    try:
        T._checked_su(mod_su)
        parts = T.read_layout(mod_su)
        mod_tile, mod_pal244 = TB.read_background_layout(mod_su)
    except ValueError:
        ex.notes.append(("extract.title_layout_invalid", {}))
        ex.complete = False
        return ex
    van_tile, van_pal244 = TB.read_background_layout(van_su)
    lp = T.logo_parts(parts)
    a_mod, a_van = T.read_atlas(mod_su, T.SU_ATLAS_LEFT, T.SU_ATLAS_RIGHT), T.read_atlas(van_su, T.SU_ATLAS_LEFT, T.SU_ATLAS_RIGHT)
    pal241_mod = T.read_clut(mod_su, T.clut_offset_su(T.CLUT_LOGO))
    pal241_van = T.read_clut(van_su, T.clut_offset_su(T.CLUT_LOGO))

    def logo_rect_offsets():
        for p in lp:
            for j in range(p.h):
                base = (p.v + j) * T.ATLAS_W + p.u
                yield p, j, base

    def atlas_logo(a: bytes) -> bytes:
        return b"".join(bytes(a[base:base + p.w]) for p, _j, base in logo_rect_offsets())

    logo_changed = atlas_logo(a_mod) != atlas_logo(a_van) or pal241_mod != pal241_van
    bg_changed = mod_tile[:TB.VIS_H * (TB.TILE_W // 2)] != van_tile[:TB.VIS_H * (TB.TILE_W // 2)] or mod_pal244 != van_pal244

    if logo_changed:
        px = [(0, 0, 0, 0)] * (T.SCREEN_W * T.SCREEN_H)
        for p in lp:
            for j in range(p.h):
                for i in range(p.w):
                    c = pal241_mod[a_mod[(p.v + j) * T.ATLAS_W + p.u + i]]
                    if c:
                        px[(p.y + j) * T.SCREEN_W + p.x + i] = (*T.c555_to_rgb(c), 255)
        ex.logo = T.Picture(T.SCREEN_W, T.SCREEN_H, px)
        wa_atlas = T.read_atlas(mod_wa, T.WA_ATLAS_LEFT, T.WA_ATLAS_RIGHT)
        wa_van = T.read_atlas(van_wa, T.WA_ATLAS_LEFT, T.WA_ATLAS_RIGHT)
        ex.logo_write_wa = atlas_logo(wa_atlas) == atlas_logo(a_mod) and atlas_logo(wa_atlas) != atlas_logo(wa_van)
    if bg_changed:
        idx = TB.unpack_indices(mod_tile)
        px = [(0, 0, 0, 0) if (k == 0 and mod_pal244[0] == 0) else (*T.c555_to_rgb(mod_pal244[k]), 255) for k in idx]
        ex.background = T.Picture(TB.TILE_W, TB.VIS_H, px)
        rows = TB.VIS_H * (TB.TILE_W // 2)
        wa_tile = bytes(mod_wa[TB.WA_TILE_SECTOR * 2048:TB.WA_TILE_SECTOR * 2048 + rows])
        off = TB.WA_CLUT_SECTOR * 2048 + TB.WA_CLUT_OFFSET
        wa_pal = T.read_clut(mod_wa, off, TB.N_COLOURS)
        van_wa_tile = bytes(van_wa[TB.WA_TILE_SECTOR * 2048:TB.WA_TILE_SECTOR * 2048 + rows])
        ex.background_write_wa = wa_tile == bytes(mod_tile[:rows]) and wa_pal == mod_pal244 and wa_tile != van_wa_tile

    # Lo que la suite no sabe reconstruir: PUSH START / (c) y sus CLUT, las otras CLUT, sectores de SU fuera de la tela inicial,
    # y copias en WA_MRG que no coinciden con lo extraído.
    keep = [(T.clut_offset_su(T.CLUT_LOGO), T.clut_offset_su(T.CLUT_LOGO) + 512),
            (T.clut_offset_su(T.CLUT_BG), T.clut_offset_su(T.CLUT_BG) + 2 * TB.N_COLOURS)]
    other = _su_sector_diff(van_su, mod_su, keep)
    leftovers = [s for s in other if s not in _SU_TITLE_SECTORS]
    logo_px = {(p.v + j) * T.ATLAS_W + p.u + i for p in lp for j in range(p.h) for i in range(p.w)}
    atlas_other = any(a_mod[o] != a_van[o] for o in range(len(a_mod)) if o not in logo_px)
    tile_other = mod_tile[TB.VIS_H * (TB.TILE_W // 2):] != van_tile[TB.VIS_H * (TB.TILE_W // 2):]
    if leftovers or atlas_other or tile_other:
        ex.notes.append(("extract.title_other_changed", {}))
        ex.complete = False
    wa_diff = _su_sector_diff(van_wa[_WA_TITLE_FIRST * 2048:(_WA_TITLE_LAST + 1) * 2048], mod_wa[_WA_TITLE_FIRST * 2048:(_WA_TITLE_LAST + 1) * 2048])
    if wa_diff:
        covered = ex.logo_write_wa or ex.background_write_wa
        if not covered:
            ex.notes.append(("extract.title_wa_other", {}))
            ex.complete = False
        else:
            ex.wa_handled = True
    if logo_changed or bg_changed:
        ex.notes.append(("extract.title_rebuilt", {}))
    return ex


def extract_project(mod_path: str, vanilla_path: str, name: str = "") -> Tuple[Project, ExtractReport]:
    """
    Compara `mod_path` con la Vanilla y arma un proyecto con todo lo que la suite sabe editar. El informe
    separa lo recuperado de lo que NO se puede reproducir (bytes sin función conocida en la suite).
    Los bytes sin mapeo nunca se incluyen en el proyecto: se avisan.
    """
    from core.diff_guard import compare_images, UNKNOWN

    van_state, vexe, vwa, vsu = _load_iso(vanilla_path)
    mod_state, mexe, mwa, msu = _load_iso(mod_path)

    cfg, estate, notes = detect_engine_config(mexe)
    from core.card_graphics import diff_card_art
    mod_state["art_raw"] = diff_card_art(vwa, mwa)          # arte das cartas: só os setores que diferem da Vanilla
    project, warns = build_project(van_state, mod_state, engine=cfg, base_hash=hash_base(vexe, vwa), name=name)

    rep = ExtractReport(engine_state=estate)
    rep.warnings.extend(warns)
    rep.warnings.extend(notes)

    title = extract_title_screen(vsu, vwa, msu, mwa) if (vsu and msu) else TitleExtraction()
    if title.logo is not None:
        project.assets["assets/title.png"] = picture_to_png(title.logo)
        project.data["title"] = {"asset": "assets/title.png", "dither": False, "write_wa": bool(title.logo_write_wa)}
    if title.background is not None:
        project.assets["assets/title_bg.png"] = picture_to_png(title.background)
        project.data["title_background"] = {"asset": "assets/title_bg.png", "dither": False, "prebrighten": 0.0, "seamless": 0,
                                            "write_wa": bool(title.background_write_wa)}
    rep.notes.extend(title.notes)
    if not title.complete:
        rep.complete = False
    wa_title = (title.wa_handled, 8103 * 2048, 8152 * 2048)
    for row in compare_images(vexe, mexe, vwa, mwa):
        if row["owner"] == UNKNOWN:
            if wa_title[0] and row["file"] == "WA_MRG" and wa_title[1] <= row["start"] and row["end"] <= wa_title[2]:
                continue   # esos bytes son la copia de la tela inicial en WA_MRG, ya cubierta por el logo/fondo extraído
            rep.unmapped.append({k: row[k] for k in ("file", "start", "end", "size", "note")})
        # owner "arte de cartas": se recupera abajo, carta a carta, com os setores exatos
    if rep.unmapped:
        total = sum(r["size"] for r in rep.unmapped)
        rep.warnings.append(f"{len(rep.unmapped)} rango(s) de bytes ({total} bytes) sin función conocida en la suite "
                            "(p. ej. código de IA del mod). NO están en el proyecto.")
        rep.complete = False
    project.warnings = list(rep.warnings)
    return project, rep
