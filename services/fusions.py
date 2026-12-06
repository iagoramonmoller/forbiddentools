"""Servicio de fusiones (sin Tkinter): listar/filtrar, crear, cambiar resultado y borrar.

Devuelve filas y resultados simples; los errores llevan código + parámetros + texto español ya renderizado.
"""
from dataclasses import dataclass
from typing import List, Optional, Tuple

from services.cards import Issue, card_display_name, resolve_card_input
from services.i18n import msg

INITIAL_ROWS_LIMIT = 2000   # la tabla inicial muestra hasta 2001 filas (corta al pasar de 2000)
FILTER_ROWS_LIMIT = 500


@dataclass
class FusionRow:
    a: int
    b: int
    result: int
    name_a: str
    name_b: str
    name_r: str

    def values(self) -> Tuple[str, str, str, str]:
        return (f"#{self.a:03d} {self.name_a}", f"#{self.b:03d} {self.name_b}", "➔", f"#{self.result:03d} {self.name_r}")


def _row(card_db, a, b, r) -> FusionRow:
    return FusionRow(a, b, r, card_display_name(card_db, a), card_display_name(card_db, b), card_display_name(card_db, r))


def initial_rows(fusion_db, card_db) -> List[FusionRow]:
    rows = []
    count = 0
    for (a, b), r in fusion_db.fusions.items():
        if count > INITIAL_ROWS_LIMIT:
            break
        rows.append(_row(card_db, a, b, r))
        count += 1
    return rows


def filter_rows(fusion_db, card_db, query: str) -> List[FusionRow]:
    query = query.strip().lower()
    rows = []
    for (a, b), r in fusion_db.fusions.items():
        row = _row(card_db, a, b, r)
        full_line = f"{row.name_a} {row.name_b} {row.name_r} {a} {b} {r}".lower()
        if query and query not in full_line:
            continue
        rows.append(row)
        if len(rows) >= FILTER_ROWS_LIMIT:
            break
    return rows


@dataclass
class FusionChange:
    ok: bool
    error: Optional[Issue] = None
    row: Optional[FusionRow] = None
    status_message: str = ""     # texto de estado/registro
    dialog_text: str = ""        # texto del cuadro de confirmación


def create_fusion(fusion_db, card_db, text_a: str, text_b: str, text_res: str) -> FusionChange:
    cid_a = resolve_card_input(card_db, text_a)
    cid_b = resolve_card_input(card_db, text_b)
    cid_res = resolve_card_input(card_db, text_res)
    if not cid_a:
        return FusionChange(False, Issue("fusion.material_a_invalid", {}))
    if not cid_b:
        return FusionChange(False, Issue("fusion.material_b_invalid", {}))
    if not cid_res:
        return FusionChange(False, Issue("fusion.result_invalid", {}))
    if not fusion_db.add_fusion(cid_a, cid_b, cid_res):
        return FusionChange(False, Issue("fusion.add_failed", {}))
    row = _row(card_db, cid_a, cid_b, cid_res)
    return FusionChange(
        True, None, row,
        msg("fusions.create_fusion_1", cid_a=cid_a, cid_b=cid_b, cid_res=cid_res, name_r=row.name_r),
        msg("fusions.create_fusion_2", name_a=row.name_a, name_b=row.name_b, name_r=row.name_r))


def change_result(fusion_db, card_db, cid_a: int, cid_b: int, text_res: str) -> FusionChange:
    new_cid = resolve_card_input(card_db, text_res)
    if not new_cid:
        return FusionChange(False, Issue("fusion.result_not_valid", {}))
    fusion_db.modify_fusion(cid_a, cid_b, new_cid)
    row = _row(card_db, cid_a, cid_b, new_cid)
    return FusionChange(
        True, None, row,
        msg("fusions.change_result_1", cid_a=cid_a, cid_b=cid_b, new_cid=new_cid, name_r=row.name_r),
        msg("fusions.change_result_2", name_a=row.name_a, name_b=row.name_b, name_r=row.name_r))


