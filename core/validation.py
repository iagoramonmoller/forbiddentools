"""
Validación de exportación ("bloqueos duros") de la suite.

Cada problema que `collect_export_errors` devuelve IMPIDE exportar la ISO: son datos que el juego no
puede interpretar bien (contraseñas mal formadas o repetidas, pools de drop que no suman 2048, textos que
no caben, valores fuera de rango...). Los avisos que sí admiten decisión del usuario (motor en conflicto,
arena ocupada, zona de peligro) siguen siendo "advertencias" del builder.

Se usa desde el builder (bloqueo real, antes de escribir ningún archivo) y desde la GUI (aviso en tiempo real).
Es una función pura sobre las bases de datos en memoria: no toca archivos.
"""

import re
from typing import Any, Dict, List, Optional

from core.cards import TBL_CHAR_TO_BYTE, ACCENT_NORMALIZE, TAG_RE, TYPE_TAG_TO_ID, TOTAL_CARDS
from core.card_data import CARD_TYPES, GUARDIAN_STARS

# Contraseñas "sin contraseña" que el juego vanilla usa para cartas no obtenibles por contraseña
# (24 cartas del SLUS vanilla llevan fffffffe). No cuentan como repetidas.
SENTINEL_PASSWORDS = ("fffffffe", "00000000")
PASSWORD_RE = re.compile(r"^\d{8}$")

MAX_STAT = 5110          # 9 bits * 10
MAX_STAR_COST = 999999
POOL_SUM = 2048
MAX_ERRORS_PER_KIND = 12  # límite para no inundar la lista


class ExportIssue:
    __slots__ = ("area", "msg", "card_id")

    def __init__(self, area: str, msg: str, card_id: int = 0):
        self.area = area
        self.msg = msg
        self.card_id = card_id

    def __str__(self) -> str:
        return f"[{self.area}] {self.msg}"

    def __repr__(self) -> str:
        return f"ExportIssue({self.area!r}, {self.msg!r})"


def _char_encodable(ch: str) -> bool:
    ch = ACCENT_NORMALIZE.get(ch, ch)
    return ch in TBL_CHAR_TO_BYTE or ch.upper() in TBL_CHAR_TO_BYTE or ch.lower() in TBL_CHAR_TO_BYTE


def unsupported_chars(text: str, allow_newline_and_tags: bool = False) -> List[str]:
    """Caracteres de `text` que la tabla de texto del juego no puede representar."""
    bad: List[str] = []
    pos = 0
    n = len(text)
    while pos < n:
        if allow_newline_and_tags:
            m = TAG_RE.match(text, pos)
            if m:
                tag = m.group(1).strip().lower()
                if (tag in TYPE_TAG_TO_ID or tag.isdigit() or
                        (tag.startswith(("type_", "tipo_")) and tag[5:].isdigit())):
                    pos = m.end()
                    continue
        ch = text[pos]
        pos += 1
        if allow_newline_and_tags and ch == "\n":
            continue
        if not _char_encodable(ch) and ch not in bad:
            bad.append(ch)
    return bad


# Límite de letras por texto. Cada letra (y cada icono [Tipo]) ocupa UNA entrada de la tabla de glifos del juego
# (D_800EB288, 620 entradas) y cada caja de texto tiene una rebanada: 255, 160, 160 y 45 entradas, y una la ocupa el
# terminador de la lista. El código de la consola (retail) NO comprueba el límite: lo que sobra pisa las entradas del
# canal siguiente. (La versión PC del recomp sí lo recorta, DuelEffect_AppendEntry.) El visor de cartas del duelo va
# en un canal de 160, así que 159 letras es el techo de una descripción; la más larga de la Vanilla tiene 140.
# Los nombres usan el techo más prudente (canal de 45 -> 44); el más largo de la Vanilla tiene 36 letras.
# Pendiente de confirmar con el emulador: qué canal usa cada pantalla.
DESC_MAX_LETTERS = 159
NAME_MAX_LETTERS = 44


def text_letters(text: str) -> int:
    """Entradas de glifo que ocupa un texto: cada carácter y cada etiqueta [Tipo]; el salto de línea no cuenta."""
    n = 0
    pos = 0
    while pos < len(text):
        m = TAG_RE.match(text, pos)
        if m:
            n += 1
            pos = m.end()
            continue
        if text[pos] != "\n":
            n += 1
        pos += 1
    return n


