"""Servicio del Mazo Inicial (sin Tkinter): tabla y probabilidades, pesos, presets, normalizar, reset, importar y la lógica
de los diálogos «Probabilidad...» y «Catálogo». Los diálogos y widgets siguen en la GUI.

Mensajes y errores llevan el texto español actual ya renderizado (los errores, además, código + parámetros).
"""
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

from core.card_data import CARD_TYPES
from core.cdrom import PS1DiscImage
from services.cards import Issue, card_display_name, card_object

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
        sum_text = f"Pool {pool_filter} Suma: {p_obj.total_weight}/2048 (Tiros: {p_obj.draws})"
    else:
        sum_text = "7 Pools Activos (40 cartas mazo)"
    return StarterTable(rows, sum_text, f"Cartas en vista: {len(rows)}")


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
    return SelectedCard(pool_idx, pool_text, weight, f"{pool_pct:.3f} %", f"{deck_prob:.2f} %", f"{expected:.2f} copias")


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
    return f"{pp.pool_pct:.3f} %", f"{pp.deck_prob:.2f} %", f"{pp.expected:.2f} copias"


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
        return Result(False, Issue("starter.weight_invalid", {}, "El peso debe ser un número entero entre 0 y 2048."))
    p_idx = parse_pool_index(pool_text)
    db.set_pool_card_weight(p_idx, cid, new_weight)
    return Result(True, None, f"Peso actualizado para #{cid:03d} {card_display_name(card_db, cid)} en Pool {p_idx}: {new_weight} / 2048.",
                  card_id=cid, pool_index=p_idx, weight=new_weight)


def remove_confirm_text(card_db, cid: int, pool_text: str) -> str:
    return f"¿Deseas quitar a #{cid:03d} {card_display_name(card_db, cid)} de Pool {parse_pool_index(pool_text)} (peso 0)?"


def remove_card(db, card_db, cid: int, pool_text: str) -> str:
    p_idx = parse_pool_index(pool_text)
    db.remove_card(cid, pool_index=p_idx)
    return f"#{cid:03d} {card_display_name(card_db, cid)} eliminada de Pool {p_idx}."


def normalize(db, pool_filter: Optional[int]) -> str:
    db.normalize(pool_index=pool_filter)
    return f"Pool {pool_filter} normalizado a 2048." if pool_filter is not None else "Todos los 7 pools normalizados a 2048."


NORMALIZE_OK_SUFFIX = "\nSuma de pesos verificada en 2048 por pool."
RESET_CONFIRM_TEXT = "¿Deseas restablecer los 7 pools del mazo inicial a los valores originales de Vanilla?"
RESET_DONE_STATUS = "Mazo inicial restablecido a Vanilla (7 pools)."
RESET_DONE_TEXT = "Los 7 pools del mazo inicial han sido restaurados con la distribución original de Yu-Gi-Oh! Forbidden Memories."


def reset_to_vanilla(db) -> None:
    db.reset_to_vanilla()


def not_found_text(query: str) -> str:
    return f"No se encontró ninguna carta que coincida con '{query}'.\nIngresa un número (1-722) o parte del nombre."


