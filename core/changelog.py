"""
Generador automático de changelog (README) para cada ISO compilada.

Estrategia: se toma una "foto" lógica (snapshot) de todas las bases de datos
al cargar la ISO base y otra al compilar. El changelog es la diferencia entre
ambas, así que cubre cualquier camino de edición (GUI, CLI, scripts) y no
registra ediciones intermedias que el usuario deshizo.

Este módulo es Python puro (sin Tkinter) para poder usarse en modo headless.
"""

import datetime
import hashlib
import io
import json
import os
from typing import Any, Dict, List, Optional

from core.card_data import CARD_TYPES, GUARDIAN_STARS, OPPONENT_NAMES, get_card_name
from core.drops import POOL_NAMES

# Máximo de líneas detalladas por sección (evita informes de miles de líneas
# al importar un mod completo; el resumen numérico siempre es exacto).
MAX_DETAIL_LINES = 150

FIELD_COLOR_SKIP = ("custom_image_b64",)


# ----------------------------------------------------------------------
# Snapshot
# ----------------------------------------------------------------------

def take_snapshot(
    card_db=None,
    fusion_db=None,
    deck_db=None,
    drop_db=None,
    starter_deck_db=None,
    graphics_db=None,
    field_spells_db=None,
) -> Dict[str, Any]:
    """Devuelve una copia profunda y comparable del estado editable actual."""
    snap: Dict[str, Any] = {
        "cards": {}, "fusions": {}, "decks": {}, "drops": {}, "deck_pools": {},
        "starter": {}, "fields": {}, "art": {},
    }

    if card_db is not None:
        for cid, c in card_db.cards.items():
            snap["cards"][cid] = {
                "name": c.name, "atk": c.atk, "def": c.def_,
                "type_id": c.type_id, "gs1": c.gs1, "gs2": c.gs2,
                "password": c.password, "star_cost": c.star_cost,
                "description": c.description,
            }

    if fusion_db is not None:
        snap["fusions"] = {tuple(k): v for k, v in fusion_db.fusions.items()}

    if drop_db is not None:
        for d in getattr(drop_db, "duelists", []) or []:
            snap["drops"][d.duelist_id] = {
                "name": d.name, "pools": {p: list(w) for p, w in d.pools.items()},
            }
            snap["deck_pools"][d.duelist_id] = {
                "name": d.name, "weights": list(d.deck_pool),
            }

    if starter_deck_db is not None:
        for p in starter_deck_db.pools:
            snap["starter"][p.index] = {
                "name": p.name, "draws": p.draws, "weights": list(p.weights),
            }

    if field_spells_db is not None:
        for fid, f in field_spells_db.fields.items():
            d = f.to_dict()
            b64 = d.pop("custom_image_b64", None)
            d["custom_image"] = hashlib.sha1(b64.encode()).hexdigest()[:10] if b64 else None
            snap["fields"][fid] = d

    if graphics_db is not None:
        for cid, img in getattr(graphics_db, "_custom_artworks", {}).items():
            try:
                snap["art"][cid] = hashlib.sha1(img.tobytes()).hexdigest()[:10]
            except Exception:
                snap["art"][cid] = "?"

    return snap


