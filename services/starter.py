"""Servicio del Mazo Inicial (sin Tkinter): tabla y probabilidades, pesos, presets, normalizar, reset, importar y la lógica
de los diálogos «Probabilidad...» y «Catálogo». Los diálogos y widgets siguen en la GUI.

Mensajes y errores llevan el texto español actual ya renderizado (los errores, además, código + parámetros).
"""
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

from core.card_data import CARD_TYPES
from core.cdrom import PS1DiscImage
from services.cards import Issue, card_display_name, card_object
from services.i18n import msg

POOL_OPTIONS = [
    "Pool 0: Monstruos Menores (16 cartas)",
    "Pool 1: Monstruos Medios (16 cartas)",
    "Pool 2: Monstruos Mayores (4 cartas)",
    "Pool 3: Monstruos Clave / Jefes (1 carta)",
    "Pool 4: Magias de Limpieza (1 carta)",
    "Pool 5: Magias de Campo (1 carta)",
    "Pool 6: Magias de Equipo (1 carta)",
]


@dataclass
class Result:
    ok: bool
    error: Optional[Issue] = None
    message: str = ""
    dialog_text: str = ""
    card_id: int = 0
    pool_index: int = 0
    weight: int = 0


# ----------------------------------------------------------------------
# Parseo de pools
# ----------------------------------------------------------------------
def parse_pool_filter(text: str) -> Optional[int]:
    if "Todos" in text:
        return None
    for i in range(7):
        if f"Pool {i}" in text:
            return i
    return None


def parse_pool_index(text: str) -> int:
    """«Pool N: ...» -> N, o 0 si el texto no tiene ese formato."""
    try:
        return int(text.split(":")[0].replace("Pool", "").strip())
    except (ValueError, IndexError):
        return 0


def parse_pool_index_strict(text: str) -> int:
    """Igual, pero propaga ValueError (comportamiento heredado de _on_starter_pool_changed)."""
    return int(text.split(":")[0].replace("Pool", "").strip())


# ----------------------------------------------------------------------
# Tabla
# ----------------------------------------------------------------------
@dataclass
class StarterRow:
    card_id: int
    values: tuple


@dataclass
class StarterTable:
    rows: List[StarterRow]
    slots_sum_text: str
    count_text: str


def starter_table(db, card_db, pool_filter: Optional[int], query: str) -> StarterTable:
    query = query.strip().lower()
    rows = []
    for item in db.get_active_cards(pool_filter=pool_filter):
        cid = item["card_id"]
        name = card_display_name(card_db, cid)
        if query and (query not in name.lower() and query not in str(cid)):
            continue
        rows.append(StarterRow(cid, (
            f"#{cid:03d}", name, item.get("pool_name", f"Pool {item.get('pool_index', 0)}"),
            f"{item['weight']} / 2048", f"{item['pool_pct']:.3f} %", f"{item['deck_prob_pct']:.2f} %",
            f"{item['expected_copies']:.2f}")))
    if pool_filter is not None and pool_filter < len(db.pools):
        p_obj = db.pools[pool_filter]
        sum_text = msg("starter.starter_table_1", pool_filter=pool_filter, total_weight=p_obj.total_weight, draws=p_obj.draws)
    else:
        sum_text = msg("starter.starter_table_2")
    return StarterTable(rows, sum_text, msg("starter.starter_table_3", shown=len(rows)))


# ----------------------------------------------------------------------
# Carta seleccionada / probabilidades
# ----------------------------------------------------------------------
@dataclass
class SelectedCard:
    pool_index: int
    pool_text: Optional[str]     # None si el índice no tiene opción
    weight: int
    pool_pct_text: str
    deck_prob_text: str
    expected_text: str