def text_length_problems(name: str, description: str) -> List[str]:
    out: List[str] = []
    n = text_letters(name or "")
    if n > NAME_MAX_LETTERS:
        out.append(f"el nombre tiene {n} letras; máximo {NAME_MAX_LETTERS} (límite de la caja de texto del juego)")
    d = text_letters(description or "")
    if d > DESC_MAX_LETTERS:
        out.append(f"la descripción tiene {d} letras; máximo {DESC_MAX_LETTERS} (límite de la caja de texto del juego)")
    return out


def password_problem(pwd: str) -> Optional[str]:
    """Texto del problema de una contraseña, o None si es válida."""
    if pwd in SENTINEL_PASSWORDS:
        return None
    if len(pwd) != 8:
        return f"la contraseña «{pwd}» tiene {len(pwd)} dígitos (debe tener exactamente 8)"
    if not PASSWORD_RE.match(pwd):
        return f"la contraseña «{pwd}» solo puede llevar dígitos 0-9"
    return None


def card_value_problems(card: Any) -> List[str]:
    """Problemas de los valores de UNA carta (sin mirar duplicados entre cartas)."""
    out: List[str] = []
    if not card.name or not card.name.strip():
        out.append("nombre vacío")
    else:
        bad = unsupported_chars(card.name)
        if bad:
            out.append("el nombre tiene caracteres que el juego no puede mostrar: " + " ".join(repr(c) for c in bad[:6]))
    if not isinstance(card.atk, int) or not (0 <= card.atk <= MAX_STAT) or card.atk % 10:
        out.append(f"ATK {card.atk} inválido (0-{MAX_STAT}, múltiplo de 10)")
    if not isinstance(card.def_, int) or not (0 <= card.def_ <= MAX_STAT) or card.def_ % 10:
        out.append(f"DEF {card.def_} inválido (0-{MAX_STAT}, múltiplo de 10)")
    if not (0 <= card.type_id < len(CARD_TYPES)):
        out.append(f"tipo {card.type_id} inválido (0-{len(CARD_TYPES) - 1})")
    base_t = getattr(card, "base_type_id", None)
    if base_t is not None and card.type_id != base_t:
        out.append(f"el tipo no se puede cambiar (era {CARD_TYPES[base_t] if 0 <= base_t < len(CARD_TYPES) else base_t}): "
                   "los efectos y las tablas de equipo/ritual/trampa van por id de carta")
    for label, gs in (("Guardian Star 1", card.gs1), ("Guardian Star 2", card.gs2)):
        if not (0 <= gs < len(GUARDIAN_STARS)):
            out.append(f"{label} {gs} inválida (0-{len(GUARDIAN_STARS) - 1})")
    if not (0 <= card.star_cost <= MAX_STAR_COST):
        out.append(f"coste en Starchips {card.star_cost} inválido (0-{MAX_STAR_COST})")
    pw = password_problem(card.password)
    if pw:
        out.append(pw)
    out.extend(text_length_problems(card.name, card.description))
    bad = unsupported_chars(card.description or "", allow_newline_and_tags=True)
    if bad:
        out.append("la descripción tiene caracteres que el juego no puede mostrar: " + " ".join(repr(c) for c in bad[:6]))
    return out


def duplicate_passwords(card_db: Any) -> Dict[str, List[int]]:
    """password -> ids, solo para contraseñas válidas repetidas (excluye las 'sin contraseña')."""
    seen: Dict[str, List[int]] = {}
    for cid, c in card_db.cards.items():
        if c.password in SENTINEL_PASSWORDS or not PASSWORD_RE.match(c.password):
            continue
        seen.setdefault(c.password, []).append(cid)
    return {p: ids for p, ids in seen.items() if len(ids) > 1}


