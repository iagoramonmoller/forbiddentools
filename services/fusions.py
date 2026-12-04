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
