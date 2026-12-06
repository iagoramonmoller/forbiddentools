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
from services.i18n import msg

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
    sum_text = msg("drops.drops_table_1", pool_sum=pool_sum, target=POOL_TARGET_SUM, pct_sum=pct_sum)
    if not sum_ok:
        sum_text = msg("drops.drops_table_2", pool_sum=pool_sum, target=POOL_TARGET_SUM, pct_sum=pct_sum)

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
    return DropsTable(sum_text, sum_ok, msg("drops.drops_table_3", active_count=active_count), items)


@dataclass
class CardWeightInfo:
    name_text: str
    weight: Optional[int]
    pct_text: str


def card_weight_info(drop_db, card_obj, duelist_id: int, pool_name: str, cid: int) -> CardWeightInfo:
    duelist = drop_db.get_duelist(duelist_id)
    if duelist:
        w = duelist.get_card_weight(pool_name, cid)
        return CardWeightInfo(msg("drops.card_weight_info", cid=cid, name=card_obj.name), w, f"{(w / float(POOL_TARGET_SUM)) * 100.0:.2f} %")
    return CardWeightInfo(msg("drops.card_weight_info", cid=cid, name=card_obj.name), None, "")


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
        return DropEdit(False, Issue("drops.weight_not_integer", {"max": POOL_TARGET_SUM}))
    duelist = drop_db.get_duelist(duelist_id)
    if not duelist:
        return DropEdit(False)
    duelist.set_card_weight(pool_name, cid, new_w)
    return DropEdit(True, None, drop_update_message(duelist.name, pool_name, cid, new_w), card_id=cid, weight=new_w, duelist_name=duelist.name)


def drop_update_message(duelist_name: str, pool_name: str, cid: int, weight: int) -> str:
    pct = (weight / float(POOL_TARGET_SUM)) * 100.0
    return msg("drops.drop_update_message", duelist_name=duelist_name, pool_name=pool_name, cid=cid, card_name=get_card_name(cid), weight=weight, pct=pct)


def normalize_pool(drop_db, duelist_id: int, pool_name: str) -> DropEdit:
    duelist = drop_db.get_duelist(duelist_id)
    if not duelist:
        return DropEdit(False)
    if duelist.normalize_pool(pool_name):
        return DropEdit(
            True, None,
            msg("drops.normalize_pool_1", name=duelist.name, pool_name=pool_name),
            msg("drops.normalize_pool_2", pool_name=pool_name, name=duelist.name))
    return DropEdit(False, Issue("drops.normalize_empty", {}))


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
    return msg("drops.undo_message", n=n)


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
        scope = msg("drops.equalize_plan_1")
    else:
        d = drop_db.get_duelist(selected_duelist_id)
        if not d:
            return None, Issue("drops.no_opponent", {})
        targets = [d]
        scope = d.name
    titles = {
        "categories": (msg("drops.equalize_plan_2"),
                       msg("drops.equalize_plan_3")),
        "tec_pow": (msg("drops.equalize_plan_4"),
                    msg("drops.equalize_plan_5")),
        "weights": (msg("drops.equalize_plan_6"),
                    msg("drops.equalize_plan_7", pool_name=pool_name)),
    }
    title, desc = titles[op]
    extra = (msg("drops.equalize_plan_8")
             if op != "weights" else "")
    text = (msg("drops.equalize_plan_9", desc=desc, scope=scope, extra=extra))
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
    what = msg("drops.apply_equalize_1") if op != "weights" else msg("drops.apply_equalize_2")
    return undo, touched, f"{plan.title}: {touched} {what} ({plan.scope})."


# ----------------------------------------------------------------------
# Asignar otra carta
# ----------------------------------------------------------------------
def resolve_card(card_text: str) -> Optional[int]:
    """Id de carta a partir de un número (1-722) o de parte del nombre; None si no hay coincidencia."""
    txt = card_text.strip()
    if txt.isdigit():
        val = int(txt)
        if 1 <= val <= 722:
            return val
    for i, name in CARD_NAMES.items():
        if txt.lower() in name.lower():
            return i
    return None