def pool_sum_problems(drop_db: Any) -> List[ExportIssue]:
    from core.drops import STORED_POOL_NAMES, POOL_TARGET_SUM
    out: List[ExportIssue] = []
    max_w = POOL_TARGET_SUM if getattr(drop_db, "is_16bit", True) else 255
    for d in drop_db.duelists:
        for pool_name in STORED_POOL_NAMES:
            pool = d.deck_pool if pool_name == "Deck" else d.pools.get(pool_name, [])
            tot = sum(pool)
            label = "mazo (Deck)" if pool_name == "Deck" else f"drop {pool_name}"
            if tot != POOL_TARGET_SUM:
                out.append(ExportIssue(
                    "Drops", f"{d.name}: el pool de {label} suma {tot}, debe sumar exactamente {POOL_TARGET_SUM}."))
            elif any((w < 0 or w > max_w) for w in pool):
                out.append(ExportIssue("Drops", f"{d.name}: el pool de {label} tiene pesos fuera de 0-{max_w}."))
    return out


# NameEntry_BuildStarterDeck y Duel_ShuffleDeck (SLUS_014.11) solo recorren los primeros 720 pesos de un pool,
# reparten 40 cartas y no admiten más de 3 copias de una misma carta; si no pueden completar el mazo,
# vuelven a sortear para siempre (el juego se cuelga). Por eso estas reglas son bloqueos duros.
SCAN_LIMIT = 720
DECK_SIZE = 40
COPY_LIMIT = 3
MIN_DISTINCT_DECK = -(-DECK_SIZE // COPY_LIMIT)   # 14


def _reachable(weights: Any) -> set:
    return {i for i, w in enumerate(list(weights)[:SCAN_LIMIT]) if w > 0}


def starter_deck_problems(starter_deck_db: Any) -> List[ExportIssue]:
    """Reglas del sorteo del mazo inicial (7 pools, 40 cartas, máx. 3 copias por carta en TODO el mazo)."""
    out: List[ExportIssue] = []
    pools = list(getattr(starter_deck_db, "pools", []))
    if not pools:
        return out
    total_draws = sum(p.draws for p in pools)
    if total_draws != DECK_SIZE:
        out.append(ExportIssue(
            "Mazo inicial", f"Los sorteos de los pools suman {total_draws}; deben sumar exactamente {DECK_SIZE} "
                            f"(el mazo del jugador tiene {DECK_SIZE} cartas)."))
    for p in pools:
        hidden = [i + 1 for i in range(SCAN_LIMIT, len(p.weights)) if p.weights[i] > 0]
        if hidden:
            out.append(ExportIssue(
                "Mazo inicial", f"El pool «{p.name}» da peso a la(s) carta(s) #{', #'.join(map(str, hidden))}: el juego solo "
                                f"mira las primeras {SCAN_LIMIT}, nunca saldrían y el sorteo fallaría."))
        elif sum(p.weights[:SCAN_LIMIT]) < POOL_SUM:
            out.append(ExportIssue(
                "Mazo inicial", f"El pool «{p.name}» suma {sum(p.weights[:SCAN_LIMIT])} (< {POOL_SUM}): algunos sorteos "
                                f"no caerían en ninguna carta y el mazo quedaría incompleto."))
    # Factibilidad (Hall): para cada grupo de pools, sorteos <= 3 x cartas distintas alcanzables.
    sets = [_reachable(p.weights) for p in pools]
    n = len(pools)
    worst = None
    for mask in range(1, 1 << n):
        idx = [i for i in range(n) if mask >> i & 1]
        need = sum(pools[i].draws for i in idx)
        have = len(set().union(*(sets[i] for i in idx)))
        if need > COPY_LIMIT * have and (worst is None or need - COPY_LIMIT * have > worst[0]):
            worst = (need - COPY_LIMIT * have, idx, need, have)
    if worst:
        _, idx, need, have = worst
        names = ", ".join(f"«{pools[i].name}»" for i in idx)
        out.append(ExportIssue(
            "Mazo inicial", f"{names}: piden {need} cartas pero solo hay {have} cartas distintas posibles "
                            f"(máx. {COPY_LIMIT} copias cada una = {COPY_LIMIT * have}). El juego se colgaría al empezar una partida nueva."))
    return out


def deck_pool_problems(drop_db: Any) -> List[ExportIssue]:
    """Reglas del pool de mazo (Deck) de cada duelista: al menos 14 cartas distintas y nada en #721/#722."""
    out: List[ExportIssue] = []
    for d in drop_db.duelists:
        pool = d.deck_pool
        hidden = [i + 1 for i in range(SCAN_LIMIT, len(pool)) if pool[i] > 0]
        distinct = len(_reachable(pool))
        if distinct < MIN_DISTINCT_DECK:
            out.append(ExportIssue(
                "Drops", f"{d.name}: su pool de mazo (Deck) tiene {distinct} cartas distintas; necesita al menos "
                         f"{MIN_DISTINCT_DECK} (40 cartas, máx. {COPY_LIMIT} copias). El juego se colgaría al empezar el duelo."))
        if hidden:
            out.append(ExportIssue(
                "Drops", f"{d.name}: su pool de mazo (Deck) da peso a la(s) carta(s) #{', #'.join(map(str, hidden))}: el juego solo "
                         f"mira las primeras {SCAN_LIMIT} y nunca las sacaría."))
    return out


def collect_export_errors(card_db: Any = None, fusion_db: Any = None, deck_db: Any = None, drop_db: Any = None,
                          starter_deck_db: Any = None, drop_multiplier: int = 1,
                          allow_8bit_drops: bool = False) -> List[ExportIssue]:
    """Lista de problemas que bloquean la exportación (vacía = se puede exportar)."""
    issues: List[ExportIssue] = []

    # Multiplicador
    if not isinstance(drop_multiplier, int) or not (1 <= drop_multiplier <= 100):
        issues.append(ExportIssue("Motor", f"El multiplicador de drops {drop_multiplier!r} no es válido (1-100)."))

    # Cartas
    if card_db is not None:
        shown = 0
        for cid in sorted(card_db.cards):
            for p in card_value_problems(card_db.cards[cid]):
                if shown < 4 * MAX_ERRORS_PER_KIND:
                    issues.append(ExportIssue("Cartas", f"#{cid:03d} {card_db.cards[cid].name}: {p}.", cid))
                shown += 1
        if shown > 4 * MAX_ERRORS_PER_KIND:
            issues.append(ExportIssue("Cartas", f"… y {shown - 4 * MAX_ERRORS_PER_KIND} problemas más en cartas."))
        for pwd, ids in sorted(duplicate_passwords(card_db).items()):
            issues.append(ExportIssue(
                "Cartas", "contraseña " + pwd + " repetida en " + ", ".join(f"#{i:03d}" for i in ids[:6]) +
                (" …" if len(ids) > 6 else "") + ". Cada carta necesita una contraseña distinta.", ids[0]))
        try:
            for it in card_db.check_text_capacity():
                issues.append(ExportIssue("Cartas", it["msg"], it.get("card_id", 0)))
        except Exception as exc:  # pragma: no cover - defensivo
            issues.append(ExportIssue("Cartas", f"No se pudo comprobar el espacio de textos: {exc}"))

    # Pools de drop / mazo de los duelistas
    if drop_db is not None:
        issues.extend(pool_sum_problems(drop_db))
        issues.extend(deck_pool_problems(drop_db))
        if not getattr(drop_db, "is_16bit", True) and not allow_8bit_drops:
            issues.append(ExportIssue(
                "Drops", "La base usa pools de 8 bits (formato NO verificado). Solo se pueden grabar si activas "
                         "la opción en «☠ Zona de Peligro»."))

    # Mazo inicial
    if starter_deck_db is not None:
        for p in getattr(starter_deck_db, "pools", []):
            if p.total_weight <= 0:
                issues.append(ExportIssue("Mazo inicial", f"El pool «{p.name}» no tiene ninguna carta (suma 0)."))
            if not (1 <= p.draws <= 40):
                issues.append(ExportIssue("Mazo inicial", f"El pool «{p.name}» tiene {p.draws} sorteos (1-40)."))
        issues.extend(starter_deck_problems(starter_deck_db))

    # Fusiones
    if fusion_db is not None:
        bad = 0
        for (a, b), r in fusion_db.fusions.items():
            if not (1 <= a <= TOTAL_CARDS and 1 <= b <= TOTAL_CARDS and 1 <= r <= TOTAL_CARDS):
                bad += 1
        if bad:
            issues.append(ExportIssue("Fusiones", f"{bad} fusiones con cartas o resultado fuera de 1-{TOTAL_CARDS}."))

    return issues


def format_issues(issues: List[ExportIssue], limit: int = 15) -> str:
    lines = [f"• {i}" for i in issues[:limit]]
    if len(issues) > limit:
        lines.append(f"… y {len(issues) - limit} más.")
    return "\n".join(lines)
