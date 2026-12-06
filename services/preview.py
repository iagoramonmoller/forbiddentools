"""Pantalla «Prévia de alterações» (sin Tkinter): qué difiere de la ISO Vanilla y simulación de compilación.

``categories`` y ``rows`` leen ``core.changelog.diff_structured`` (ISO original vs estado actual). ``simulate`` ejecuta la
compilación en modo simulación (``dry_run``): calcula bytes y advertencias y NO escribe ningún archivo.

El multiplicador de la simulación sale de ``services.engine.parse_multiplier``: si el valor no es válido (1..100) la
simulación se bloquea con un error en vez de sustituirlo en silencio por otro (la GUI Tk usaba 1 al simular y 100 al compilar).
"""
import os
import re
import unicodedata
from typing import Any, Dict, List, Optional

from core.changelog import diff_structured, render_pre_changelog
from services import engine as engine_svc
from services.core_text import local, local_all
from services.i18n import msg
from services.session import SuiteSession

CATEGORIES = ("cards", "fusions", "opponents", "drops", "starter", "art", "engine", "title")

# Funciones que el diff_guard del núcleo nombra en español -> clave del catálogo (se busca por un «slug» ASCII).
OWNER_KEYS = {
    "motor_de_drops": "preview.owner_engine",
    "estadisticas_de_cartas": "preview.owner_card_stats",
    "descripciones_de_cartas": "preview.owner_card_text",
    "nombres_de_cartas_y_textos_finales": "preview.owner_card_names",
    "restauracion_de_la_tabla_atan_libgte": "preview.owner_atan",
    "tablas_de_drop_y_mazos_de_duelistas": "preview.owner_drops",
    "costo_y_password_de_cartas": "preview.owner_card_cost",
    "motor_de_drops_copia_en_arenas": "preview.owner_engine_arenas",
    "motor_de_drops_vanilla_x5_arenas": "preview.owner_engine_x5",
    "tabla_de_fusiones": "preview.owner_fusions",
    "mazo_inicial": "preview.owner_starter",
    "mazo_inicial_copia_de_name_entry": "preview.owner_starter_copy",
    "arte_de_cartas": "preview.owner_art",
    "inesperado": "preview.owner_unexpected",
}


def _slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "_", plain).strip("_")


def _diff(session: SuiteSession) -> Optional[Dict[str, Any]]:
    if session.original_snapshot is None:
        return None
    return diff_structured(session.original_snapshot, session.current_snapshot())


def _title_badge(title: Dict[str, Any]) -> str:
    if title.get("logo") and title.get("bg"):
        return str(msg("preview.badge_logo_bg"))
    if title.get("logo"):
        return str(msg("preview.badge_logo"))
    if title.get("bg"):
        return str(msg("preview.badge_bg"))
    return ""


def _engine_badge(session: SuiteSession) -> str:
    info = engine_svc.info(session.options)
    return f"x{info['value']}" if info["installs_engine"] else ""