def assign_card(duelist, pool_name: str, card_text: str, weight_text: str) -> DropEdit:
    txt = card_text.strip()
    cid = resolve_card(txt)
    if not cid:
        return DropEdit(False, Issue("drops.card_not_found", {"query": txt}))
    try:
        w = max(1, min(POOL_TARGET_SUM, int(weight_text.strip())))
    except ValueError:
        return DropEdit(False, Issue("drops.weight_not_integer_simple", {}))
    duelist.set_card_weight(pool_name, cid, w)
    return DropEdit(True, None, msg("drops.assign_card", cid=cid, name=duelist.name, pool_name=pool_name, w=w),
                    card_id=cid, weight=w)


def replace_card(drop_db, duelist_id: int, pool_name: str, old_cid: int, card_text: str) -> DropEdit:
    """«Atribuir outra carta»: a carta nueva toma el peso de la actual y la actual sale del pool (la suma no cambia).
    Se rechaza si la nueva ya está en el pool o es la misma. ok=False sin error: no hay duelista (no se hace nada)."""
    d = drop_db.get_duelist(duelist_id)
    if not d:
        return DropEdit(False)
    txt = card_text.strip()
    new_cid = resolve_card(txt)
    if not new_cid:
        return DropEdit(False, Issue("drops.card_not_found", {"query": txt}))
    if new_cid == old_cid:
        return DropEdit(False, Issue("drops.replace_same_card", {}))
    if d.get_card_weight(pool_name, new_cid) > 0:
        return DropEdit(False, Issue("drops.replace_already_in_pool", {"name": get_card_name(new_cid), "pool_name": pool_name}))
    w = d.get_card_weight(pool_name, old_cid)
    if w <= 0:
        return DropEdit(False, Issue("drops.replace_no_weight", {}))
    d.set_card_weight(pool_name, old_cid, 0)
    d.set_card_weight(pool_name, new_cid, w)
    return DropEdit(True, None, msg("drops.assign_card", cid=new_cid, name=d.name, pool_name=pool_name, w=w), card_id=new_cid, weight=w)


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
        return ReverseResult([], msg("drops.reverse_search_1"))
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
    return ReverseResult(rows, msg("drops.reverse_search_2", count=len(results)))


REVERSE_POOL_MAP = {"S/A POW": "SA-POW", "B/C/D": "BCD", "S/A TEC": "SA-TEC"}


# ----------------------------------------------------------------------
# Cartas ausentes en drops
# ----------------------------------------------------------------------
def buy_status(card_db, card) -> str:
    """'Sí' | 'No (sin password)' | 'No (999.999)' | '—'. Comprable = password tecleable y costo distinto del tope."""
    if card is None or card_db.get(card.card_id) is None:
        return "—"
    if str(card.password).lower() == NO_PASSWORD:
        return msg("drops.buy_status")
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
        name = card.name if card else CARD_NAMES.get(cid, msg("cards.fallback_name", cid=cid))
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
    return MissingTable(rows, msg("drops.missing_table", count=len(missing), shown=len(rows)))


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
        return msg("drops.missing_preview_1", target=POOL_TARGET_SUM)
    if not cards or not duelists or not pools:
        return msg("drops.missing_preview_2")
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
    txt = (msg("drops.missing_preview_3", count=k, w=w, add_total=add_total, n_pools=n_pools, target=POOL_TARGET_SUM, min_factor=min_factor))
    if not_2048:
        txt += msg("drops.missing_preview_4", not_2048=not_2048)
    if overflow:
        txt += msg("drops.missing_preview_5", overflow=overflow)
    return txt