def delete_fusion(fusion_db, card_db, cid_a: int, cid_b: int) -> FusionChange:
    name_a, name_b = card_display_name(card_db, cid_a), card_display_name(card_db, cid_b)
    if not fusion_db.delete_fusion(cid_a, cid_b):
        return FusionChange(False)
    return FusionChange(True, None, None, msg("fusions.delete_fusion", cid_a=cid_a, name_a=name_a, cid_b=cid_b, name_b=name_b))


def delete_confirm_text(card_db, cid_a: int, cid_b: int) -> str:
    return (msg("fusions.delete_confirm_text", cid_a=cid_a, name_a=card_display_name(card_db, cid_a), cid_b=cid_b, name_b=card_display_name(card_db, cid_b)))


# ----------------------------------------------------------------------
# Pantalla Fusiones de la nueva interfaz: «Por par» y «Por resultado» (datos simples, sin widgets)
# ----------------------------------------------------------------------
import struct  # noqa: E402

from core.fusions import TOTAL_CARDS  # noqa: E402

PAGE_LIMIT = 200


def _list_halves(raw, ptr):
    """(cuenta declarada, [(partner, resultado), ...] de TODAS las mitades de la lista, incluida la extra si la cuenta es impar)."""
    pos = ptr
    t0 = raw[pos]
    pos += 1
    if t0 == 0:
        if pos >= len(raw):
            return 0, []
        count = 511 - raw[pos]
        pos += 1
    else:
        count = t0
    halves, left = [], count
    while left > 0 and pos + 5 <= len(raw):
        b0, b1, b2, b3, b4 = raw[pos:pos + 5]
        pos += 5
        halves.append((((b0 & 3) << 8) | b1, (((b0 >> 2) & 3) << 8) | b2))
        halves.append(((((b0 >> 4) & 3) << 8) | b3, (((b0 >> 6) & 3) << 8) | b4))
        left -= 2
    return count, halves


def phantom_pairs(fusion_db) -> set:
    """Pares «fantasma»: viven solo en la mitad extra de una lista de cuenta impar (el juego la compara igual).
    No tienen una entrada declarada en la lista de su carta; hay 15 en la ISO Vanilla."""
    raw, found = fusion_db.raw_table, set()
    for host in range(1, TOTAL_CARDS + 1):
        if host * 2 + 2 > len(raw):
            break
        ptr = struct.unpack_from("<H", raw, host * 2)[0]
        if ptr == 0 or ptr >= len(raw):
            continue
        count, halves = _list_halves(raw, ptr)
        if count % 2 == 0 or len(halves) <= count:
            continue
        partner, result = halves[count]
        declared = {p for p, _r in halves[:count]}
        if host <= partner <= TOTAL_CARDS and 1 <= result <= TOTAL_CARDS and partner not in declared \
                and fusion_db.fusions.get((host, partner)) == result:
            found.add((host, partner))
    return found


def _names(card_db) -> dict:
    return {cid: card_display_name(card_db, cid) for cid in range(1, TOTAL_CARDS + 1)}


def list_pairs(fusion_db, card_db, query: str = "", offset: int = 0, limit: int = PAGE_LIMIT,
               sort_key: str = "", sort_dir: int = 1) -> dict:
    """Página de la lista «Por par»: {total, rows:[{a,b,result,name_a,name_b,name_r,phantom}]} ordenada por (A, B).
    ``sort_key`` (a | b | result) ordena TODA la lista por el nombre de esa columna (desempate estable por (A, B));
    ``sort_dir`` 1 ascendente, -1 descendente. Es solo de visualización."""
    names, ghosts = _names(card_db), phantom_pairs(fusion_db)
    q = query.strip().lower()
    matched = []
    for (a, b), r in sorted(fusion_db.fusions.items()):
        if q and q not in f"{names[a]} {names[b]} {names[r]} {a} {b} {r}".lower():
            continue
        matched.append((a, b, r))
    col = {"a": 0, "b": 1, "result": 2}.get(sort_key)
    if col is not None:
        matched.sort(key=lambda m: names[m[col]].casefold(), reverse=(sort_dir < 0))   # estable (también con reverse): empates siguen en orden (A, B)
    rows = [{"a": a, "b": b, "result": r, "name_a": names[a], "name_b": names[b], "name_r": names[r],
             "phantom": (a, b) in ghosts} for a, b, r in matched[offset:offset + limit]]
    return {"total": len(matched), "rows": rows}


