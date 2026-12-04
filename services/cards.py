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

ATK_DEF_MAX = 5110
COST_MAX = 999999


@dataclass
class Issue:
    code: str
    params: Dict[str, Any]
    text: str          # texto español ya renderizado (el que mostraba la GUI)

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
            out.append(Issue("card.stat_not_integer", {"label": label}, f"{label} debe ser un número entero"))
        elif int(raw) > ATK_DEF_MAX or int(raw) % 10:
            out.append(Issue("card.stat_range", {"label": label, "value": raw},
                             f"{label} {raw}: 0-5110 y múltiplo de 10"))
    raw_cost = form.cost.strip().replace(",", "")
    if not raw_cost.isdigit() or int(raw_cost) > COST_MAX:
        out.append(Issue("card.cost_range", {}, "el coste debe ser un entero entre 0 y 999999"))
    pwd = form.password.strip()
    pp = password_problem(pwd)
    if pp:
        out.append(Issue("card.password_invalid", {"password": pwd}, pp))
    else:
        others = [oid for oid, oc in card_db.cards.items() if oid != card.card_id and oc.password == pwd]
        if others and pwd not in ("fffffffe", "00000000"):
            out.append(Issue("card.password_duplicate", {"password": pwd, "card_id": others[0]},
                             f"la contraseña {pwd} ya la tiene la carta #{others[0]:03d}"))
    name = form.name.strip()
    if not name:
        out.append(Issue("card.name_empty", {}, "el nombre no puede estar vacío"))
    else:
        bad = unsupported_chars(name)
        if bad:
            out.append(Issue("card.name_bad_chars", {"chars": list(bad[:5])},
                             "el nombre tiene caracteres que el juego no puede mostrar: " + " ".join(repr(b) for b in bad[:5])))
        if text_letters(name) > NAME_MAX_LETTERS:
            out.append(Issue("card.name_too_long", {"letters": text_letters(name), "max": NAME_MAX_LETTERS},
                             f"el nombre tiene {text_letters(name)} letras (máximo {NAME_MAX_LETTERS})"))
    if form.description is not None:
        desc = form.description.strip()
        dn = text_letters(desc)
        if dn > DESC_MAX_LETTERS:
            out.append(Issue("card.desc_too_long", {"letters": dn, "max": DESC_MAX_LETTERS},
                             f"la descripción tiene {dn} letras (máximo {DESC_MAX_LETTERS})"))
        bad = unsupported_chars(desc, allow_newline_and_tags=True)
        if bad:
            out.append(Issue("card.desc_bad_chars", {"chars": list(bad[:5])},
                             "la descripción tiene caracteres que el juego no puede mostrar: " + " ".join(repr(b) for b in bad[:5])))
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
    return (f"Edición en lote: {changed}/{len(ids)} carta(s) modificadas "
            f"({', '.join(sorted(ops))}); IDs: {', '.join(str(i) for i in ids[:30])}"
            + (" …" if len(ids) > 30 else ""))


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
        return TextCapacity("error", f"No se pudo comprobar el espacio de textos: {exc}")
    if issues:
        msg = ("⚠ " + " | ".join(i["msg"] for i in issues[:3]) +
               (f" (+{len(issues) - 3} más)" if len(issues) > 3 else "") +
               " Acorta los textos antes de compilar.")
        return TextCapacity("issues", msg, list(issues))
    return TextCapacity("ok", "Espacio de textos del SLUS: OK")


# ----------------------------------------------------------------------
# Nombres y búsqueda de cartas (los usan fusiones, oponentes, drops y mazo inicial)
# ----------------------------------------------------------------------
def card_display_name(card_db, cid: int) -> str:
    """Nombre real de la carta priorizando los datos cargados en memoria."""
    from core.card_data import CARD_NAMES
    c = card_db.get(cid)
    if c and c.name:
        return c.name
    return CARD_NAMES.get(cid, f"Carta #{cid:03d}")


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
    return Card(card_id=cid, name=CARD_NAMES.get(cid, f"Carta #{cid:03d}"))