def missing_add_problem(cards, duelists, pools, w) -> Optional[Tuple[str, Issue]]:
    """('error'|'info', Issue) si falta algo para añadir; None si se puede."""
    if w is None:
        return "error", Issue("drops.missing_weight", {"max": POOL_TARGET_SUM})
    if not cards:
        return "info", Issue("drops.missing_no_cards", {})
    if not duelists:
        return "info", Issue("drops.missing_no_duelists", {})
    if not pools:
        return "info", Issue("drops.missing_no_pools", {})
    return None


def missing_add(cards, duelists, pools, w) -> Tuple[Dict, int, str]:
    """Añade las cartas escaladas. Devuelve (copia para deshacer, entradas añadidas, mensaje)."""
    undo = snapshot_pools(duelists)
    added = 0
    for d in duelists:
        for p in pools:
            added += d.add_cards_scaled(p, {c: w for c in cards})
    names = ", ".join(f"#{c:03d} {get_card_name(c)}" for c in cards[:4]) + ("…" if len(cards) > 4 else "")
    message = (msg("drops.missing_add", cards=len(cards), names=names, duelists=len(duelists), pools=len(pools), w=w, added=added))
    return undo, added, message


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
        raise ValueError(msg("drops.import_drops_from_mod"))
    mod_wa = mod_disc.extract_file(wa_k)
    mod_exe = mod_disc.extract_file(slus_k) if slus_k else None
    return drop_db.import_from_mod(mod_wa, mod_exe, include_deck=False)


# ----------------------------------------------------------------------
# Pantalla nueva (webui): datos simples
# ----------------------------------------------------------------------
def table_rows(drop_db, card_db, duelist_id: int, pool_name: str, query: str = "") -> Optional[dict]:
    """Drops activos del pool: filas {id, name, type_id, weight, pct}, suma y si es válida. None si no hay duelista."""
    tab = drops_table(drop_db, card_db, duelist_id, pool_name, query, True)
    if tab is None:
        return None
    d = drop_db.get_duelist(duelist_id)
    pool_sum = d.get_pool_sum(pool_name)
    rows = []
    for r in tab.rows:
        card = card_db.get(r.card_id)
        rows.append({"id": r.card_id, "name": r.values[1], "type_id": card.type_id if card else 0, "weight": r.weight,
                     "pct": round(r.weight / float(POOL_TARGET_SUM) * 100.0, 4)})
    return {"rows": rows, "sum": pool_sum, "target": POOL_TARGET_SUM, "ok": tab.sum_ok}


def save_summary(drop_db, duelist_id: int, pool_name: str, cid: int) -> dict:
    """Estado real tras guardar un peso: peso guardado, suma del pool y si la carta quedó fuera (peso 0)."""
    d = drop_db.get_duelist(duelist_id)
    w = d.get_card_weight(pool_name, cid) if d else 0
    s = d.get_pool_sum(pool_name) if d else 0
    return {"weight": w, "pct": round(w / float(POOL_TARGET_SUM) * 100.0, 4), "sum": s, "ok": s == POOL_TARGET_SUM, "removed": w == 0}


def reverse_hits(drop_db, query: str, limit: int = 50) -> dict:
    """Buscador inverso con datos simples: quién da la(s) carta(s) que coinciden. {total, rows:[{duelist_id, name, pool, weight}]}."""
    q = query.strip().lower()
    if not q:
        return {"total": 0, "rows": []}
    matched = []
    if q.isdigit() and 1 <= int(q) <= 722:
        matched.append(int(q))
    for cid, name in CARD_NAMES.items():
        if q in name.lower() and cid not in matched:
            matched.append(cid)
        if len(matched) >= 15:
            break
    hits = []
    for cid in matched:
        hits.extend(drop_db.search_card_drops(cid))
    hits.sort(key=lambda x: x["percentage"], reverse=True)
    rows = [{"duelist_id": h["duelist_id"], "name": h["duelist_name"], "pool": h["pool_name"], "weight": h["weight"],
             "card_id": h["card_id"], "card_name": h["card_name"]} for h in hits[:limit]]
    return {"total": len(hits), "rows": rows}


