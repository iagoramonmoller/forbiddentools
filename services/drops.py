"""Servicio de drops (sin Tkinter): tabla por duelista/pool, peso, normalizar, equalizadores, asignar carta,
buscador inverso, cartas ausentes e importación de tablas de un mod.

Los errores y mensajes llevan el texto español actual ya renderizado (más código + parámetros en los errores).
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.card_data import CARD_NAMES, get_card_name
from core.cdrom import PS1DiscImage
from core.drops import POOL_NAMES, POOL_TARGET_SUM, RANK_INFO
from services.cards import Issue

NO_PASSWORD = "fffffffe"


@dataclass
class DropEdit:
    ok: bool
    error: Optional[Issue] = None
    message: str = ""          # texto de estado/registro
    dialog_text: str = ""      # texto de un cuadro informativo (si lo hay)
    card_id: int = 0
    weight: int = 0
    count: int = 0
    duelist_name: str = ""


# ----------------------------------------------------------------------
# Tabla de drops del duelista/pool
# ----------------------------------------------------------------------
@dataclass
class DropRow:
    card_id: int
    weight: int
    values: tuple


@dataclass
class DropsTable:
    sum_text: str
    sum_ok: bool
    count_text: str
    rows: List[DropRow]


def drops_table(drop_db, card_db, duelist_id: int, pool_name: str, query: str, only_active: bool) -> Optional[DropsTable]:
    duelist = drop_db.get_duelist(duelist_id)
    if not duelist:
        return None
    pool_sum = duelist.get_pool_sum(pool_name)
    pct_sum = (pool_sum / float(POOL_TARGET_SUM)) * 100.0
    sum_ok = pool_sum == POOL_TARGET_SUM
    sum_text = f"Suma: {pool_sum} / {POOL_TARGET_SUM} ({pct_sum:.1f}%)"
    if not sum_ok:
        sum_text = f"Suma: {pool_sum} / {POOL_TARGET_SUM} ({pct_sum:.1f}%)  ⛔ BLOQUEA LA EXPORTACIÓN"

    query = query.strip().lower()
    active_count = 0
    items = []
    for cid in range(1, 723):
        w = duelist.get_card_weight(pool_name, cid)
        if w > 0:
            active_count += 1
        if only_active and w == 0:
            continue
        card_obj = card_db.get(cid)
        name = card_obj.name if card_obj else CARD_NAMES.get(cid, f"Card #{cid}")
        if query and (query not in name.lower() and query not in str(cid)):
            continue
        c_type = card_obj.type_name if card_obj else "—"
        c_stats = f"{card_obj.atk}/{card_obj.def_}" if card_obj else "—"
        pct = (w / float(POOL_TARGET_SUM)) * 100.0
        items.append(DropRow(cid, w, (f"#{cid:03d}", name, c_type, c_stats, f"{w} / {POOL_TARGET_SUM}",
                                      f"{pct:.2f} %", RANK_INFO[pool_name]["badge"])))
    # Orden: pesos distintos de cero primero (desc), luego por ID
    items.sort(key=lambda r: (r.weight, -r.card_id), reverse=True)
    return DropsTable(sum_text, sum_ok, f"Cartas en Pool: {active_count} / 722", items)


@dataclass
class CardWeightInfo:
    name_text: str
    weight: Optional[int]
    pct_text: str


def card_weight_info(drop_db, card_obj, duelist_id: int, pool_name: str, cid: int) -> CardWeightInfo:
    duelist = drop_db.get_duelist(duelist_id)
    if duelist:
        w = duelist.get_card_weight(pool_name, cid)
        return CardWeightInfo(f"Carta: #{cid:03d} {card_obj.name}", w, f"{(w / float(POOL_TARGET_SUM)) * 100.0:.2f} %")
    return CardWeightInfo(f"Carta: #{cid:03d} {card_obj.name}", None, "")


def weight_typing_pct(text: str) -> str:
    try:
        w = int(text.strip())
        return f"{(w / float(POOL_TARGET_SUM)) * 100.0:.2f} %"
    except ValueError:
        return "— %"


def save_weight(drop_db, duelist_id: int, pool_name: str, cid: int, text: str) -> DropEdit:
    """Guarda el peso de la carta en el pool. ok=False con error=None: no hay duelista (no se hace nada)."""
    try:
        new_w = max(0, min(POOL_TARGET_SUM, int(text.strip())))
    except ValueError:
        return DropEdit(False, Issue("drops.weight_not_integer", {"max": POOL_TARGET_SUM},
                                     f"El peso debe ser un número entero entre 0 y {POOL_TARGET_SUM}."))
    duelist = drop_db.get_duelist(duelist_id)
    if not duelist:
        return DropEdit(False)
    duelist.set_card_weight(pool_name, cid, new_w)
    return DropEdit(True, None, drop_update_message(duelist.name, pool_name, cid, new_w), card_id=cid, weight=new_w, duelist_name=duelist.name)


def drop_update_message(duelist_name: str, pool_name: str, cid: int, weight: int) -> str:
    pct = (weight / float(POOL_TARGET_SUM)) * 100.0
    return f"Drop actualizado: {duelist_name} [{pool_name}] -> #{cid:03d} {get_card_name(cid)} = {weight}/2048 ({pct:.2f}%)"


def normalize_pool(drop_db, duelist_id: int, pool_name: str) -> DropEdit:
    duelist = drop_db.get_duelist(duelist_id)
    if not duelist:
        return DropEdit(False)
    if duelist.normalize_pool(pool_name):
        return DropEdit(
            True, None,
            f"Pool normalizado con éxito: {duelist.name} [{pool_name}] suma exactamente 2048.",
            f"El pool {pool_name} de {duelist.name} ha sido auto-balanceado.\n\nSuma total: 2048 / 2048 (100.0%).")
    return DropEdit(False, Issue("drops.normalize_empty", {},
                                 "No se pudo normalizar: no hay cartas con peso mayor a 0 en este pool."))


# ----------------------------------------------------------------------
# Equalizadores y deshacer
# ----------------------------------------------------------------------
def snapshot_pools(duelists) -> Dict[int, Dict[str, List[int]]]:
    return {d.duelist_id: {p: list(w) for p, w in d.pools.items()} for d in duelists}


def restore_pools(drop_db, snap) -> None:
    for did, pools in snap.items():
        d = drop_db.get_duelist(did)
        if d:
            d.pools = {p: list(w) for p, w in pools.items()}


def undo_message(n: int) -> str:
    return f"Deshecha la última operación de igualación/alta de cartas ({n} oponente(s))."


@dataclass
class EqualizePlan:
    targets: list
    scope: str
    title: str
    confirm_text: str


def equalize_plan(drop_db, op: str, pool_name: str, all_duelists: bool, selected_duelist_id: int):
    """(plan, None) o (None, Issue) si no hay oponente seleccionado."""
    if all_duelists:
        targets = list(drop_db.duelists)
        scope = "los 39 oponentes"
    else:
        d = drop_db.get_duelist(selected_duelist_id)
        if not d:
            return None, Issue("drops.no_opponent", {}, "Selecciona un oponente primero.")
        targets = [d]
        scope = d.name
    titles = {
        "categories": ("Igualar categorías",
                       "Los 3 pools de drop (SA-POW, BCD, SA-TEC) pasarán a tener la misma lista de cartas. El mazo (Deck) no se toca."),
        "tec_pow": ("Igualar TEC/POW",
                    "SA-POW y SA-TEC compartirán cartas. BCD es un único pool y el mazo (Deck) no se toca."),
        "weights": ("Igualar pesos",
                    f"Todas las cartas del pool {pool_name} tendrán el mismo peso (2048 / nº de cartas)."),
    }
    title, desc = titles[op]
    extra = ("\n\nLas cartas añadidas entran con el mayor peso que tenían en los otros pools y cada pool "
             "se renormaliza a 2048. Usa «Igualar pesos» después si quieres pesos iguales."
             if op != "weights" else "")
    text = (f"{desc}\n\nAplicar a: {scope}.{extra}\n\n"
            "Puedes deshacer solo la última operación con «Deshacer». ¿Continuar?")
    return EqualizePlan(targets, scope, title, text), None


def apply_equalize(plan: EqualizePlan, op: str, pool_name: str) -> Tuple[Dict, int, str]:
    """Aplica la operación. Devuelve (copia para deshacer, nº tocado, mensaje de estado)."""
    undo = snapshot_pools(plan.targets)
    touched = 0
    for d in plan.targets:
        if op == "categories":
            touched += d.equalize_categories()
        elif op == "tec_pow":
            touched += d.equalize_tec_pow()
        else:
            touched += 1 if d.equalize_weights(pool_name) else 0
    what = "cartas añadidas" if op != "weights" else "pools igualados"
    return undo, touched, f"{plan.title}: {touched} {what} ({plan.scope})."


# ----------------------------------------------------------------------
# Asignar otra carta
# ----------------------------------------------------------------------
def assign_card(duelist, pool_name: str, card_text: str, weight_text: str) -> DropEdit:
    txt = card_text.strip()
    cid = None
    if txt.isdigit():
        val = int(txt)
        if 1 <= val <= 722:
            cid = val
    if cid is None:
        for i, name in CARD_NAMES.items():
            if txt.lower() in name.lower():
                cid = i
                break
    if not cid:
        return DropEdit(False, Issue("drops.card_not_found", {"query": txt}, f"No se encontró ninguna carta con '{txt}'."))
    try:
        w = max(1, min(POOL_TARGET_SUM, int(weight_text.strip())))
    except ValueError:
        return DropEdit(False, Issue("drops.weight_not_integer_simple", {}, "El peso debe ser un número entero."))
    duelist.set_card_weight(pool_name, cid, w)
    return DropEdit(True, None, f"Carta #{cid:03d} agregada al drop de {duelist.name} [{pool_name}] con peso {w}.",
                    card_id=cid, weight=w)


# ----------------------------------------------------------------------
# Buscador inverso
# ----------------------------------------------------------------------
@dataclass
class ReverseRow:
    iid: int
    values: tuple


@dataclass
class ReverseResult:
    rows: List[ReverseRow]
    count_text: str


def reverse_search(drop_db, query: str, rank_filter: str) -> ReverseResult:
    query = query.strip().lower()
    if not query:
        return ReverseResult([], "Coincidencias: 0")
    matched = []
    if query.isdigit():
        val = int(query)
        if 1 <= val <= 722:
            matched.append(val)
    for cid, name in CARD_NAMES.items():
        if query in name.lower() and cid not in matched:
            matched.append(cid)
        if len(matched) >= 15:
            break
    results = []
    for cid in matched:
        for d in drop_db.search_card_drops(cid):
            if rank_filter != "Todos los rangos" and d["pool_name"] != rank_filter:
                continue
            results.append(d)
    results.sort(key=lambda x: x["percentage"], reverse=True)
    rows = [ReverseRow(idx, (f"{r['duelist_id']:02d}", r["duelist_name"], r["rank_badge"],
                             f"{r['weight']} / {POOL_TARGET_SUM}", f"{r['percentage']:.2f} %",
                             f"#{r['card_id']:03d} {r['card_name']}", RANK_INFO[r["pool_name"]]["title"]))
            for idx, r in enumerate(results[:200])]
    return ReverseResult(rows, f"Coincidencias: {len(results)}")


REVERSE_POOL_MAP = {"S/A POW": "SA-POW", "B/C/D": "BCD", "S/A TEC": "SA-TEC"}


# ----------------------------------------------------------------------
# Cartas ausentes en drops
# ----------------------------------------------------------------------
def buy_status(card_db, card) -> str:
    """'Sí' | 'No (sin password)' | 'No (999.999)' | '—'. Comprable = password tecleable y costo distinto del tope."""
    if card is None or card_db.get(card.card_id) is None:
        return "—"
    if str(card.password).lower() == NO_PASSWORD:
        return "No (sin password)"
    if card.star_cost >= 999999:
        return "No (999.999)"
    return "Sí"


@dataclass
class MissingRow:
    card_id: int
    values: tuple


@dataclass
class MissingTable:
    rows: List[MissingRow]
    count_text: str


def missing_table(drop_db, card_db, fusion_db, query: str, type_filter: str, buy_filter: str) -> MissingTable:
    missing = drop_db.cards_without_drop()
    query = query.strip().lower()
    fusion_results = set(fusion_db.fusions.values()) if fusion_db.fusions else set()
    rows = []
    for cid in missing:
        card = card_db.get(cid)
        name = card.name if card else CARD_NAMES.get(cid, f"Carta #{cid:03d}")
        if query and query not in name.lower() and query not in str(cid):
            continue
        c_type = card.type_name if card else "—"
        if type_filter != "Todos los tipos" and c_type != type_filter:
            continue
        buy = buy_status(card_db, card)
        if buy_filter == "Compráveis" and buy != "Sí":
            continue
        if buy_filter == "No compráveis" and not buy.startswith("No"):
            continue
        stats = f"{card.atk}/{card.def_}" if card else "—"
        cost = f"{card.star_cost:,}".replace(",", ".") if card else "—"
        fus = ("Sí" if cid in fusion_results else "No") if fusion_results else "—"
        rows.append(MissingRow(cid, (f"#{cid:03d}", name, c_type, stats, cost, buy, fus)))
    return MissingTable(rows, f"Cartas sin drop: {len(missing)} (mostradas: {len(rows)})")


def parse_missing_weight(text: str) -> Optional[int]:
    try:
        w = int(text.strip())
        if not (1 <= w <= POOL_TARGET_SUM):
            return None
        return w
    except ValueError:
        return None


def missing_preview(cards: Sequence[int], duelists: Sequence[Any], pools: Sequence[str], w: Optional[int]) -> str:
    if w is None:
        return f"Peso inválido: usa un entero entre 1 y {POOL_TARGET_SUM}."
    if not cards or not duelists or not pools:
        return "Elige cartas (tabla), duelistas y al menos un pool."
    k = len(cards)
    add_total = k * w
    min_factor, n_pools, not_2048, overflow = 1.0, 0, 0, 0
    for d in duelists:
        for p in pools:
            n_pools += 1
            cur = d.get_pool_sum(p)
            if cur != POOL_TARGET_SUM:
                not_2048 += 1
            n_old = sum(1 for x in d.pools[p] if x > 0)
            if add_total > POOL_TARGET_SUM - n_old:
                overflow += 1
            if cur > 0:
                min_factor = min(min_factor, max(0.0, (POOL_TARGET_SUM - add_total) / float(cur)))
    txt = (f"{k} carta(s) × {w} = +{add_total} en {n_pools} pool(s). "
           f"Cada pool queda en {POOL_TARGET_SUM} / {POOL_TARGET_SUM}; "
           f"el resto de sus cartas se reduce hasta ×{min_factor:.2f} (proporcional).")
    if not_2048:
        txt += f"\n{not_2048} pool(s) hoy no suman 2048: se ajustarán igual."
    if overflow:
        txt += f"\n⚠ En {overflow} pool(s) el peso pedido no cabe y se recortará."
    return txt


def missing_add_problem(cards, duelists, pools, w) -> Optional[Tuple[str, Issue]]:
    """('error'|'info', Issue) si falta algo para añadir; None si se puede."""
    if w is None:
        return "error", Issue("drops.missing_weight", {"max": POOL_TARGET_SUM},
                              f"El peso debe ser un entero entre 1 y {POOL_TARGET_SUM}.")
    if not cards:
        return "info", Issue("drops.missing_no_cards", {}, "Selecciona al menos una carta en la tabla.")
    if not duelists:
        return "info", Issue("drops.missing_no_duelists", {}, "Selecciona al menos un duelista.")
    if not pools:
        return "info", Issue("drops.missing_no_pools", {}, "Marca al menos un pool (SA-POW, BCD, SA-TEC).")
    return None


def missing_add(cards, duelists, pools, w) -> Tuple[Dict, int, str]:
    """Añade las cartas escaladas. Devuelve (copia para deshacer, entradas añadidas, mensaje)."""
    undo = snapshot_pools(duelists)
    added = 0
    for d in duelists:
        for p in pools:
            added += d.add_cards_scaled(p, {c: w for c in cards})
    names = ", ".join(f"#{c:03d} {get_card_name(c)}" for c in cards[:4]) + ("…" if len(cards) > 4 else "")
    msg = (f"Cartas ausentes: {len(cards)} carta(s) [{names}] añadidas a {len(duelists)} duelista(s) × "
           f"{len(pools)} pool(s) con peso {w} ({added} entradas). Pools renormalizados a 2048.")
    return undo, added, msg


# ----------------------------------------------------------------------
# Importar tablas de drop de un mod
# ----------------------------------------------------------------------
def import_drops_from_mod(drop_db, path: str) -> int:
    """Importa las tablas de drop (sin el pool Deck) de un mod. Devuelve cuántos duelistas se importaron."""
    mod_disc = PS1DiscImage(path)
    slus_k = wa_k = None
    for k in mod_disc.file_table:
        if any(x in k.upper() for x in ("SLUS_", "SLES_", "SLPM_")):
            slus_k = k
        elif "WA_MRG.MRG" in k.upper():
            wa_k = k
    if not wa_k:
        raise ValueError("No se encontró DATA/WA_MRG.MRG en el mod.")
    mod_wa = mod_disc.extract_file(wa_k)
    mod_exe = mod_disc.extract_file(slus_k) if slus_k else None
    return drop_db.import_from_mod(mod_wa, mod_exe, include_deck=False)