def selected_card(db, cid: int, pool_filter: Optional[int]) -> SelectedCard:
    pool_idx = pool_filter
    if pool_idx is None:
        pool_idx = db.route_card_to_pool(cid)
    pool_text = POOL_OPTIONS[pool_idx] if 0 <= pool_idx < len(POOL_OPTIONS) else None
    weight = db.get_pool_weight(cid, pool_idx)
    pool_pct = db.get_card_percentage(cid, pool_index=pool_idx)
    deck_prob = db.get_authentic_probability_in_deck(cid)
    expected = db.get_authentic_expected_copies(cid)
    return SelectedCard(pool_idx, pool_text, weight, f"{pool_pct:.3f} %", f"{deck_prob:.2f} %", msg("starter.selected_card", expected=expected))


@dataclass
class PoolProb:
    pool_pct: float
    deck_prob: float
    expected: float
    draws: int
    pool_name: str


def pool_prob(db, weight: int, p_idx: int) -> PoolProb:
    draws = db.pools[p_idx].draws if p_idx < len(db.pools) else 1
    pool_pct = (weight / 2048.0) * 100.0
    p_none = (1.0 - (weight / 2048.0)) ** draws if weight < 2048 else 0.0
    deck_prob = max(0.0, min(100.0, (1.0 - p_none) * 100.0))
    expected = draws * (weight / 2048.0)
    name = db.pools[p_idx].name if p_idx < len(db.pools) else ""
    return PoolProb(pool_pct, deck_prob, expected, draws, name)


def prob_label_texts(db, weight: int, pool_text: str) -> Tuple[str, str, str]:
    """(pool %, prob. en mazo, copias esperadas) para las etiquetas del inspector."""
    pp = pool_prob(db, weight, parse_pool_index(pool_text))
    return f"{pp.pool_pct:.3f} %", f"{pp.deck_prob:.2f} %", msg("starter.selected_card", expected=pp.expected)


def clamp_typed_weight(text: str) -> Optional[int]:
    """Peso tecleado limitado a 0..2048, o None si no es un entero."""
    try:
        return max(0, min(2048, int(text.strip())))
    except ValueError:
        return None


def weight_in_pool(db, cid: int, pool_text: str) -> int:
    return db.get_pool_weight(cid, parse_pool_index_strict(pool_text))


# ----------------------------------------------------------------------
# Edición
# ----------------------------------------------------------------------
def save_weight(db, card_db, cid: int, pool_text: str, weight_text: str) -> Result:
    new_weight = clamp_typed_weight(weight_text)
    if new_weight is None:
        return Result(False, Issue("starter.weight_invalid", {}))
    p_idx = parse_pool_index(pool_text)
    db.set_pool_card_weight(p_idx, cid, new_weight)
    return Result(True, None, msg("starter.save_weight", cid=cid, name=card_display_name(card_db, cid), p_idx=p_idx, new_weight=new_weight),
                  card_id=cid, pool_index=p_idx, weight=new_weight)


def remove_confirm_text(card_db, cid: int, pool_text: str) -> str:
    return msg("starter.remove_confirm_text", cid=cid, name=card_display_name(card_db, cid), pool=parse_pool_index(pool_text))


def remove_card(db, card_db, cid: int, pool_text: str) -> str:
    p_idx = parse_pool_index(pool_text)
    db.remove_card(cid, pool_index=p_idx)
    return msg("starter.remove_card", cid=cid, name=card_display_name(card_db, cid), p_idx=p_idx)


def normalize(db, pool_filter: Optional[int]) -> str:
    db.normalize(pool_index=pool_filter)
    return msg("starter.normalize_1", pool_filter=pool_filter) if pool_filter is not None else msg("starter.normalize_2")


def normalize_ok_suffix() -> str:
    return msg("starter.normalize_ok_suffix")


def reset_confirm_text() -> str:
    return msg("starter.reset_confirm_text")


def reset_done_status() -> str:
    return msg("starter.reset_done_status")


def reset_done_text() -> str:
    return msg("starter.reset_done_text")


def reset_to_vanilla(db) -> None:
    db.reset_to_vanilla()