# ----------------------------------------------------------------------
# Tabla unificada: todos los drops del duelista (unión de los 3 pools), una fila por carta
# ----------------------------------------------------------------------
def union_table(drop_db, card_db, duelist_id: int, query: str = "") -> Optional[dict]:
    """Una fila por carta con peso > 0 en ALGÚN pool: {id, name, type_id, weights:{pool: peso}} (0 = no está en el pool).
    Incluye la suma de cada pool y si cierra en 2048. None si no hay duelista."""
    d = drop_db.get_duelist(duelist_id)
    if d is None:
        return None
    q = query.strip().lower()
    rows = []
    for cid in range(1, 723):
        weights = {p: d.get_card_weight(p, cid) for p in POOL_NAMES}
        if not any(weights.values()):
            continue
        card = card_db.get(cid)
        name = card.name if card else CARD_NAMES.get(cid, f"Card #{cid}")
        if q and q not in name.lower() and q not in str(cid):
            continue
        rows.append({"id": cid, "name": name, "type_id": card.type_id if card else 0, "weights": weights})
    sums = {p: d.get_pool_sum(p) for p in POOL_NAMES}
    return {"pools": list(POOL_NAMES), "rows": rows, "sums": sums, "target": POOL_TARGET_SUM,
            "ok": {p: sums[p] == POOL_TARGET_SUM for p in POOL_NAMES}, "all_ok": all(v == POOL_TARGET_SUM for v in sums.values())}


def save_cells(drop_db, duelist_id: int, edits: Sequence[dict]) -> DropEdit:
    """Aplica varias celdas {pool, id, weight} de una vez (todo o nada). Peso vacío o 0 = sale del pool.
    Mismo recorte 0..2048 y misma validación de enteros que save_weight."""
    duelist = drop_db.get_duelist(duelist_id)
    if not duelist:
        return DropEdit(False)
    parsed = []
    for e in edits:
        pool, cid = e.get("pool"), int(e.get("id", 0))
        if pool not in POOL_NAMES or not 1 <= cid <= 722:
            return DropEdit(False, Issue("drops.cell_invalid", {}))
        text = str(e.get("weight", "")).strip()
        if text == "":
            text = "0"
        try:
            w = max(0, min(POOL_TARGET_SUM, int(text)))
        except ValueError:
            return DropEdit(False, Issue("drops.weight_not_integer", {"max": POOL_TARGET_SUM}))
        parsed.append((pool, cid, w))
    changed = 0
    for pool, cid, w in parsed:
        if duelist.get_card_weight(pool, cid) != w:
            duelist.set_card_weight(pool, cid, w)
            changed += 1
    return DropEdit(True, None, msg("drops.save_cells", name=duelist.name, n=changed), count=changed, duelist_name=duelist.name)


# ----------------------------------------------------------------------
# Igualar los drops al mazo del oponente (reemplaza el contenido de las categorías elegidas)
# ----------------------------------------------------------------------
def align_deck_info(drop_db, duelist_id: int, all_duelists: bool, pools: Sequence[str]) -> dict:
    """Vista previa: cartas distintas del mazo, peso resultante y suma antes/después del duelista seleccionado.
    `empty` lista los duelistas del alcance con el mazo vacío (la acción se rechaza mientras haya alguno)."""
    pools = [p for p in POOL_NAMES if p in (pools or [])]
    d = drop_db.get_duelist(duelist_id)
    targets = list(drop_db.duelists) if all_duelists else ([d] if d else [])
    if not targets:
        return {"ok": False, "error": Issue("drops.no_opponent", {}).text}
    if not pools:
        return {"ok": False, "error": Issue("drops.align_no_pool", {}).text}
    counts = [len(t.deck_card_ids()) for t in targets]
    empty = [t.name for t in targets if not t.deck_card_ids()]
    out = {"ok": True, "error": "", "targets": len(targets), "pools": pools, "min_n": min(counts), "max_n": max(counts), "empty": empty}
    if d is not None:
        n = len(d.deck_card_ids())
        base, rem = divmod(POOL_TARGET_SUM, n) if n else (0, 0)
        out["selected"] = {"name": d.name, "n": n, "base": base, "remainder": rem,
                           "before": {p: d.get_pool_sum(p) for p in pools}, "after": {p: (POOL_TARGET_SUM if n else d.get_pool_sum(p)) for p in pools}}
    return out