def snapshot_from_iso(path: str) -> Dict[str, Any]:
    """
    Carga una ISO/BIN en bases de datos temporales (sin tocar las de la suite)
    y devuelve su snapshot. Se usa para la ISO original de referencia.
    Los campos de duelo y el arte personalizado no se leen del disco, así que
    la referencia usa los valores por defecto / vacío.
    """
    from core.cdrom import PS1DiscImage
    from core.cards import CardDatabase
    from core.fusions import FusionDatabase
    from core.decks import DeckDatabase
    from core.drops import DropDatabase
    from core.starter_deck import StarterDeckDatabase
    from core.field_spells import FieldSpellDatabase

    iso = PS1DiscImage(path)
    slus_key = wa_key = None
    for k in iso.file_table:
        ku = k.upper()
        if any(x in ku for x in ("SLUS_", "SLES_", "SLPM_")):
            slus_key = k
        elif "WA_MRG.MRG" in ku:
            wa_key = k
    exe = iso.extract_file(slus_key or "SLUS_014.11")
    wa = iso.extract_file(wa_key or "DATA/WA_MRG.MRG")

    cdb, fdb, ddb, drdb, sdb = CardDatabase(), FusionDatabase(), DeckDatabase(), DropDatabase(), StarterDeckDatabase()
    cdb.load_from_exe_and_wa(exe, wa)
    fdb.load_from_wa(wa)
    ddb.load_from_wa_and_exe(wa, exe)
    drdb.load_from_wa(wa, exe)
    sdb.load_from_wa(wa)
    snap = take_snapshot(card_db=cdb, fusion_db=fdb, deck_db=ddb, drop_db=drdb,
                         starter_deck_db=sdb, field_spells_db=FieldSpellDatabase())
    # Datos crudos extra (solo para «Restaurar valores originales»; el diff los ignora)
    snap["_raw"] = {"fusion_table": bytes(fdb.raw_table), "starter_slots": list(sdb.slots)}
    return snap


# ----------------------------------------------------------------------
# Diff
# ----------------------------------------------------------------------

def _cname(cid: int, *snaps: Dict[str, Any]) -> str:
    for s in snaps:
        c = s.get("cards", {}).get(cid)
        if c and c.get("name"):
            return f"#{cid:03d} {c['name']}"
    try:
        return f"#{cid:03d} {get_card_name(cid)}"
    except Exception:
        return f"#{cid:03d}"


def _type_name(tid: int) -> str:
    return CARD_TYPES[tid] if 0 <= tid < len(CARD_TYPES) else str(tid)


def _gs_name(gid: int) -> str:
    return GUARDIAN_STARS[gid] if 0 <= gid < len(GUARDIAN_STARS) else str(gid)


MAX_NAMES_PER_LINE = 40


def _classify_weights(wb, wa):
    """Separa cambios de peso en añadidas (0→x), retiradas (x→0) y reajustadas."""
    added, removed, rew = [], [], []
    for i in range(min(len(wa), len(wb))):
        if wa[i] == wb[i]:
            continue
        if wb[i] == 0:
            added.append(i)
        elif wa[i] == 0:
            removed.append(i)
        else:
            rew.append(i)
    return added, removed, rew


def _weights_line(label: str, wb, wa, after) -> List[str]:
    """Una línea por pool: siempre nombra cartas añadidas/retiradas; reajustes resumidos si son muchos."""
    added, removed, rew = _classify_weights(wb, wa)
    if not (added or removed or rew):
        return []

    def names(idxs, fmt):
        shown = [fmt(i) for i in idxs[:MAX_NAMES_PER_LINE]]
        txt = ", ".join(shown)
        if len(idxs) > MAX_NAMES_PER_LINE:
            txt += f", … y {len(idxs) - MAX_NAMES_PER_LINE} más (lista completa en el JSON)"
        return txt

    parts = []
    if added:
        parts.append(f"añadidas ({len(added)}): " + names(added, lambda i: f"{_cname(i + 1, after)} 0→{wa[i]}"))
    if removed:
        parts.append(f"retiradas ({len(removed)}): " + names(removed, lambda i: f"{_cname(i + 1, after)} {wb[i]}→0"))
    if rew:
        if len(rew) <= 6:
            parts.append(f"reajustadas ({len(rew)}): " + ", ".join(f"{_cname(i + 1, after)} {wb[i]}→{wa[i]}" for i in rew))
        else:
            parts.append(f"{len(rew)} cartas con peso reajustado (detalle en el JSON)")
    return [f"{label}: " + "; ".join(parts)]


