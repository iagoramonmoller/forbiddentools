"""
Restaurar valores originales.

Toma como fuente el snapshot de la ISO ORIGINAL cargada en la suite
(`changelog.snapshot_from_iso`) y copia sus valores de vuelta a las bases de datos
en memoria, por pestaña y con dos granularidades: elementos seleccionados o pestaña
completa. Python puro (sin Tkinter) para poder probarse en modo headless.

Alcances (scope):
  cards      cartas (nombre, ATK/DEF, tipo, Guardian Stars, password, costo, descripción)
  fusions    tabla de fusiones
  opponents  mazo del duelista (pool "Deck")
  drops      pools de drops SA-POW / BCD / SA-TEC (NO toca el pool Deck)
  starter    pools del mazo inicial

Esta lógica nunca escribe en el disco ni en la ISO: solo modifica las bases en memoria.
El deshacer usa una foto previa del alcance completo (`capture_state`).
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from core.changelog import take_snapshot
from core.drops import POOL_NAMES

SCOPES = ("cards", "fusions", "opponents", "drops", "starter")

SCOPE_LABELS = {
    "cards": "Cartas",
    "fusions": "Fusiones",
    "opponents": "Oponentes",
    "drops": "Drops",
    "starter": "Mazo inicial",
}


@dataclass
class RestoreResult:
    scope: str
    changed: int = 0                 # elementos que realmente cambiaron
    examined: int = 0                # elementos revisados
    details: List[str] = field(default_factory=list)
    failed: List[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return SCOPE_LABELS.get(self.scope, self.scope)

    def summary(self) -> str:
        s = f"{self.label}: {self.changed} elemento(s) restaurado(s) de {self.examined} revisado(s)"
        if self.failed:
            s += f"; {len(self.failed)} no se pudieron restaurar"
        return s


class Dbs:
    """Agrupa las bases de datos en memoria sobre las que se restaura."""

    def __init__(self, card_db=None, fusion_db=None, deck_db=None, drop_db=None, starter_db=None):
        self.card_db = card_db
        self.fusion_db = fusion_db
        self.deck_db = deck_db
        self.drop_db = drop_db
        self.starter_db = starter_db


# ----------------------------------------------------------------------
# Estado completo (para deshacer y para guardar la tabla cruda de fusiones)
# ----------------------------------------------------------------------

def capture_state(dbs: Dbs) -> Dict[str, Any]:
    """Foto completa del estado editable (lógica + tabla cruda de fusiones + slots de starter)."""
    snap = take_snapshot(card_db=dbs.card_db, fusion_db=dbs.fusion_db, deck_db=dbs.deck_db,
                         drop_db=dbs.drop_db, starter_deck_db=dbs.starter_db)
    raw: Dict[str, Any] = {}
    if dbs.fusion_db is not None:
        raw["fusion_table"] = bytes(dbs.fusion_db.raw_table)
    if dbs.starter_db is not None:
        raw["starter_slots"] = list(dbs.starter_db.slots)
    snap["_raw"] = raw
    return snap


def has_original_for(snap: Optional[Dict[str, Any]], scope: str) -> bool:
    if not snap:
        return False
    key = {"cards": "cards", "fusions": "fusions", "opponents": "deck_pools",
           "drops": "drops", "starter": "starter"}[scope]
    return bool(snap.get(key))


# ----------------------------------------------------------------------
# Cartas
# ----------------------------------------------------------------------

_CARD_FIELDS = (("name", "name"), ("atk", "atk"), ("def", "def_"), ("type_id", "type_id"),
                ("gs1", "gs1"), ("gs2", "gs2"), ("password", "password"),
                ("star_cost", "star_cost"), ("description", "description"))


def restore_cards(card_db, snap: Dict[str, Any], ids: Optional[Iterable[int]] = None) -> RestoreResult:
    res = RestoreResult("cards")
    orig = snap.get("cards", {})
    targets = sorted(orig) if ids is None else [i for i in ids if i in orig]
    for cid in targets:
        card = card_db.cards.get(cid)
        if card is None:
            res.failed.append(f"carta {cid} no existe en la base actual")
            continue
        res.examined += 1
        o = orig[cid]
        changed_fields = []
        for skey, attr in _CARD_FIELDS:
            if getattr(card, attr) != o[skey]:
                setattr(card, attr, o[skey])
                changed_fields.append(skey)
        if changed_fields:
            res.changed += 1
            res.details.append(f"#{cid:03d} {o['name']}: {', '.join(changed_fields)}")
    return res


# ----------------------------------------------------------------------
# Fusiones
# ----------------------------------------------------------------------

def restore_fusions(fusion_db, snap: Dict[str, Any],
                    pairs: Optional[Iterable[Tuple[int, int]]] = None) -> RestoreResult:
    """pairs=None -> pestaña completa (usa la tabla cruda original si existe)."""
    res = RestoreResult("fusions")
    orig: Dict[Tuple[int, int], int] = snap.get("fusions", {})
    raw = (snap.get("_raw") or {}).get("fusion_table")

    if pairs is None:
        before = dict(fusion_db.fusions)
        if raw is not None:
            fusion_db.raw_table = bytearray(raw)
            fusion_db._parse_fusions()
        else:
            for k in sorted(set(before) | set(orig)):
                _restore_one_fusion(fusion_db, k, orig, res, count=False)
        after = fusion_db.fusions
        keys = set(before) | set(after) | set(orig)
        res.examined = len(keys)
        for k in sorted(keys):
            if before.get(k) != after.get(k):
                res.changed += 1
                if len(res.details) < 200:
                    res.details.append(f"{k[0]}+{k[1]}: {before.get(k)} -> {after.get(k)}")
        return res

    for k in sorted({(min(a, b), max(a, b)) for a, b in pairs}):
        res.examined += 1
        _restore_one_fusion(fusion_db, k, orig, res, count=True)
    return res


def _restore_one_fusion(fdb, key, orig, res: RestoreResult, count: bool) -> None:
    a, b = key
    target = orig.get(key)
    cur = fdb.fusions.get(key)
    if target == cur:
        return
    if target is None:
        ok = fdb.delete_fusion(a, b)
    elif cur is None:
        ok = fdb.add_fusion(a, b, target)
    else:
        ok = fdb.modify_fusion(a, b, target) is not None
    if ok is False:
        res.failed.append(f"{a}+{b}: no se pudo restaurar (¿sin espacio en la tabla?)")
    elif count:
        res.changed += 1
        res.details.append(f"{a}+{b}: {cur} -> {target}")


# ----------------------------------------------------------------------
# Oponentes (pool Deck)
# ----------------------------------------------------------------------

def restore_opponents(deck_db, drop_db, snap: Dict[str, Any],
                      duelist_ids: Optional[Iterable[int]] = None,
                      deck_pool: bool = True) -> RestoreResult:
    res = RestoreResult("opponents")
    o_pools = snap.get("deck_pools", {})
    ids = sorted(set(o_pools)) if duelist_ids is None else sorted(set(duelist_ids))
    for did in ids:
        parts = []
        touched = False
        if deck_pool and did in o_pools and drop_db is not None:
            d = drop_db.get_duelist(did)
            if d is not None:
                touched = True
                if list(d.deck_pool) != list(o_pools[did]["weights"]):
                    d.deck_pool[:] = list(o_pools[did]["weights"])
                    parts.append("mazo (pool Deck)")
        if not touched:
            res.failed.append(f"duelista {did} no está en la base actual")
            continue
        res.examined += 1
        if parts:
            res.changed += 1
            name = (o_pools.get(did) or {}).get("name", f"Duelista {did}")
            res.details.append(f"{name}: {', '.join(parts)}")
    return res


# ----------------------------------------------------------------------
# Drops (3 pools; el pool Deck pertenece a Oponentes)
# ----------------------------------------------------------------------

def restore_drops(drop_db, snap: Dict[str, Any], duelist_ids: Optional[Iterable[int]] = None,
                  pools: Optional[Sequence[str]] = None) -> RestoreResult:
    res = RestoreResult("drops")
    orig = snap.get("drops", {})
    pool_names = [p for p in (pools or POOL_NAMES) if p in POOL_NAMES]
    ids = sorted(orig) if duelist_ids is None else [i for i in sorted(set(duelist_ids)) if i in orig]
    for did in ids:
        d = drop_db.get_duelist(did)
        if d is None:
            res.failed.append(f"duelista {did} no está en la base actual")
            continue
        res.examined += 1
        changed = []
        for p in pool_names:
            ow = orig[did]["pools"].get(p)
            cur = d.pools.get(p)
            if ow is not None and cur is not None and list(cur) != list(ow):
                cur[:] = list(ow)
                changed.append(p)
        if changed:
            res.changed += 1
            res.details.append(f"{orig[did].get('name', did)}: {', '.join(changed)}")
    return res


# ----------------------------------------------------------------------
# Mazo inicial
# ----------------------------------------------------------------------

def restore_starter(starter_db, snap: Dict[str, Any],
                    pool_indexes: Optional[Iterable[int]] = None) -> RestoreResult:
    res = RestoreResult("starter")
    orig = snap.get("starter", {})
    ids = sorted(orig) if pool_indexes is None else [i for i in sorted(set(pool_indexes)) if i in orig]
    for p in starter_db.pools:
        if p.index not in ids:
            continue
        res.examined += 1
        o = orig[p.index]
        if list(p.weights) != list(o["weights"]) or p.draws != o["draws"]:
            p.weights = list(o["weights"])
            p.draws = o["draws"]
            res.changed += 1
            res.details.append(f"Pool {p.index} ({o.get('name', '')})")
    if res.changed:
        raw_slots = (snap.get("_raw") or {}).get("starter_slots")
        if pool_indexes is None and raw_slots is not None:
            starter_db.slots = list(raw_slots)       # pestaña completa: tabla de 1024 idéntica a la original
        else:
            starter_db._sync_slots_from_pools()
    return res


# ----------------------------------------------------------------------
# Deshacer
# ----------------------------------------------------------------------

def apply_state(dbs: Dbs, state: Dict[str, Any], scopes: Iterable[str]) -> List[RestoreResult]:
    """Reaplica una foto de `capture_state` (alcance completo) — se usa para deshacer."""
    out = []
    for sc in scopes:
        if sc == "cards" and dbs.card_db is not None:
            out.append(restore_cards(dbs.card_db, state))
        elif sc == "fusions" and dbs.fusion_db is not None:
            out.append(restore_fusions(dbs.fusion_db, state))
        elif sc == "opponents":
            out.append(restore_opponents(dbs.deck_db, dbs.drop_db, state))
        elif sc == "drops" and dbs.drop_db is not None:
            out.append(restore_drops(dbs.drop_db, state))
        elif sc == "starter" and dbs.starter_db is not None:
            out.append(restore_starter(dbs.starter_db, state))
            slots = (state.get("_raw") or {}).get("starter_slots")
            if slots is not None:
                dbs.starter_db.slots = list(slots)
    return out


def describe(result: RestoreResult, limit: int = 12) -> str:
    lines = [result.summary()]
    lines += [f"  • {d}" for d in result.details[:limit]]
    if len(result.details) > limit:
        lines.append(f"  … y {len(result.details) - limit} más")
    lines += [f"  ✗ {f}" for f in result.failed[:5]]
    return "\n".join(lines)