def apply_align_deck(drop_db, duelist_id: int, all_duelists: bool, pools: Sequence[str]) -> Tuple[Optional[Dict], int, Optional[Issue], str]:
    """Reemplaza las categorías elegidas por el mazo de cada duelista. Devuelve (copia para deshacer, nº de pools reescritos,
    error o None, mensaje). Si algún duelista del alcance tiene el mazo vacío no se cambia nada."""
    pools = [p for p in POOL_NAMES if p in (pools or [])]
    d = drop_db.get_duelist(duelist_id)
    targets = list(drop_db.duelists) if all_duelists else ([d] if d else [])
    if not targets:
        return None, 0, Issue("drops.no_opponent", {}), ""
    if not pools:
        return None, 0, Issue("drops.align_no_pool", {}), ""
    empty = [t.name for t in targets if not t.deck_card_ids()]
    if empty:
        return None, 0, Issue("drops.align_empty_deck", {"names": ", ".join(empty)}), ""
    undo = snapshot_pools(targets)
    touched = sum(1 for t in targets for p in pools if t.align_pool_to_deck(p))
    scope = msg("drops.equalize_plan_1") if all_duelists else targets[0].name
    return undo, touched, None, msg("drops.align_done", scope=scope, pools=", ".join(pools), touched=touched)


# ----------------------------------------------------------------------
# Pantalla «Ausentes» (webui): lista de cartas sin drop y asignación carta a carta (pool(s) de destino + peso)
# ----------------------------------------------------------------------
MISSING_DEFAULT_WEIGHT = 16


def missing_list(drop_db, card_db, fusion_db, query: str = "", type_id: int = -1, buy: str = "all") -> dict:
    """Cartas sin drop en ningún pool de ningún duelista: filas {id, name, type_id, atk, def, cost, buyable, fusion}.
    Filtros: texto (nombre o ID), tipo (type_id, -1 = todos) y compra ('all' | 'yes' | 'no'). Devuelve también el total sin filtrar."""
    missing = drop_db.cards_without_drop()
    q = query.strip().lower()
    results = set(fusion_db.fusions.values()) if fusion_db is not None and fusion_db.fusions else set()
    rows = []
    for cid in missing:
        card = card_db.get(cid)
        name = card.name if card else CARD_NAMES.get(cid, f"Card #{cid}")
        if q and q not in name.lower() and q not in str(cid):
            continue
        if type_id >= 0 and (card.type_id if card else -2) != type_id:
            continue
        can_buy = buy_status(card_db, card) == "Sí"
        if (buy == "yes" and not can_buy) or (buy == "no" and can_buy):
            continue
        rows.append({"id": cid, "name": name, "type_id": card.type_id if card else 0, "atk": card.atk if card else 0,
                     "def": card.def_ if card else 0, "cost": card.star_cost if card else 0, "buyable": can_buy,
                     "fusion": (cid in results) if results else None})
    types = sorted({(card_db.get(c).type_id if card_db.get(c) else 0) for c in missing})
    return {"rows": rows, "total": len(missing), "shown": len(rows), "types": types, "default_weight": MISSING_DEFAULT_WEIGHT}


