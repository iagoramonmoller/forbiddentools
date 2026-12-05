"""Servicio de oponentes (sin Tkinter): pool Deck del duelista, «Fusiones del CPU» e importación de mazos de un mod."""
from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple

from core.card_data import get_card_name
from core.cdrom import PS1DiscImage
from core.drops import DECK_POOL_NAME, POOL_TARGET_SUM
from services.cards import Issue, card_display_name
from services.i18n import msg

FUSION_ROWS_SHOWN = 250
FILTER_BOTH = "Ambos materiales en Mazo (Invocables)"


# ----------------------------------------------------------------------
# Vista del pool Deck
# ----------------------------------------------------------------------
@dataclass
class PoolRow:
    card_id: int
    name: str
    weight: int
    pct: float

    def values(self):
        return (f"#{self.card_id:03d}", self.name, f"{self.weight} / {POOL_TARGET_SUM}", f"{self.pct:.2f} %")


@dataclass
class PoolView:
    rows: List[PoolRow]
    pool_sum: int
    sum_text: str
    note: str


def pool_view(drop_db, duelist_id: int, query: str) -> Optional[PoolView]:
    """Filas (filtradas por texto) del pool Deck. None si el duelista no existe."""
    duelist_drops = drop_db.get_duelist(duelist_id)
    if not duelist_drops:
        return None
    query = query.strip().lower()
    active = duelist_drops.get_active_drops(DECK_POOL_NAME)
    pool_sum = duelist_drops.get_pool_sum(DECK_POOL_NAME)
    rows = [PoolRow(cid, name, weight, pct) for cid, name, weight, pct in active
            if not (query and (query not in name.lower() and query not in str(cid)))]
    note = msg("opponents.pool_view_1", count=len(active), name=duelist_drops.name)
    if not getattr(drop_db, "layout_verified", True):
        note += msg("opponents.pool_view_2")
    return PoolView(rows, pool_sum, msg("opponents.pool_view_3", pool_sum=pool_sum, target=POOL_TARGET_SUM), note)


def top_deck_card(drop_db, duelist_id: int) -> Optional[int]:
    dd = drop_db.get_duelist(duelist_id)
    if dd is None:
        return None
    top = dd.get_active_drops(DECK_POOL_NAME)
    return top[0][0] if top else None


# ----------------------------------------------------------------------
# Edición del pool Deck
# ----------------------------------------------------------------------
def parse_pool_card_id(text: str) -> Tuple[Optional[int], Optional[Issue]]:
    try:
        cid = int(text.strip())
    except ValueError:
        return None, Issue("opp.card_id_not_number", {})
    if not (1 <= cid <= 722):
        return None, Issue("opp.card_id_range", {})
    return cid, None


@dataclass
class PoolEdit:
    ok: bool
    error: Optional[Issue] = None
    message: str = ""


def set_pool_weight(duelist, cid: int, weight_text: str) -> PoolEdit:
    try:
        w = max(0, min(POOL_TARGET_SUM, int(weight_text.strip())))
    except ValueError:
        return PoolEdit(False, Issue("opp.weight_invalid", {"max": POOL_TARGET_SUM}))
    duelist.set_card_weight(DECK_POOL_NAME, cid, w)
    return PoolEdit(True, None, msg("opponents.set_pool_weight", name=duelist.name, cid=cid, card_name=get_card_name(cid), w=w, pool_sum=duelist.get_pool_sum(DECK_POOL_NAME)))


def remove_from_pool(duelist, cid: int) -> PoolEdit:
    duelist.set_card_weight(DECK_POOL_NAME, cid, 0)
    return PoolEdit(True, None, msg("opponents.remove_from_pool", name=duelist.name, cid=cid, card_name=get_card_name(cid), pool_sum=duelist.get_pool_sum(DECK_POOL_NAME)))


def normalize_pool(duelist) -> PoolEdit:
    if duelist.normalize_pool(DECK_POOL_NAME):
        return PoolEdit(True, None, msg("opponents.normalize_pool", name=duelist.name))
    return PoolEdit(False, Issue("opp.pool_empty", {}))


# ----------------------------------------------------------------------
# «Fusiones del CPU»
# ----------------------------------------------------------------------
@dataclass
class CpuFusionRow:
    iid: int      # índice en la lista ordenada (antes de aplicar la búsqueda de texto)
    a: int
    b: int
    result: int
    atk: int
    name_a: str
    name_b: str
    name_r: str

    def values(self):
        return (f"#{self.a:03d} {self.name_a}", f"#{self.b:03d} {self.name_b}", "➔",
                f"#{self.result:03d} {self.name_r}", f"{self.atk}")


@dataclass
class CpuFusionView:
    rows: List[CpuFusionRow]
    count: int
    count_text: str