def not_found_text(query: str) -> str:
    return msg("starter.not_found_text", query=query)


def quick_add(db, card_db, cid: int) -> Result:
    cname = card_display_name(card_db, cid)
    curr = db.get_weight(cid)
    new_weight = curr + 10 if curr > 0 else 10
    db.set_card_weight(cid, new_weight)
    p_idx = db.route_card_to_pool(cid)
    pw = db.get_pool_weight(cid, p_idx)
    return Result(True, None, msg("starter.quick_add", cid=cid, cname=cname, p_idx=p_idx, pw=pw, new_weight=new_weight),
                  card_id=cid, pool_index=p_idx, weight=new_weight)


# ----------------------------------------------------------------------
# Diálogo «Probabilidad...» (asignar a un pool)
# ----------------------------------------------------------------------
@dataclass
class PromptInfo:
    cname: str
    pool_index: int
    cur_weight: int
    details_text: str
    status_text: str
    status_ok: bool
    default_weight: int


def prompt_info(db, card_db, cid: int, pool_filter: Optional[int]) -> PromptInfo:
    cname = card_display_name(card_db, cid)
    card = card_object(card_db, cid)
    pool_idx = pool_filter
    if pool_idx is None:
        pool_idx = db.route_card_to_pool(cid)
    curr_w = db.get_pool_weight(cid, pool_idx)
    curr_pct = db.get_card_percentage(cid, pool_index=pool_idx)
    if card:
        tname = CARD_TYPES[card.type_id] if card.type_id < len(CARD_TYPES) else msg("starter.type_fallback")
        if card.type_id < 20:
            details = msg("starter.prompt_info_1", tname=tname, atk=card.atk, def_=card.def_, gs1_name=card.gs1_name)
        else:
            details = msg("starter.prompt_info_2", tname=tname)
    else:
        details = msg("starter.prompt_info_3")
    status = (msg("starter.prompt_info_4", pool_idx=pool_idx, curr_w=curr_w, curr_pct=curr_pct) if curr_w > 0
              else msg("starter.prompt_info_5"))
    return PromptInfo(cname, pool_idx, curr_w, details, status, curr_w > 0, curr_w if curr_w > 0 else 48)


def prompt_pool_status(db, cid: int, p_idx: int) -> Tuple[int, str, bool]:
    """(peso actual, texto de estado, ¿ya incluida?) al cambiar de pool en el diálogo."""
    w = db.get_pool_weight(cid, p_idx)
    if w > 0:
        return w, msg("starter.prompt_pool_status_1", p_idx=p_idx, w=w, pct=(w/2048.0)*100), True
    return w, msg("starter.prompt_pool_status_2", p_idx=p_idx), False


def prompt_clamp(text: str) -> Optional[int]:
    """Peso del diálogo limitado a 1..2048; None si vacío o no numérico."""
    raw = text.strip()
    if not raw:
        return None
    try:
        return max(1, min(2048, int(raw)))
    except ValueError:
        return None


def prompt_stats_texts(db, val: int, p_idx: int) -> Tuple[str, str, str]:
    pp = pool_prob(db, val, p_idx)
    return (msg("starter.prompt_stats_texts_1", pool_name=pp.pool_name, draws=pp.draws, val=val, pool_pct=pp.pool_pct),
            msg("starter.prompt_stats_texts_2", deck_prob=pp.deck_prob),
            msg("starter.prompt_stats_texts_3", expected=pp.expected))


def prompt_confirm(db, card_db, cid: int, p_idx: int, weight_text: str) -> Result:
    try:
        w = int(weight_text.strip())
        if not (1 <= w <= 2048):
            raise ValueError()
    except ValueError:
        return Result(False, Issue("starter.prompt_weight_invalid", {}))
    db.set_pool_card_weight(p_idx, cid, w)
    cname = card_display_name(card_db, cid)
    pp = pool_prob(db, w, p_idx)
    message = msg("starter.prompt_confirm_1", cid=cid, cname=cname, p_idx=p_idx, w=w, pool_pct=pp.pool_pct, deck_prob=pp.deck_prob)
    text = (msg("starter.prompt_confirm_2", cid=cid, cname=cname, p_idx=p_idx, w=w, pool_pct=pp.pool_pct, deck_prob=pp.deck_prob))
    return Result(True, None, message, text, cid, p_idx, w)