def parse_assignments(items) -> Tuple[Optional[Dict[str, Dict[int, int]]], Optional[Issue]]:
    """[{id, pools:[...], weight}] -> {pool: {card: peso}}. Error si el peso no es entero 1..2048 o no hay nada que añadir."""
    per_pool: Dict[str, Dict[int, int]] = {p: {} for p in POOL_NAMES}
    for it in items or []:
        pools = [p for p in POOL_NAMES if p in (it.get("pools") or [])]
        if not pools:
            continue
        cid = int(it.get("id", 0))
        w = parse_missing_weight(str(it.get("weight", "")))
        if w is None:
            return None, Issue("drops.missing_weight", {"max": POOL_TARGET_SUM})
        if not 1 <= cid <= 722:
            return None, Issue("drops.cell_invalid", {})
        for p in pools:
            per_pool[p][cid] = w
    if not any(per_pool.values()):
        return None, Issue("drops.missing_no_assign", {})
    return per_pool, None


def _simulate(duelist, per_pool):
    import copy
    clone = copy.deepcopy(duelist)
    added = {p: clone.add_cards_scaled(p, dict(cards)) for p, cards in per_pool.items() if cards}
    return clone, added


def missing_plan(drop_db, duelist_id: int, all_duelists: bool, items) -> dict:
    """Vista previa sin tocar nada: por pool, cartas elegidas y suma antes -> después del duelista seleccionado;
    con «todos» cuenta además en cuántos pools la petición no cabe (se recorta)."""
    per_pool, err = parse_assignments(items)
    if err:
        return {"ok": False, "error": err.text}
    d = drop_db.get_duelist(duelist_id)
    targets = list(drop_db.duelists) if all_duelists else ([d] if d else [])
    if not targets:
        return {"ok": False, "error": Issue("drops.no_opponent", {}).text}
    pools = {}
    for p, cards in per_pool.items():
        if not cards:
            continue
        info = {"cards": len(cards)}
        if d is not None:
            clone, _ = _simulate(d, {p: cards})
            info.update({"before": d.get_pool_sum(p), "after": clone.get_pool_sum(p), "added": len([c for c in cards if d.pools[p][c - 1] == 0])})
        pools[p] = info
    clipped = bad_before = 0
    for t in targets:
        for p, cards in per_pool.items():
            if not cards:
                continue
            if t.get_pool_sum(p) != POOL_TARGET_SUM:
                bad_before += 1
            clone, added = _simulate(t, {p: cards})
            want = len([c for c in cards if t.pools[p][c - 1] == 0])
            if added[p] < want:
                clipped += 1
    return {"ok": True, "error": "", "targets": len(targets), "pools": pools, "clipped": clipped, "bad_before": bad_before,
            "all_ok": all(v.get("after", POOL_TARGET_SUM) == POOL_TARGET_SUM for v in pools.values())}


def apply_missing_assignments(drop_db, duelist_id: int, all_duelists: bool, items) -> Tuple[Optional[Dict], int, Optional[Issue], str]:
    """Aplica la asignación carta a carta (cada carta a sus pools con su peso; el resto del pool se reduce en proporción para
    cerrar en 2048). Devuelve (copia para deshacer, entradas añadidas, error o None, mensaje)."""
    per_pool, err = parse_assignments(items)
    if err:
        return None, 0, err, ""
    d = drop_db.get_duelist(duelist_id)
    targets = list(drop_db.duelists) if all_duelists else ([d] if d else [])
    if not targets:
        return None, 0, Issue("drops.no_opponent", {}), ""
    undo = snapshot_pools(targets)
    added = 0
    for t in targets:
        for p, cards in per_pool.items():
            if cards:
                added += t.add_cards_scaled(p, dict(cards))
    scope = msg("drops.equalize_plan_1") if all_duelists else targets[0].name
    ncards = len({c for cards in per_pool.values() for c in cards})
    pools = ", ".join(p for p in POOL_NAMES if per_pool[p])
    return undo, added, None, msg("drops.missing_assign_done", cards=ncards, pools=pools, scope=scope, added=added)