def cpu_fusions(fusion_db, card_db, drop_db, duelist_id: int, mode: str = FILTER_BOTH, query: str = "") -> CpuFusionView:
    """Fusiones que puede hacer el oponente. El mazo real es el pool Deck (los drops no influyen)."""
    duelist_drops = drop_db.get_duelist(duelist_id)
    deck_cids = set()
    if duelist_drops:
        deck_cids = {cid for cid, _, _, _ in duelist_drops.get_active_drops(DECK_POOL_NAME)}
    pool_cids = set(deck_cids)
    query = query.strip().lower()

    found = []
    for (ca, cb), cc in fusion_db.fusions.items():
        if mode.startswith("Ambos"):
            if ca not in deck_cids or cb not in deck_cids:
                continue
        elif mode.startswith("Monstruos Fuertes"):
            if ca not in pool_cids and cb not in pool_cids:
                continue
            res_card = card_db.get(cc)
            if not res_card or res_card.atk < 1800:
                continue
        else:
            if ca not in pool_cids and cb not in pool_cids:
                continue
        res_card = card_db.get(cc)
        found.append((ca, cb, cc, res_card.atk if res_card else 0))
    found.sort(key=lambda x: x[3], reverse=True)

    rows: List[CpuFusionRow] = []
    count = 0
    for idx, (ca, cb, cc, atk) in enumerate(found):
        name_a, name_b, name_c = (card_display_name(card_db, x) for x in (ca, cb, cc))
        if query:
            if not (query in name_a.lower() or query in name_b.lower() or query in name_c.lower() or
                    query in str(ca) or query in str(cb) or query in str(cc)):
                continue
        count += 1
        if count <= FUSION_ROWS_SHOWN:
            rows.append(CpuFusionRow(idx, ca, cb, cc, atk, name_a, name_b, name_c))
    return CpuFusionView(rows, count, msg("opponents.cpu_fusions", count=count, shown=min(count, FUSION_ROWS_SHOWN)))


# ----------------------------------------------------------------------
# Importar mazos (pool Deck) de un mod
# ----------------------------------------------------------------------
def import_decks_from_mod(drop_db, path: str) -> int:
    """Importa el pool Deck de los 39 duelistas desde un mod. Devuelve cuántos mazos se importaron."""
    mod_disc = PS1DiscImage(path)
    slus_key = None
    wa_key = None
    for k in mod_disc.file_table:
        if "SLUS_" in k.upper() or "SLES_" in k.upper() or "SLPM_" in k.upper():
            slus_key = k
        elif "WA_MRG.MRG" in k.upper():
            wa_key = k
    if not slus_key or not wa_key:
        raise ValueError(msg("opponents.import_decks_from_mod"))
    mod_exe = mod_disc.extract_file(slus_key)
    mod_wa = mod_disc.extract_file(wa_key)
    return drop_db.import_deck_from_mod(mod_wa, mod_exe)


# ----------------------------------------------------------------------
# Pantalla nueva (webui): lista de duelistas, añadir carta al pool y filas con datos simples
# ----------------------------------------------------------------------
def duelist_rows(drop_db, query: str = "") -> List[dict]:
    """Duelistas (filtrados por nombre o número) con la suma de su pool Deck; ``ok`` = suma exacta de 2048."""
    q = query.strip().lower()
    out = []
    for d in drop_db.duelists:
        if q and q not in d.name.lower() and q not in str(d.duelist_id) and q not in f"{d.duelist_id:02d}":
            continue
        s = d.get_pool_sum(DECK_POOL_NAME)
        out.append({"id": d.duelist_id, "name": d.name, "sum": s, "ok": s == POOL_TARGET_SUM})
    return out


def pool_rows(drop_db, card_db, duelist_id: int, query: str = "") -> Optional[dict]:
    """Pool Deck con datos simples: filas {id, name, type_id, weight, pct}, suma y si es válida. None si no hay duelista."""
    view = pool_view(drop_db, duelist_id, query)
    if view is None:
        return None
    rows = []
    for r in view.rows:
        card = card_db.get(r.card_id)
        rows.append({"id": r.card_id, "name": r.name, "type_id": card.type_id if card else 0, "weight": r.weight, "pct": round(r.pct, 4)})
    return {"rows": rows, "sum": view.pool_sum, "target": POOL_TARGET_SUM, "ok": view.pool_sum == POOL_TARGET_SUM}


def add_to_pool(duelist, card_text: str, weight_text: str) -> PoolEdit:
    """Añade una carta al pool Deck con peso 1..2048 (peso 0 sería quitarla)."""
    cid, err = parse_pool_card_id(card_text)
    if err:
        return PoolEdit(False, err)
    try:
        w = int(weight_text.strip())
    except ValueError:
        return PoolEdit(False, Issue("opp.weight_invalid", {"max": POOL_TARGET_SUM}))
    if w < 1:
        return PoolEdit(False, Issue("opp.weight_invalid", {"max": POOL_TARGET_SUM}))
    return set_pool_weight(duelist, cid, str(w))


def import_log_line(count: int, path: str) -> str:
    import os
    return msg("ui.opponents.log_import", n=count, file=os.path.basename(path))