def quick_add(db, card_db, cid: int) -> Result:
    cname = card_display_name(card_db, cid)
    curr = db.get_weight(cid)
    new_weight = curr + 10 if curr > 0 else 10
    db.set_card_weight(cid, new_weight)
    p_idx = db.route_card_to_pool(cid)
    pw = db.get_pool_weight(cid, p_idx)
    return Result(True, None, f"#{cid:03d} {cname} asignada a Pool {p_idx} con peso {pw}/2048 ({new_weight} slots).",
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
        tname = CARD_TYPES[card.type_id] if card.type_id < len(CARD_TYPES) else "Monstruo"
        if card.type_id < 20:
            details = f"Tipo: {tname} | ATK: {card.atk} / DEF: {card.def_} | GS1: {card.gs1_name}"
        else:
            details = f"Tipo: {tname} | Magia / Trampa / Ritual"
    else:
        details = "Carta Yu-Gi-Oh! Forbidden Memories"
    status = (f"✔ Ya en Pool {pool_idx} con peso {curr_w}/2048 ({curr_pct:.2f}%)" if curr_w > 0
              else "⚪ No incluida actualmente en este pool (0 peso)")
    return PromptInfo(cname, pool_idx, curr_w, details, status, curr_w > 0, curr_w if curr_w > 0 else 48)


def prompt_pool_status(db, cid: int, p_idx: int) -> Tuple[int, str, bool]:
    """(peso actual, texto de estado, ¿ya incluida?) al cambiar de pool en el diálogo."""
    w = db.get_pool_weight(cid, p_idx)
    if w > 0:
        return w, f"✔ Ya en Pool {p_idx} con peso {w}/2048 ({(w/2048.0)*100:.2f}%)", True
    return w, f"⚪ No incluida actualmente en Pool {p_idx} (0 peso)", False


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
    return (f"• Probabilidad por tiro en {pp.pool_name} ({pp.draws} tiros): {val}/2048 ({pp.pool_pct:.2f}%)",
            f"• Probabilidad de tener ≥1 copia en el Mazo Inicial: {pp.deck_prob:.1f}%",
            f"• Copias promedio esperadas en el mazo: {pp.expected:.2f}")


def prompt_confirm(db, card_db, cid: int, p_idx: int, weight_text: str) -> Result:
    try:
        w = int(weight_text.strip())
        if not (1 <= w <= 2048):
            raise ValueError()
    except ValueError:
        return Result(False, Issue("starter.prompt_weight_invalid", {}, "Por favor ingresa un peso válido entre 1 y 2048."))
    db.set_pool_card_weight(p_idx, cid, w)
    cname = card_display_name(card_db, cid)
    pp = pool_prob(db, w, p_idx)
    msg = f"#{cid:03d} {cname} asignada a Pool {p_idx} con peso {w}/2048 ({pp.pool_pct:.2f}% tiro, {pp.deck_prob:.1f}% en mazo)."
    text = (f"¡#{cid:03d} {cname} asignada exitosamente a Pool {p_idx}!\n\n"
            f"• Peso asignado: {w} / 2048\n"
            f"• Probabilidad por tiro en pool: {pp.pool_pct:.2f}%\n"
            f"• Probabilidad en Mazo Inicial (40 cartas): {pp.deck_prob:.1f}%\n\n"
            f"Al exportar la ROM, el cambio quedará grabado directamente en DATA/WA_MRG.MRG (sector 7983).")
    return Result(True, None, msg, text, cid, p_idx, w)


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
        rows.append(CatalogRow(cid, _catalog_values(card_db, cid, f"✔ {cur_w} slots" if cur_w > 0 else "—")))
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
    return f"Tiro: {pool_pct:.2f}% | Mazo 40: {deck_prob:.1f}% | Copias: {expected:.2f}"


@dataclass
class CatalogSelection:
    cur_weight: int
    status_text: str
    set_weight: Optional[str]      # valor a poner en el campo de slots (None = no tocar)
    ensure_default: bool           # si el campo vale 0, ponerlo en "10"


def catalog_selection(db, cid: int) -> CatalogSelection:
    cur_w = db.get_weight(cid)
    if cur_w > 0:
        return CatalogSelection(cur_w, f"En Pool Actual: {cur_w} slots ({(cur_w / 1024.0) * 100.0:.2f}%)", str(cur_w), False)
    return CatalogSelection(0, "En Pool Actual: No incluida (0 slots)", None, True)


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
        return CatalogApply(False, Issue("starter.catalog_weight_invalid", {}, "El peso debe ser un número entero entre 0 y 2048."))
    db.set_card_weight(cid, w)
    cname = card_display_name(card_db, cid)
    row = _catalog_values(card_db, cid, f"✔ {w} peso" if w > 0 else "—")
    if w > 0:
        status = f"En Pool Actual: {w}/2048 ({(w / 2048.0) * 100.0:.2f}%)"
        msg = f"#{cid:03d} {cname} agregada/actualizada con peso {w}/2048 en el Mazo Inicial."
    else:
        status = "En Pool Actual: No incluida (0 peso)"
        msg = f"#{cid:03d} {cname} retirada del Mazo Inicial (0 peso)."
    return CatalogApply(True, None, row, status, msg)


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
    return f"¡Mazo inicial importado con éxito ({loaded} slots / 7 pools) de {os.path.basename(path)}!"
