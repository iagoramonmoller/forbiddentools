"""«Restaurar originales» sin Tkinter: devuelve a la memoria los valores de la ISO Vanilla cargada (cartas o fusiones).

Envuelve ``core.restore``; nunca escribe en disco. El deshacer usa una foto previa del alcance completo."""
from typing import Any, Dict, Iterable, Optional, Sequence, Tuple

from core import restore as R
from services.i18n import msg

SCOPES = ("cards", "fusions", "opponents", "drops", "starter")


def dbs_of(session) -> R.Dbs:
    return R.Dbs(session.card_db, session.fusion_db, session.deck_db, session.drop_db, session.starter_deck_db)


def take_original(session) -> Dict[str, Any]:
    """Foto de los valores recién cargados de la Vanilla (incluye la tabla cruda de fusiones)."""
    return R.capture_state(dbs_of(session))


def scope_size(snap: Optional[Dict[str, Any]], scope: str) -> int:
    """Cuántos elementos tiene el alcance en la foto original (722 cartas, N fusiones)."""
    if not snap:
        return 0
    return len(snap.get({"cards": "cards", "fusions": "fusions", "opponents": "deck_pools", "drops": "drops", "starter": "starter"}[scope], {}))


def restore(session, snap: Dict[str, Any], scope: str, ids: Optional[Iterable[int]] = None,
            pairs: Optional[Sequence[Tuple[int, int]]] = None, pools: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Restaura todo el alcance o solo `ids` (cartas) / `pairs` (fusiones). Devuelve el resultado y la foto para deshacer."""
    dbs = dbs_of(session)
    pre = R.capture_state(dbs)
    if scope == "cards":
        res = R.restore_cards(dbs.card_db, snap, ids=ids)
    elif scope == "fusions":
        res = R.restore_fusions(dbs.fusion_db, snap, pairs=pairs)
    elif scope == "opponents":
        res = R.restore_opponents(dbs.deck_db, dbs.drop_db, snap, duelist_ids=ids)
    elif scope == "drops":
        res = R.restore_drops(dbs.drop_db, snap, duelist_ids=ids, pools=pools)
    else:
        res = R.restore_starter(dbs.starter_db, snap, pool_indexes=ids)
    return {"ok": not res.failed, "scope": scope, "changed": res.changed, "examined": res.examined,
            "failed": len(res.failed), "undo": {"scope": scope, "pre": pre}}


def undo(session, token: Dict[str, Any]) -> None:
    R.apply_state(dbs_of(session), token["pre"], [token["scope"]])


def log_line(scope: str, changed: int, total: int) -> str:
    """Línea del registro tras restaurar."""
    key = {"cards": "ui.restore.log_cards", "fusions": "ui.restore.log_fusions", "opponents": "ui.restore.log_opponents",
           "drops": "ui.restore.log_drops", "starter": "ui.restore.log_starter"}[scope]
    return msg(key, changed=changed, total=total)