# ----------------------------------------------------------------------
# Diálogo «Catálogo»
# ----------------------------------------------------------------------
@dataclass
class CatalogRow:
    card_id: int
    values: tuple


def _catalog_values(card_db, cid: int, pool_txt: str) -> tuple:
    card = card_object(card_db, cid)
    cname = card_display_name(card_db, cid)
    tname = CARD_TYPES[card.type_id] if card and card.type_id < len(CARD_TYPES) else "Monster"
    stats_txt = f"{card.atk}/{card.def_}" if card and card.type_id < 20 else "—"
    return (f"#{cid:03d}", cname, tname, stats_txt, pool_txt)


def catalog_rows(db, card_db, query: str, type_filter: str) -> List[CatalogRow]:
    q = query.strip().lower()
    rows = []
    for cid in range(1, 723):
        card = card_object(card_db, cid)
        cname = card_display_name(card_db, cid)
        tname = CARD_TYPES[card.type_id] if card and card.type_id < len(CARD_TYPES) else "Monster"
        if type_filter != "Todos" and tname != type_filter:
            continue
        if q and (q not in cname.lower() and q not in str(cid) and q not in tname.lower()):
            continue
        cur_w = db.get_weight(cid)
        rows.append(CatalogRow(cid, _catalog_values(card_db, cid, msg("starter.catalog_rows", cur_w=cur_w) if cur_w > 0 else "—")))
    return rows


def catalog_stats_text(text: str) -> Optional[str]:
    try:
        w = max(0, min(1024, int(text.strip())))
    except ValueError:
        return None
    pool_pct = (w / 1024.0) * 100.0
    p_none = (1.0 - (w / 1024.0)) ** 40 if w < 1024 else 0.0
    deck_prob = max(0.0, min(100.0, (1.0 - p_none) * 100.0))
    expected = 40.0 * (w / 1024.0)
    return msg("starter.catalog_stats_text", pool_pct=pool_pct, deck_prob=deck_prob, expected=expected)


@dataclass
class CatalogSelection:
    cur_weight: int
    status_text: str
    set_weight: Optional[str]      # valor a poner en el campo de slots (None = no tocar)
    ensure_default: bool           # si el campo vale 0, ponerlo en "10"


def catalog_selection(db, cid: int) -> CatalogSelection:
    cur_w = db.get_weight(cid)
    if cur_w > 0:
        return CatalogSelection(cur_w, msg("starter.catalog_selection_1", cur_w=cur_w, pct=(cur_w / 1024.0) * 100.0), str(cur_w), False)
    return CatalogSelection(0, msg("starter.catalog_selection_2"), None, True)


@dataclass
class CatalogApply:
    ok: bool
    error: Optional[Issue] = None
    row_values: Optional[tuple] = None
    status_text: str = ""
    message: str = ""


def catalog_apply(db, card_db, cid: int, weight_text: str) -> CatalogApply:
    try:
        w = max(0, min(2048, int(weight_text.strip())))
    except ValueError:
        return CatalogApply(False, Issue("starter.catalog_weight_invalid", {}))
    db.set_card_weight(cid, w)
    cname = card_display_name(card_db, cid)
    row = _catalog_values(card_db, cid, msg("starter.catalog_apply_1", w=w) if w > 0 else "—")
    if w > 0:
        status = msg("starter.catalog_apply_2", w=w, pct=(w / 2048.0) * 100.0)
        message = msg("starter.catalog_apply_3", cid=cid, cname=cname, w=w)
    else:
        status = msg("starter.catalog_apply_4")
        message = msg("starter.catalog_apply_5", cid=cid, cname=cname)
    return CatalogApply(True, None, row, status, message)