def pair_info(fusion_db, card_db, a: int, b: int) -> dict:
    """Resultado actual de un par (para avisar en «Nueva fusión» que guardar cambia el resultado existente)."""
    r = fusion_db.get_result(a, b)
    return {"exists": r is not None, "result": r or 0, "name_r": card_display_name(card_db, r) if r else ""}


def result_index(fusion_db, card_db, query: str = "", sort: str = "count", only_phantoms: bool = False) -> List[dict]:
    """Cartas que son resultado de alguna fusión: [{id, name, pairs, phantoms}] (sort: count | id | name)."""
    names, ghosts = _names(card_db), phantom_pairs(fusion_db)
    pairs: dict = {}
    ph: dict = {}
    for (a, b), r in fusion_db.fusions.items():
        pairs[r] = pairs.get(r, 0) + 1
        if (a, b) in ghosts:
            ph[r] = ph.get(r, 0) + 1
    q = query.strip().lower()
    out = [{"id": r, "name": names[r], "pairs": n, "phantoms": ph.get(r, 0)} for r, n in pairs.items()
           if (not q or q in f"{names[r]} {r}".lower()) and (not only_phantoms or ph.get(r))]
    key = {"id": lambda x: x["id"], "name": lambda x: (x["name"].lower(), x["id"])}.get(sort, lambda x: (-x["pairs"], x["id"]))
    return sorted(out, key=key)


def pairs_for_result(fusion_db, card_db, result_id: int, query: str = "") -> dict:
    """Todas las fusiones que dan `result_id`, agrupadas por Material A: {id, name, pairs, phantoms, groups:[{a,name,count,items}]}."""
    names, ghosts = _names(card_db), phantom_pairs(fusion_db)
    q = query.strip().lower()
    groups: dict = {}
    total = phantoms = 0
    for (a, b), r in sorted(fusion_db.fusions.items()):
        if r != result_id:
            continue
        total += 1
        phantoms += (a, b) in ghosts
        if q and q not in f"{names[a]} {names[b]} {a} {b}".lower():
            continue
        groups.setdefault(a, []).append({"a": a, "b": b, "name_b": names[b], "phantom": (a, b) in ghosts})
    return {"id": result_id, "name": names.get(result_id, ""), "pairs": total, "phantoms": phantoms,
            "groups": [{"a": a, "name": names[a], "count": len(items), "items": items} for a, items in sorted(groups.items())]}


def change_results(fusion_db, card_db, pairs, text_res: str) -> dict:
    """Cambia el resultado de varios pares a la vez. {ok, changed, error, status_message}."""
    from services.cards import Issue
    new_cid = resolve_card_input(card_db, text_res)
    if not new_cid:
        return {"ok": False, "changed": 0, "error": Issue("fusion.result_not_valid", {}).text}
    keys = sorted({(min(a, b), max(a, b)) for a, b in pairs})
    for a, b in keys:
        change_result(fusion_db, card_db, a, b, str(new_cid))
    return {"ok": True, "changed": len(keys), "result": new_cid,
            "status_message": msg("fusions.change_results_bulk", count=len(keys), cid=new_cid, name=card_display_name(card_db, new_cid))}


def delete_pairs(fusion_db, card_db, pairs) -> dict:
    keys = sorted({(min(a, b), max(a, b)) for a, b in pairs})
    done = [k for k in keys if delete_fusion(fusion_db, card_db, *k).ok]
    return {"ok": True, "deleted": len(done), "status_message": msg("fusions.delete_pairs_bulk", count=len(done))}
