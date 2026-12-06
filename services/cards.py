"""Servicio de cartas (sin Tkinter): validación del formulario, guardado, edición en lote y contadores de texto.

Recibe VALORES simples (CardFormValues), no widgets. Los problemas se devuelven como estructura
(código + parámetros + el texto español actual ya renderizado) para que la GUI muestre exactamente lo mismo;
el cambio a catálogos de idioma viene después.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.card_data import GUARDIAN_STARS
from core.validation import (DESC_MAX_LETTERS, NAME_MAX_LETTERS, password_problem, text_letters,
                             unsupported_chars)
from services.i18n import msg, t

ATK_DEF_MAX = 5110
COST_MAX = 999999


@dataclass
class Issue:
    """Problema con código de catálogo (``code`` = clave de locales/*.json) y parámetros nombrados."""
    code: str
    params: Dict[str, Any]

    @property
    def text(self) -> str:
        """Texto en el idioma activo (en español, el mismo que mostraba la GUI antes de los catálogos)."""
        return t(self.code, **self.params)

    def __str__(self):
        return self.text


@dataclass
class CardFormValues:
    """Lo que el usuario ha escrito en el formulario de la carta (cadenas crudas)."""
    name: str = ""
    atk: str = ""
    def_: str = ""
    cost: str = ""
    password: str = ""
    description: Optional[str] = None   # None = el formulario no tiene caja de descripción


def card_form_problems(card_db, card, form: CardFormValues) -> List[Issue]:
    """Problemas de los valores del formulario (lo que NO se puede guardar ni exportar)."""
    out: List[Issue] = []
    if not card:
        return out
    for label, raw in (("ATK", form.atk.strip()), ("DEF", form.def_.strip())):
        if not raw.isdigit():
            out.append(Issue("card.stat_not_integer", {"label": label}))
        elif int(raw) > ATK_DEF_MAX or int(raw) % 10:
            out.append(Issue("card.stat_range", {"label": label, "value": raw}))
    raw_cost = form.cost.strip().replace(",", "")
    if not raw_cost.isdigit() or int(raw_cost) > COST_MAX:
        out.append(Issue("card.cost_range", {}))
    pwd = form.password.strip()
    pp = password_problem(pwd)
    if pp:
        out.append(Issue("card.password_invalid", {"problem": pp}))
    else:
        others = [oid for oid, oc in card_db.cards.items() if oid != card.card_id and oc.password == pwd]
        if others and pwd not in ("fffffffe", "00000000"):
            out.append(Issue("card.password_duplicate", {"password": pwd, "card_id": others[0]}))
    name = form.name.strip()
    if not name:
        out.append(Issue("card.name_empty", {}))
    else:
        bad = unsupported_chars(name)
        if bad:
            out.append(Issue("card.name_bad_chars", {"chars_text": " ".join(repr(b) for b in bad[:5])}))
        if text_letters(name) > NAME_MAX_LETTERS:
            out.append(Issue("card.name_too_long", {"letters": text_letters(name), "max": NAME_MAX_LETTERS}))
    if form.description is not None:
        desc = form.description.strip()
        dn = text_letters(desc)
        if dn > DESC_MAX_LETTERS:
            out.append(Issue("card.desc_too_long", {"letters": dn, "max": DESC_MAX_LETTERS}))
        bad = unsupported_chars(desc, allow_newline_and_tags=True)
        if bad:
            out.append(Issue("card.desc_bad_chars", {"chars_text": " ".join(repr(b) for b in bad[:5])}))
    return out


def apply_card_form(card, form: CardFormValues, gs1_name: str, gs2_name: str) -> None:
    """Aplica el formulario (ya validado) a la carta: ATK/DEF a múltiplo de 10 y con límites, coste, senha, guardian stars.

    Mismo orden que la GUI original: el nombre se asigna antes de convertir los números, así que un ValueError
    deja el nombre ya cambiado (la GUI lo captura y muestra «Error al guardar carta»)."""
    new_name = form.name.strip()
    if new_name:
        card.name = new_name

    new_atk = int(form.atk.strip())
    new_def = int(form.def_.strip())
    new_cost = int(form.cost.strip().replace(",", ""))
    pwd = form.password.strip()

    type_id = card.type_id   # el tipo no es editable
    gs1_id = GUARDIAN_STARS.index(gs1_name) if gs1_name in GUARDIAN_STARS else card.gs1
    gs2_id = GUARDIAN_STARS.index(gs2_name) if gs2_name in GUARDIAN_STARS else card.gs2

    card.atk = max(0, min(ATK_DEF_MAX, (new_atk // 10) * 10))
    card.def_ = max(0, min(ATK_DEF_MAX, (new_def // 10) * 10))
    card.type_id = type_id
    card.gs1 = gs1_id
    card.gs2 = gs2_id
    card.password = pwd
    card.star_cost = max(0, min(COST_MAX, new_cost))
    if form.description is not None:
        card.description = form.description.strip()


def apply_bulk_edit(card_db, ids: Sequence[int], ops: Dict[str, Tuple[int, Any]]) -> Tuple[int, List[int]]:
    """ops: {campo: (modo, valor)}; modo 0=establecer, 1=sumar, 2=multiplicar %, 3=índice de lista.
    Devuelve (cartas modificadas, ids de cartas existentes procesadas)."""
    def num(old, mode, v):
        if mode == 0:
            return int(v)
        if mode == 1:
            return int(old + v)
        return int(round(old * v / 100.0))

    changed = 0
    processed: List[int] = []
    for cid in ids:
        c = card_db.get(cid)
        if not c:
            continue
        before = (c.atk, c.def_, c.type_id, c.gs1, c.gs2, c.star_cost)
        if "atk" in ops:
            c.atk = max(0, min(ATK_DEF_MAX, (num(c.atk, *ops["atk"]) // 10) * 10))
        if "def" in ops:
            c.def_ = max(0, min(ATK_DEF_MAX, (num(c.def_, *ops["def"]) // 10) * 10))
        if "cost" in ops:
            c.star_cost = max(0, min(COST_MAX, num(c.star_cost, *ops["cost"])))
        if "type" in ops:
            c.type_id = ops["type"][1]
        if "gs1" in ops:
            c.gs1 = ops["gs1"][1]
        if "gs2" in ops:
            c.gs2 = ops["gs2"][1]
        if before != (c.atk, c.def_, c.type_id, c.gs1, c.gs2, c.star_cost):
            changed += 1
        processed.append(cid)
    return changed, processed


def bulk_edit_log_line(ids: Sequence[int], ops: Dict[str, Any], changed: int) -> str:
    return msg("cards.bulk_edit_log_line", changed=changed, total=len(ids), fields=', '.join(sorted(ops)),
               ids=', '.join(str(i) for i in ids[:30]), more=msg("cards.bulk_edit_more") if len(ids) > 30 else "")


@dataclass
class LetterCounter:
    letters: int
    maximum: int
    level: str      # "over" (rojo) | "warn" (naranja, >90 %) | "ok"

    @property
    def text(self) -> str:
        return f"{self.letters}/{self.maximum}"


def _counter(value: int, maximum: int) -> LetterCounter:
    return LetterCounter(value, maximum, "over" if value > maximum else ("warn" if value > maximum * 0.9 else "ok"))


def text_counters(name: str, description: Optional[str]) -> Tuple[LetterCounter, LetterCounter]:
    """Contadores de letras (nombre, descripción) con el límite real de las cajas de texto del juego."""
    n = text_letters(name.strip())
    d = text_letters(description.strip()) if description is not None else 0
    return _counter(n, NAME_MAX_LETTERS), _counter(d, DESC_MAX_LETTERS)


@dataclass
class TextCapacity:
    status: str     # "ok" | "issues" | "error"
    message: str    # texto español ya renderizado
    issues: List[dict] = field(default_factory=list)


def check_text_capacity(card_db) -> TextCapacity:
    """¿Siguen cabiendo nombres y descripciones en el espacio de textos del SLUS?"""
    try:
        issues = card_db.check_text_capacity()
    except Exception as exc:
        return TextCapacity("error", msg("cards.textcap_error", exc=exc))
    if issues:
        message = msg("cards.textcap_issues", summary=" | ".join(i["msg"] for i in issues[:3]),
                      more=msg("cards.textcap_more", n=len(issues) - 3) if len(issues) > 3 else "")
        return TextCapacity("issues", message, list(issues))
    return TextCapacity("ok", msg("cards.textcap_ok"))


# ----------------------------------------------------------------------
# Nombres y búsqueda de cartas (los usan fusiones, oponentes, drops y mazo inicial)
# ----------------------------------------------------------------------
def card_display_name(card_db, cid: int) -> str:
    """Nombre real de la carta priorizando los datos cargados en memoria."""
    from core.card_data import CARD_NAMES
    c = card_db.get(cid)
    if c and c.name:
        return c.name
    return CARD_NAMES.get(cid, msg("cards.fallback_name", cid=cid))


def resolve_card_input(card_db, text: str) -> Optional[int]:
    """ID (1-722), «#ID nombre», nombre exacto o nombre parcial -> id de carta, o None."""
    txt = text.strip()
    if not txt:
        return None
    if txt.isdigit():
        val = int(txt)
        if 1 <= val <= 722:
            return val
    if txt.startswith("#"):
        parts = txt[1:].split()
        if parts and parts[0].isdigit():
            val = int(parts[0])
            if 1 <= val <= 722:
                return val
    txt_lower = txt.lower()
    for cid in range(1, 723):
        if txt_lower == card_display_name(card_db, cid).lower():
            return cid
    for cid in range(1, 723):
        if txt_lower in card_display_name(card_db, cid).lower():
            return cid
    return None


def card_object(card_db, cid: int):
    """Carta completa si está cargada, o una carta válida con el nombre canónico."""
    from core.card_data import CARD_NAMES
    from core.cards import Card
    c = card_db.get(cid)
    if c:
        return c
    return Card(card_id=cid, name=CARD_NAMES.get(cid, msg("cards.fallback_name", cid=cid)))


# ----------------------------------------------------------------------
# Pantalla Cartas de la nueva interfaz: lista, ficha, guardado, ilustración y PNG (datos simples, sin widgets)
# ----------------------------------------------------------------------
NO_PASSWORD_VALUES = ("00000000", "fffffffe", "ffffffff")
ART_EXTENSIONS = (".png", ".jpg", ".jpeg")
ART_SIZE = (102, 96)
FORM_FIELDS = ("name", "atk", "def", "cost", "password", "description")
_STAT_FIELD = {"ATK": "atk", "DEF": "def"}


def card_rows(card_db, query: str = "", type_id: Optional[int] = None) -> List[dict]:
    """Filas de la lista (id, nombre, ATK/DEF, tipo, estrellas, coste, senha). Búsqueda por nombre o número."""
    q = query.strip().lower()
    rows: List[dict] = []
    for cid in range(1, 723):
        c = card_db.get(cid)
        if not c:
            continue
        if q and q not in c.name.lower() and q not in str(c.card_id):
            continue
        if type_id is not None and c.type_id != type_id:
            continue
        pw = (c.password or "").lower()
        rows.append({"id": cid, "name": c.name, "atk": c.atk, "def": c.def_, "type_id": c.type_id, "gs1": c.gs1,
                     "gs2": c.gs2, "cost": c.star_cost, "password": "" if (not pw or pw in NO_PASSWORD_VALUES) else c.password})
    return rows


def card_form(card_db, cid: int) -> Optional[dict]:
    """Valores del inspector (lo guardado en la sesión)."""
    c = card_db.get(cid)
    if not c:
        return None
    return {"id": cid, "name": c.name, "atk": c.atk, "def": c.def_, "type_id": c.type_id, "gs1": c.gs1, "gs2": c.gs2,
            "cost": c.star_cost, "password": c.password, "description": c.description or ""}


def _form_values(values: dict) -> CardFormValues:
    return CardFormValues(name=str(values.get("name", "")), atk=str(values.get("atk", "")), def_=str(values.get("def", "")),
                          cost=str(values.get("cost", "")), password=str(values.get("password", "")),
                          description=str(values.get("description", "")))


def _issue_field(issue: Issue) -> str:
    code = issue.code
    if code in ("card.stat_not_integer", "card.stat_range"):
        return _STAT_FIELD.get(issue.params.get("label", ""), "atk")
    for prefix, field_name in (("card.cost", "cost"), ("card.password", "password"), ("card.name", "name"), ("card.desc", "description")):
        if code.startswith(prefix):
            return field_name
    return ""


def form_issues(card_db, cid: int, values: dict) -> List[dict]:
    """Errores de validación del formulario, cada uno con el campo al que pertenece y el texto ya traducido."""
    card = card_db.get(cid)
    return [{"field": _issue_field(i), "code": i.code, "text": i.text}
            for i in card_form_problems(card_db, card, _form_values(values))]


def form_counters(values: dict) -> dict:
    """Contadores de letras de nombre y descripción: {letters, max, level}."""
    n, d = text_counters(str(values.get("name", "")), str(values.get("description", "")))
    return {"name": {"letters": n.letters, "max": n.maximum, "level": n.level},
            "description": {"letters": d.letters, "max": d.maximum, "level": d.level}}


def _scratch_save(card_db):
    """Simula el guardado de textos sobre un SLUS en blanco (como CardDatabase.check_text_capacity) y devuelve (problemas, uso)."""
    from core.cards import SLUS_NAMES_MAX_OFFSET, TOTAL_CARDS, WA_PASSWORDS_OFFSET
    scratch_exe = bytearray(SLUS_NAMES_MAX_OFFSET + 0x1000)
    scratch_wa = bytearray(WA_PASSWORDS_OFFSET + TOTAL_CARDS * 8)
    saved = (getattr(card_db, "last_save_issues", []), getattr(card_db, "last_text_usage", {}))
    try:
        card_db.save_to_exe_and_wa(scratch_exe, scratch_wa)
        return list(card_db.last_save_issues), dict(card_db.last_text_usage)
    finally:
        card_db.last_save_issues, card_db.last_text_usage = saved


def text_capacity(card_db) -> dict:
    """Espacio de textos del SLUS: {status ok|issues|error, needed, capacity, over, message}."""
    try:
        issues, usage = _scratch_save(card_db)
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "needed": 0, "capacity": 0, "over": False, "message": msg("cards.textcap_error", exc=exc)}
    needed, cap = usage.get("desc_needed", 0), usage.get("desc_capacity", 0)
    cap_state = check_text_capacity(card_db)
    return {"status": "issues" if issues else "ok", "needed": needed, "capacity": cap,
            "over": bool(cap and needed > cap), "message": cap_state.message}


_CARD_ATTRS = ("name", "atk", "def_", "gs1", "gs2", "password", "star_cost", "description")


def save_card(card_db, cid: int, values: dict, gs1: int, gs2: int, force: bool = False) -> dict:
    """Valida y guarda. status: ok | invalid (issues) | capacity (los textos ya no caben: no se guarda salvo force) | missing."""
    card = card_db.get(cid)
    if not card:
        return {"status": "missing"}
    issues = form_issues(card_db, cid, values)
    if issues:
        return {"status": "invalid", "issues": issues}
    before = {a: getattr(card, a) for a in _CARD_ATTRS}
    was_over = True if force else text_capacity(card_db)["over"]   # si ya estaba excedido no se vuelve a preguntar
    names = list(GUARDIAN_STARS)
    gs1_name = names[gs1] if 0 <= gs1 < len(names) else names[card.gs1]
    gs2_name = names[gs2] if 0 <= gs2 < len(names) else names[card.gs2]
    apply_card_form(card, _form_values(values), gs1_name, gs2_name)
    cap = text_capacity(card_db)
    if cap["over"] and not was_over:
        for a, v in before.items():
            setattr(card, a, v)
        return {"status": "capacity", "needed": cap["needed"], "capacity": cap["capacity"]}
    return {"status": "ok", "form": card_form(card_db, cid), "capacity": cap}


def card_view(card_db, graphics_db, cid: int, values: Optional[dict] = None, with_art: bool = True) -> Optional[dict]:
    """Datos para dibujar la carta: colores del marco, estrellas de nivel, Guardian Stars, textos y la ilustración (PNG base64)."""
    import base64
    import io
    from core.card_renderer import GUARDIAN_STAR_DATA, calculate_level_stars, get_card_theme
    base = card_db.get(cid)
    if not base:
        return None
    from core.cards import Card

    def num(raw, default):
        raw = str(raw if raw is not None else "").strip().replace(",", "")
        return int(raw) if raw.isdigit() else default
    v = values or {}
    card = Card(card_id=cid, name=(str(v.get("name", "")).strip() or base.name), atk=num(v.get("atk"), base.atk),
                def_=num(v.get("def"), base.def_), type_id=base.type_id, gs1=base.gs1, gs2=base.gs2,
                password=(str(v.get("password", "")).strip() or base.password), star_cost=num(v.get("cost"), base.star_cost),
                description=str(v["description"]).strip() if "description" in v else (base.description or ""))
    for key in ("gs1", "gs2"):
        if isinstance(v.get(key), int) and 0 <= v[key] <= 10:
            setattr(card, key, v[key])
    theme = dict(get_card_theme(card.type_id))
    art = None
    custom = False
    if graphics_db is not None:
        custom = cid in getattr(graphics_db, "_custom_artworks", {}) or cid in getattr(graphics_db, "_raw_art", {})
        if with_art:
            img = graphics_db.get_card_art(cid)
            if img is not None:
                buf = io.BytesIO()
                img.convert("RGB").save(buf, "PNG")
                art = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    sym = lambda g: GUARDIAN_STAR_DATA.get(g, GUARDIAN_STAR_DATA[0])["sym"]  # noqa: E731
    return {"id": cid, "name": card.name, "atk": card.atk, "def": card.def_, "type_id": card.type_id, "gs1": card.gs1,
            "gs2": card.gs2, "gs1_sym": sym(card.gs1), "gs2_sym": sym(card.gs2), "level": calculate_level_stars(card),
            "cost": card.star_cost, "password": card.password, "description": card.description, "theme": theme,
            "art": art, "custom_art": custom}


def set_art(graphics_db, cid: int, path: str) -> dict:
    """Asigna una ilustración (PNG/JPG) a la carta; se reduce a 102×96. status: ok | unsupported_format | read_error."""
    import os
    name = os.path.basename(path)
    if os.path.splitext(path)[1].lower() not in ART_EXTENSIONS:
        return {"status": "unsupported_format", "file": name}
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.load()
            graphics_db.set_custom_art(cid, im.convert("RGB"))
    except Exception as exc:  # noqa: BLE001
        return {"status": "read_error", "file": name, "error": str(exc)}
    return {"status": "ok", "file": name}


def clear_art(graphics_db, cid: int) -> None:
    graphics_db.clear_custom_art(cid)


def default_png_name(card_db, cid: int) -> str:
    import re
    c = card_db.get(cid)
    name = re.sub(r'[^A-Za-z0-9_.-]+', '_', c.name if c else '').strip('_')
    return f"{cid:03d}_{name}.png" if name else f"{cid:03d}.png"


def export_png(card_db, graphics_db, cid: int, out_path: str) -> dict:
    """Exporta SOLO la ilustración interna de la carta (la imagen grande de 102×96 que va dentro del marco), a tamaño nativo y con la
    transparencia de la CLUT como alfa. Usa la de la sesión (propia, si la tiene) o la original del disco. status: ok | missing | failed."""
    if not card_db.get(cid):
        return {"status": "missing"}
    try:
        img = graphics_db.get_card_art_rgba(cid) if graphics_db is not None else None
        if img is None:
            return {"status": "failed", "error": "no art"}
        img.save(out_path, "PNG")
    except Exception as exc:  # noqa: BLE001
        return {"status": "failed", "error": str(exc)}
    return {"status": "ok", "path": out_path}