# ----------------------------------------------------------------------
# Importar mazo inicial de una ISO/mod
# ----------------------------------------------------------------------
def import_from_disc(db, path: str) -> int:
    """Importa los slots/pools del mazo inicial. Devuelve cuántos slots se cargaron (0 = nada válido)."""
    iso = PS1DiscImage(path)
    slus_key = None
    wa_key = None
    for k in iso.file_table:
        if any(x in k.upper() for x in ("SLUS_", "SLES_", "SLPM_")):
            slus_key = k
        elif "WA_MRG.MRG" in k.upper():
            wa_key = k
    slus_key = slus_key or "SLUS_014.11"
    exe_bytes = iso.extract_file(slus_key) if slus_key in iso.file_table else None
    wa_bytes = iso.extract_file(wa_key) if wa_key and wa_key in iso.file_table else None
    loaded = 0
    if wa_bytes is not None:
        loaded = db.import_from_mod(wa_bytes, exe_bytes)
    elif exe_bytes is not None:
        loaded = db.import_from_mod(exe_bytes)
    return loaded


def imported_message(loaded: int, path: str) -> str:
    import os
    return msg("starter.imported_message", loaded=loaded, basename=os.path.basename(path))


def add_preview(db, cid: int, pool_index: int, weight: int) -> dict:
    """Vista previa del diálogo «Añadir al mazo inicial»: suma del pool tras el cambio y si pasa de 2048 (se normalizará)."""
    if not (0 <= pool_index < len(db.pools)):
        return {"pool_total": 0, "over": False, "current": 0}
    pool = db.pools[pool_index]
    current = db.get_pool_weight(cid, pool_index)
    total = pool.total_weight - current + max(0, int(weight))
    return {"pool_total": total, "over": total > 2048, "current": current}


# ----------------------------------------------------------------------
# Pantalla nueva (webui): pools y filas con datos simples
# ----------------------------------------------------------------------
def pool_overview(db) -> List[dict]:
    """Los pools del mazo inicial: índice, nº de cartas activas, suma de pesos y si fueron editados desde la carga."""
    return [{"index": p.index, "draws": p.draws, "sum": p.total_weight, "ok": p.total_weight == 2048,
             "cards": sum(1 for w in p.weights if w > 0), "edited": p.is_modified()} for p in db.pools]


def pool_rows(db, card_db, pool_index: int, query: str = "") -> Optional[dict]:
    """Cartas activas del pool {id, name, type_id, weight, pct}. None si el pool no existe."""
    if not (0 <= pool_index < len(db.pools)):
        return None
    q = query.strip().lower()
    pool = db.pools[pool_index]
    rows = []
    for item in db.get_active_cards(pool_filter=pool_index):
        cid = item["card_id"]
        name = card_display_name(card_db, cid)
        if q and q not in name.lower() and q not in str(cid):
            continue
        card = card_object(card_db, cid)
        rows.append({"id": cid, "name": name, "type_id": card.type_id if card else 0, "weight": item["weight"],
                     "pct": round(item["weight"] / 2048.0 * 100.0, 4)})
    return {"rows": rows, "sum": pool.total_weight, "target": 2048, "ok": pool.total_weight == 2048,
            "edited": pool.is_modified(), "draws": pool.draws}


def weight_from_pct(db, pool_index: int, pct_text: str) -> Optional[int]:
    """Peso (1..2048) que da la probabilidad pedida en el pool; None si no es un número."""
    try:
        pct = float(pct_text.strip().replace(",", "."))
    except ValueError:
        return None
    if pct != pct or pct < 0:
        return None
    return max(1, min(2048, int(round(pct / 100.0 * 2048))))


def pct_invalid_text() -> str:
    return msg("ui.starter.pct_invalid")


def import_none_text() -> str:
    return msg("ui.starter.import_none")
