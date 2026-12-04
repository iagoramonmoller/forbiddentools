"""
Informe de diferencias entre la base de trabajo y el resultado de una compilación.

Compara el SLUS y el WA_MRG tal como se cargaron con lo que se va a grabar en la ISO y asigna
cada rango modificado a la función de la suite que lo escribe (motor de drops, estadísticas de
cartas, pools de drop, ...). Todo rango que no pertenezca a una función conocida se marca como
INESPERADO: es el primer sospechoso si el juego se comporta distinto del original.
"""

from typing import Dict, List, Tuple

UNKNOWN = "INESPERADO"


def _regions() -> Dict[str, List[Tuple[int, int, str]]]:
    """Regiones conocidas por archivo: (inicio, fin, función)."""
    from core.engine_patches import EnginePatchManager
    from core import cards, fusions, drops, starter_deck, decks

    exe: List[Tuple[int, int, str]] = []
    wa: List[Tuple[int, int, str]] = []

    for s, e, _d in EnginePatchManager.engine_regions():
        exe.append((s, e, "motor de drops"))
    exe.append((cards.SLUS_STATS_OFFSET, cards.SLUS_STATS_OFFSET + cards.TOTAL_CARDS * 4, "estadísticas de cartas"))
    exe.append((cards.SLUS_DESCRIPTIONS_BASE, cards.SLUS_DESCRIPTIONS_MAX_OFFSET, "descripciones de cartas"))
    exe.append((cards.SLUS_NAMES_PTRS_OFFSET, cards.SLUS_NAMES_MAX_OFFSET, "nombres de cartas y textos finales"))
    from core import gte_tables
    exe.append((gte_tables.ATAN_TABLE_OFFSET, gte_tables.ATAN_TABLE_OFFSET + gte_tables.ATAN_TABLE_SIZE, "restauración de la tabla atan (libgte)"))

    wa.append((drops.DROP_TABLE_BASE, drops.DROP_TABLE_BASE + drops.NUM_DUELISTS * drops.DUELIST_STRIDE,
               "tablas de drop y mazos de duelistas"))
    wa.append((cards.WA_PASSWORDS_OFFSET, cards.WA_PASSWORDS_OFFSET + cards.TOTAL_CARDS * 8, "costo y password de cartas"))
    for s_, e_, _d in EnginePatchManager.arena_regions():
        wa.append((s_, e_, "motor de drops (copia en arenas)"))
    for s_, e_, _d in EnginePatchManager.x5_arena_regions():
        wa.append((s_, e_, "motor de drops Vanilla X5 (arenas)"))
    for a in range(fusions.NUM_ARENAS):
        base = fusions.WA_FUSION_ARENA_BASE + a * fusions.WA_ARENA_STEP
        wa.append((base, base + fusions.FUSION_TABLE_SIZE, "tabla de fusiones"))
    for meta in starter_deck.POOL_METADATA:
        base = starter_deck.WA_BASE_OFFSET + meta["overlay_offset"]
        wa.append((base, base + starter_deck.POOL_DATA_BYTES, "mazo inicial"))
        base_ne = base - starter_deck.NAME_ENTRY_COPY_DELTA
        wa.append((base_ne, base_ne + starter_deck.POOL_DATA_BYTES, "mazo inicial (copia de Name Entry)"))
    try:
        from core import card_graphics as g
        wa.append((g.MINI_START_SECTOR * 2048, (g.LARGE_START_SECTOR + 722 * g.LARGE_SECTORS_PER_CARD) * 2048, "arte de cartas"))
    except Exception:
        pass
    return {"SLUS": exe, "WA_MRG": wa}


def diff_ranges(a: bytes, b: bytes, gap: int = 16) -> List[Tuple[int, int]]:
    """Rangos [inicio, fin) donde a y b difieren (fusiona los separados por <= gap bytes)."""
    out: List[Tuple[int, int]] = []
    n = min(len(a), len(b))
    start = last = None
    # compara por bloques para no recorrer byte a byte lo que es igual
    block = 4096
    for base in range(0, n, block):
        if a[base:base + block] == b[base:base + block]:
            continue
        for i in range(base, min(base + block, n)):
            if a[i] != b[i]:
                if start is None:
                    start = i
                elif i - last > gap:
                    out.append((start, last + 1))
                    start = i
                last = i
    if start is not None:
        out.append((start, last + 1))
    return out


def _owner(regions: List[Tuple[int, int, str]], s: int, e: int) -> str:
    for rs, re_, name in regions:
        if rs <= s and e <= re_:
            return name
    return UNKNOWN


def compare_images(base_exe: bytes, new_exe: bytes, base_wa: bytes, new_wa: bytes) -> List[dict]:
    regs = _regions()
    rows: List[dict] = []
    for fname, a, b in (("SLUS", base_exe, new_exe), ("WA_MRG", base_wa, new_wa)):
        if len(a) != len(b):
            rows.append({"file": fname, "start": 0, "end": 0, "size": abs(len(b) - len(a)),
                         "owner": UNKNOWN, "note": f"tamaño distinto ({len(a)} -> {len(b)})"})
        for s, e in diff_ranges(a, b):
            rows.append({"file": fname, "start": s, "end": e, "size": sum(1 for i in range(s, e) if a[i] != b[i]),
                         "owner": _owner(regs[fname], s, e), "note": ""})
    return rows


def format_report(rows: List[dict], max_unexpected: int = 20) -> str:
    if not rows:
        return "Diferencias vs base: ninguna (la compilación no modifica ningún byte)."
    lines = ["Diferencias vs base (bytes modificados por función):"]
    totals: Dict[Tuple[str, str], int] = {}
    for r in rows:
        k = (r["file"], r["owner"])
        totals[k] = totals.get(k, 0) + r["size"]
    for (f, o), n in sorted(totals.items()):
        mark = "  !! " if o == UNKNOWN else "  "
        lines.append(f"{mark}{f}: {o}: {n} bytes")
    unexpected = [r for r in rows if r["owner"] == UNKNOWN]
    if unexpected:
        lines.append(f"ATENCIÓN: {len(unexpected)} rango(s) INESPERADO(S) (fuera de las funciones conocidas de la suite):")
        for r in unexpected[:max_unexpected]:
            extra = f" ({r['note']})" if r["note"] else ""
            lines.append(f"    {r['file']} 0x{r['start']:X}-0x{r['end']:X} [{r['size']} bytes]{extra}")
        if len(unexpected) > max_unexpected:
            lines.append(f"    ... y {len(unexpected) - max_unexpected} más")
    return "\n".join(lines)