def categories(session: SuiteSession, title: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Lista de categorías con su contador. ``available`` es False si no hay ISO original para comparar."""
    diff = _diff(session)
    if diff is None:
        return {"available": False, "total": 0, "categories": []}
    c = diff["counts"]
    counts = {
        "cards": c["cards_changed"],
        "fusions": c["fusions_added"] + c["fusions_removed"] + c["fusions_changed"],
        "opponents": c["duelist_deck_pools_changed"],
        "drops": c["drop_pools_changed"],
        "starter": c["starter_pools_changed"],
        "art": c["custom_art_changed"],
    }
    badges = {k: str(v) for k, v in counts.items()}
    engine_b, title_b = _engine_badge(session), _title_badge(title or {})
    out = [{"id": k, "count": counts[k], "badge": badges[k]} for k in ("cards", "fusions", "opponents", "drops", "starter", "art")]
    out.append({"id": "engine", "count": 1 if engine_b else 0, "badge": engine_b})
    n_title = int(bool((title or {}).get("logo"))) + int(bool((title or {}).get("bg")))
    out.append({"id": "title", "count": n_title, "badge": title_b})
    total = sum(x["count"] for x in out)
    return {"available": True, "total": total, "categories": out}


def _card_label(card: Dict[str, Any]) -> str:
    return f"#{int(card['id']):03d} {card['name']}".rstrip()


def _show(v: Any, name: Optional[str] = None) -> str:
    return str(name) if name else str(v)


def rows(session: SuiteSession, category: str, title: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Filas de una categoría (datos simples; los títulos de columna los pone la interfaz)."""
    if category == "engine":
        info = engine_svc.info(session.options)
        return {"category": category, "rows": [{"what": "multiplier", "from": "x1", "to": f"x{info['raw']}"}] if info["installs_engine"] else []}
    if category == "title":
        t = title or {}
        out = []
        if t.get("logo"):
            flags = ([str(msg("preview.title_flag_dither"))] if t.get("logo_dither") else []) +                     ([str(msg("preview.title_flag_wa"))] if t.get("logo_write_wa") else [])
            out.append({"what": "logo", "file": t.get("logo_name", ""), "size": "320×240",
                        "detail": ", ".join(flags) or str(msg("preview.title_flag_none"))})
        if t.get("bg"):
            flags = ([str(msg("preview.title_flag_pre", value=t["bg_prebrighten"]))] if t.get("bg_prebrighten") else []) +                     ([str(msg("preview.title_flag_seam", value=t["bg_seam"]))] if t.get("bg_seam") else []) +                     ([str(msg("preview.title_flag_wa"))] if t.get("bg_write_wa") else [])
            out.append({"what": "background", "file": t.get("bg_name", ""), "size": "256×240",
                        "detail": ", ".join(flags) or str(msg("preview.title_flag_none"))})
        return {"category": category, "rows": out}
    diff = _diff(session)
    if diff is None:
        return {"category": category, "rows": []}
    out: List[Dict[str, Any]] = []
    if category == "cards":
        for item in diff["cards"]:
            if item["status"] == "new":
                out.append({"card": _card_label(item["card"]), "field": "new", "vanilla": "", "project": ""})
                continue
            for field, ch in item["changes"].items():
                out.append({"card": _card_label(item["card"]), "field": field,
                            "vanilla": _show(ch["from"], ch.get("from_name")), "project": _show(ch["to"], ch.get("to_name"))})
    elif category == "fusions":
        for kind in ("added", "removed", "changed"):
            for f in diff["fusions"][kind]:
                prev = _card_label(f["previous_result"]) if kind == "changed" else ""
                out.append({"change": kind, "a": _card_label(f["material_a"]), "b": _card_label(f["material_b"]),
                            "result": _card_label(f["result"]), "previous": prev})
    elif category == "opponents":
        for d in diff["duelist_deck_pools"]:
            for ch in d["changes"]:
                out.append({"duelist": d["duelist"], "card": _card_label(ch), "change": ch["change"],
                            "from": ch["weight_from"], "to": ch["weight_to"]})
    elif category == "drops":
        for d in diff["drops"]:
            for ch in d["changes"]:
                out.append({"duelist": d["duelist"], "pool": d["pool"], "card": _card_label(ch), "change": ch["change"],
                            "from": ch["weight_from"], "to": ch["weight_to"]})
    elif category == "art":
        for ch in diff["custom_art"]:
            out.append({"card": _card_label(ch), "change": "art_new" if ch["status"] == "injected" else "art_removed"})
    elif category == "starter":
        for p in diff["starter_deck"]:
            if "draws" in p:
                out.append({"pool": p["name"], "card": "", "change": "draws", "from": p["draws"]["from"], "to": p["draws"]["to"]})
            for ch in p.get("weight_changes", []):
                out.append({"pool": p["name"], "card": _card_label(ch), "change": ch["change"],
                            "from": ch["weight_from"], "to": ch["weight_to"]})
    return {"category": category, "rows": out}


def markdown(session: SuiteSession) -> str:
    """Pre-changelog completo en Markdown (el mismo texto de la pestaña Tk) o '' si no hay ISO original."""
    if session.original_snapshot is None:
        return ""
    return render_pre_changelog(session.original_snapshot, session.current_snapshot())


def owner_label(owner: str) -> str:
    key = OWNER_KEYS.get(_slug(owner))
    return str(msg(key)) if key else owner


def simulate(session: SuiteSession, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Simula la compilación (``dry_run``). Devuelve bytes por función y archivo, errores y advertencias; no escribe nada."""
    if not session.base_ready():
        return {"ok": False, "reason": "no_iso", "error": str(msg("preview.sim_no_iso"))}
    if engine_svc.parse_multiplier(session.options.drop_multiplier) is None:
        return {"ok": False, "reason": "bad_multiplier",
                "error": str(msg("engine.multiplier_range", min=engine_svc.MIN_MULTIPLIER, max=engine_svc.MAX_MULTIPLIER))}
    from core.builder import DiscRecompiler   # import tardío: el compilador arrastra el núcleo completo
    out_path = os.path.join(os.path.dirname(session.base_iso_path), "_simulacion_no_se_escribe.iso")
    params = session.build_params(out_path, extra=extra)
    params["drop_multiplier"] = engine_svc.parse_multiplier(session.options.drop_multiplier)
    params["dry_run"] = True
    try:
        res = DiscRecompiler.build(**params)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "reason": "error", "error": local(str(exc) or exc.__class__.__name__)}
    totals: Dict[tuple, int] = {}
    for r in res.diff_report:
        k = (r["owner"], r["file"])
        totals[k] = totals.get(k, 0) + r["size"]
    table = [{"function": owner_label(owner), "file": fname, "bytes": n,
              "state": "warning" if owner == "INESPERADO" else "ok"}
             for (owner, fname), n in sorted(totals.items(), key=lambda kv: (kv[0][1], kv[0][0]))]
    return {"ok": not res.blocked, "reason": "blocked" if res.blocked else "", "error": "",
            "rows": table, "errors": local_all(res.errors), "warnings": local_all(res.warnings),
            "engine_status": res.engine_status or "", "multiplier": params["drop_multiplier"],
            "title_applied": bool(res.title_screen_applied)}


def log_line(result: Dict[str, Any]) -> str:
    """Línea de registro de una simulación ya calculada."""
    if result.get("ok"):
        return str(msg("preview.log_sim_done"))
    if result.get("reason") == "blocked":
        return str(msg("preview.log_sim_blocked", n=len(result.get("errors", []))))
    return str(msg("preview.log_sim_failed", error=result.get("error", "")))