def diff_snapshots(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, List[str]]:
    """Compara dos snapshots y devuelve {sección: [líneas legibles]}."""
    out: Dict[str, List[str]] = {}

    # --- Cartas ---
    lines: List[str] = []
    labels = [
        ("name", "nombre", str), ("atk", "ATK", str), ("def", "DEF", str),
        ("type_id", "tipo", lambda v: _type_name(v)),
        ("gs1", "Guardian Star 1", lambda v: _gs_name(v)),
        ("gs2", "Guardian Star 2", lambda v: _gs_name(v)),
        ("password", "password", str), ("star_cost", "costo Star Chips", lambda v: f"{v:,}"),
    ]
    for cid in sorted(after["cards"]):
        a = after["cards"][cid]
        b = before["cards"].get(cid)
        if b is None:
            lines.append(f"{_cname(cid, after)}: carta nueva")
            continue
        parts = []
        for key, label, fmt in labels:
            if a[key] != b[key]:
                parts.append(f"{label}: {fmt(b[key])} → {fmt(a[key])}")
        if a["description"] != b["description"]:
            parts.append("descripción modificada")
        if parts:
            lines.append(f"{_cname(cid, after)}: " + "; ".join(parts))
    if lines:
        out["Cartas"] = lines

    # --- Fusiones ---
    bf, af = before["fusions"], after["fusions"]
    added = sorted(k for k in af if k not in bf)
    removed = sorted(k for k in bf if k not in af)
    changed = sorted(k for k in af if k in bf and af[k] != bf[k])
    lines = []
    for a_, b_ in added:
        lines.append(f"+ {_cname(a_, after)} + {_cname(b_, after)} → {_cname(af[(a_, b_)], after)}")
    for a_, b_ in removed:
        lines.append(f"− {_cname(a_, before)} + {_cname(b_, before)} (era → {_cname(bf[(a_, b_)], before)})")
    for a_, b_ in changed:
        lines.append(f"~ {_cname(a_, after)} + {_cname(b_, after)}: "
                     f"{_cname(bf[(a_, b_)], before)} → {_cname(af[(a_, b_)], after)}")
    if lines:
        lines.insert(0, f"Resumen: {len(added)} añadidas, {len(removed)} eliminadas, "
                        f"{len(changed)} con resultado cambiado (total {len(bf):,} → {len(af):,}).")
        out["Fusiones"] = lines

    # --- Pool Deck (mazo real del duelista) ---
    lines = []
    for did in sorted(after.get("deck_pools", {})):
        a, b = after["deck_pools"][did], before.get("deck_pools", {}).get(did)
        if b is None:
            continue
        lines.extend(_weights_line(f"{a['name']} [Deck] (de 2048)", b["weights"], a["weights"], after))
    if lines:
        out["Mazo del duelista (pool Deck, sobre 2048)"] = lines

    # --- Drops ---
    lines = []
    for did in sorted(after["drops"]):
        a, b = after["drops"][did], before["drops"].get(did)
        if b is None:
            continue
        for pool in POOL_NAMES:
            wa, wb = a["pools"].get(pool, []), b["pools"].get(pool, [])
            lines.extend(_weights_line(f"{a['name']} [{pool}] (de 2048)", wb, wa, after))
    if lines:
        out["Drops"] = lines

    # --- Mazo inicial ---
    lines = []
    for idx in sorted(after["starter"]):
        a, b = after["starter"][idx], before["starter"].get(idx)
        if b is None:
            continue
        if a["draws"] != b["draws"]:
            lines.append(f"Pool {idx} ({a['name']}): extracciones {b['draws']} → {a['draws']}")
        lines.extend(_weights_line(f"Pool {idx} ({a['name']}) (de 2048)", b["weights"], a["weights"], after))
    if lines:
        out["Mazo inicial (pesos sobre 2048)"] = lines

    # --- Campos / arenas ---
    lines = []
    for fid in sorted(after["fields"]):
        a, b = after["fields"][fid], before["fields"].get(fid)
        if b is None:
            continue
        diffs = [k for k in a if a[k] != b.get(k)]
        if diffs:
            lines.append(f"Campo {fid} ({a.get('name_es', '')}): modificado ({', '.join(sorted(diffs))})")
    if lines:
        out["Campos de duelo"] = lines

    # --- Arte ---
    lines = []
    for cid in sorted(after["art"]):
        if before["art"].get(cid) != after["art"][cid]:
            lines.append(f"{_cname(cid, after)}: arte personalizado inyectado")
    for cid in sorted(before["art"]):
        if cid not in after["art"]:
            lines.append(f"{_cname(cid, after, before)}: arte personalizado retirado")
    if lines:
        out["Arte de cartas"] = lines

    return out


def _nm(cid: int, *snaps: Dict[str, Any]) -> Dict[str, Any]:
    """{'id': 1, 'name': 'Blue-Eyes White Dragon'} para JSON legible por IA."""
    for sn in snaps:
        c = sn.get("cards", {}).get(cid)
        if c and c.get("name"):
            return {"id": cid, "name": c["name"]}
    try:
        return {"id": cid, "name": get_card_name(cid)}
    except Exception:
        return {"id": cid, "name": ""}


def diff_structured(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    """
    Diff COMPLETO (sin cortes) en forma estructurada, con nombres de carta
    además de IDs. Pensado para que una IA o un script lo procese.
    """
    out: Dict[str, Any] = {}

    cards = []
    for cid in sorted(after["cards"]):
        a, b = after["cards"][cid], before["cards"].get(cid)
        if b is None:
            cards.append({"card": _nm(cid, after), "status": "new", "after": dict(a)})
            continue
        ch = {}
        for k in a:
            if a[k] != b[k]:
                ch[k] = {"from": b[k], "to": a[k]}
        if "type_id" in ch:
            ch["type_id"].update({"from_name": _type_name(ch["type_id"]["from"]),
                                  "to_name": _type_name(ch["type_id"]["to"])})
        for g in ("gs1", "gs2"):
            if g in ch:
                ch[g].update({"from_name": _gs_name(ch[g]["from"]), "to_name": _gs_name(ch[g]["to"])})
        if ch:
            cards.append({"card": _nm(cid, after), "status": "modified", "changes": ch})
    out["cards"] = cards

    bf, af = before["fusions"], after["fusions"]
    def fus(k, res, snap_a, snap_b=None):
        sn = (snap_a,) if snap_b is None else (snap_a, snap_b)
        return {"material_a": _nm(k[0], *sn), "material_b": _nm(k[1], *sn), "result": _nm(res, *sn)}
    out["fusions"] = {
        "totals": {"before": len(bf), "after": len(af)},
        "added": [fus(k, af[k], after) for k in sorted(af) if k not in bf],
        "removed": [fus(k, bf[k], before, after) for k in sorted(bf) if k not in af],
        "changed": [dict(fus(k, af[k], after, before),
                         previous_result=_nm(bf[k], before, after))
                    for k in sorted(af) if k in bf and af[k] != bf[k]],
    }

    decks = []  # sin campos editables por duelista (la "dificultad" fue retirada)
    out["duelist_decks"] = decks

    deck_pools = []
    for did in sorted(after.get("deck_pools", {})):
        a, b = after["deck_pools"][did], before.get("deck_pools", {}).get(did)
        if b is None:
            continue
        wa, wb = a["weights"], b["weights"]
        ch = [dict(_nm(i + 1, after), change=_kind(wb[i], wa[i]), weight_from=wb[i], weight_to=wa[i],
                   pct_from=round(wb[i] / 20.48, 2), pct_to=round(wa[i] / 20.48, 2))
              for i in range(min(len(wa), len(wb))) if wa[i] != wb[i]]
        if ch:
            deck_pools.append({"duelist": a["name"], "id": did, "pool": "Deck", "scale": 2048, "changes": ch})
    out["duelist_deck_pools"] = deck_pools

    drops = []
    for did in sorted(after["drops"]):
        a, b = after["drops"][did], before["drops"].get(did)
        if b is None:
            continue
        for pool in POOL_NAMES:
            wa, wb = a["pools"].get(pool, []), b["pools"].get(pool, [])
            ch = [dict(_nm(i + 1, after), change=_kind(wb[i], wa[i]), weight_from=wb[i], weight_to=wa[i],
                       pct_from=round(wb[i] / 20.48, 2), pct_to=round(wa[i] / 20.48, 2))
                  for i in range(min(len(wa), len(wb))) if wa[i] != wb[i]]
            if ch:
                drops.append({"duelist": a["name"], "id": did, "pool": pool,
                              "scale": 2048, "changes": ch})
    out["drops"] = drops

    starter = []
    for idx in sorted(after["starter"]):
        a, b = after["starter"][idx], before["starter"].get(idx)
        if b is None:
            continue
        entry = {"pool": idx, "name": a["name"]}
        if a["draws"] != b["draws"]:
            entry["draws"] = {"from": b["draws"], "to": a["draws"]}
        ch = [dict(_nm(i + 1, after), change=_kind(b["weights"][i], a["weights"][i]),
                   weight_from=b["weights"][i], weight_to=a["weights"][i])
              for i in range(min(len(a["weights"]), len(b["weights"]))) if a["weights"][i] != b["weights"][i]]
        if ch:
            entry["weight_changes"] = ch
        if len(entry) > 2:
            starter.append(entry)
    out["starter_deck"] = starter

    fields = []
    for fid in sorted(after["fields"]):
        a, b = after["fields"][fid], before["fields"].get(fid)
        if b is None:
            continue
        ch = {k: {"from": b.get(k), "to": a[k]} for k in a if a[k] != b.get(k)}
        if ch:
            fields.append({"field_id": fid, "name": a.get("name_es", ""), "changes": ch})
    out["duel_fields"] = fields

    out["custom_art"] = (
        [dict(_nm(c, after), status="injected") for c in sorted(after["art"]) if before["art"].get(c) != after["art"][c]]
        + [dict(_nm(c, after, before), status="removed") for c in sorted(before["art"]) if c not in after["art"]]
    )

    out["counts"] = {
        "cards_changed": len(out["cards"]),
        "fusions_added": len(out["fusions"]["added"]),
        "fusions_removed": len(out["fusions"]["removed"]),
        "fusions_changed": len(out["fusions"]["changed"]),
        "duelist_decks_changed": len(decks),
        "drop_pools_changed": len(drops),
        "duelist_deck_pools_changed": len(deck_pools),
        "starter_pools_changed": len(starter),
        "duel_fields_changed": len(fields),
        "custom_art_changed": len(out["custom_art"]),
    }
    return out


def _kind(w_from: int, w_to: int) -> str:
    return "added" if w_from == 0 else ("removed" if w_to == 0 else "reweighted")


def _count(seq) -> Dict[int, int]:
    d: Dict[int, int] = {}
    for c in seq:
        d[c] = d.get(c, 0) + 1
    return d


# ----------------------------------------------------------------------
# Render / escritura
# ----------------------------------------------------------------------

def _write_diff(w, diff: Dict[str, List[str]], level: str = "##", limit: Optional[int] = None) -> None:
    max_lines = MAX_DETAIL_LINES if limit is None else limit
    if not diff:
        w("_Sin cambios._\n\n")
        return
    for sec, lines in diff.items():
        n = sum(1 for l in lines if not l.startswith("Resumen:"))
        w(f"{level} {sec} ({n})\n\n")
        shown = 0
        for l in lines:
            if l.startswith("Resumen:"):
                w(f"{l}\n\n")
                continue
            if shown >= max_lines:
                break
            w(f"- {l}\n")
            shown += 1
        if n - shown > 0:
            w(f"- … y {n - shown} cambio(s) más (omitidos por longitud)\n")
        w("\n")


def render_markdown(
    diff: Dict[str, List[str]],
    meta: Optional[Dict[str, Any]] = None,
    notes: str = "",
    original_diff: Optional[Dict[str, List[str]]] = None,
    original_equals_base: bool = False,
) -> str:
    meta = meta or {}
    buf = io.StringIO()
    w = buf.write
    w("# Changelog de la ROM\n\n")
    w(f"- Generado: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
    for key in ("Imagen de salida", "ISO base", "Mod / base de ejecutable",
                "Multiplicador de drop"):
        if meta.get(key) not in (None, ""):
            w(f"- {key}: {meta[key]}\n")
    w("\n")
    if notes and notes.strip():
        w("## Notas de la compilación\n\n")
        w(notes.strip() + "\n\n")
    if original_diff is not None and original_equals_base:
        w("## Cambios vs. juego original (SLUS-01411)\n\n")
        w("_La ISO base cargada es idéntica a la original; no hay una capa de MOD._\n\n")
        _write_diff(w, diff, "###")
    elif original_diff is not None:
        w("# A. Cambios vs. juego original (SLUS-01411)\n\n")
        w("_Incluye todo lo que aporta el MOD cargado más tus ediciones._\n\n")
        _write_diff(w, original_diff, "##")
        w("# B. Tus ediciones vs. la ISO/MOD cargada\n\n")
        _write_diff(w, diff, "##")
    else:
        w("# Tus ediciones vs. la ISO/MOD cargada\n\n")
        w("_La ISO original no estaba cargada al compilar, por lo que no hay comparación "
          "contra el juego original._\n\n")
        _write_diff(w, diff, "##")
    if meta.get("engine_notes"):
        w("## Parches de motor aplicados\n\n")
        for n in meta["engine_notes"]:
            w(f"- {n}\n")
        w("\n")
    w("_Detalle completo sin cortes, con nombres de carta: archivo `*_CHANGELOG_FULL.json` junto a la ISO._\n\n")
    w("_Nota: el diff compara contra la ISO base cargada en la suite. Si se importó un mod "
      "o IA de otra ISO, sus datos aparecen como cambios respecto a esa base._\n")
    return buf.getvalue()


def render_pre_changelog(original: Dict[str, Any], current: Dict[str, Any]) -> str:
    """Pre-changelog: SOLO las diferencias entre la ISO original y el estado actual de la suite
    (ISO cargada + ediciones), completas y sin cortes. No escribe nada en disco."""
    diff = diff_snapshots(original, current)
    buf = io.StringIO()
    w = buf.write
    w("# Pre-changelog: estado actual vs. ISO original (SLUS-01411)\n\n")
    w(f"- Generado: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
    w("- Lista únicamente lo que es distinto del juego original; lo idéntico no aparece.\n\n")
    _write_diff(w, diff, "##", limit=10**9)
    return buf.getvalue()


def changelog_path_for(output_image_path: str) -> str:
    base, _ = os.path.splitext(output_image_path)
    return f"{base}_CHANGELOG.md"


def changelog_json_path_for(output_image_path: str) -> str:
    base, _ = os.path.splitext(output_image_path)
    return f"{base}_CHANGELOG_FULL.json"


def write_changelog(
    output_image_path: str,
    before: Dict[str, Any],
    after: Dict[str, Any],
    meta: Optional[Dict[str, Any]] = None,
    notes: str = "",
    original: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Escribe <salida>_CHANGELOG.md junto a la ISO y devuelve su ruta.
    `before` = snapshot de la ISO base cargada; `original` = snapshot opcional
    de la ISO vanilla SLUS-01411 (si falta, solo se informa vs. la base).
    """
    original_diff = diff_snapshots(original, after) if original is not None else None
    equals_base = original is not None and not diff_snapshots(original, before)
    text = render_markdown(diff_snapshots(before, after), meta, notes, original_diff, equals_base)
    path = changelog_path_for(output_image_path)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

    # Lista completa y estructurada (sin cortes) para IA/scripts.
    payload = {
        "description": "Lista completa de cambios de la ROM. 'vs_original' compara contra el juego "
                       "original SLUS-01411 (null si no se cargó); 'vs_loaded_base' contra la ISO/MOD cargada.",
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "meta": {k: v for k, v in (meta or {}).items()},
        "notes": notes or "",
        "original_reference_loaded": original is not None,
        "original_equals_loaded_base": equals_base,
        "vs_original": diff_structured(original, after) if original is not None else None,
        "vs_loaded_base": diff_structured(before, after),
    }
    with open(changelog_json_path_for(output_image_path), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    return path
