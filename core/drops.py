"""
Drop Tables Database and Probability Engine for Yu-Gi-Oh! Forbidden Memories.

Handles reading, modifying, calculating probabilities, normalizing, and saving
the four 722-entry probability pools stored per opponent in WA_MRG.MRG:

  * Deck    - the opponent's DECK pool (cards the AI draws its 40-card deck from).
              This is NOT a drop; it lives in the opponent/deck view of the suite.
  * SA-POW  - drops for S/A rank, POW victory
  * BCD     - drops for B/C/D rank (a single pool, no POW/TEC split)
  * SA-TEC  - drops for S/A rank, TEC victory

Memory order (16-bit layout, which is the vanilla SLUS-01411 layout) is
Deck, SA-POW, BCD, SA-TEC.  Verified against sg4e/YGOFM-gamedata (exact match on
all 39 duelists) and against Yugipedia's Heishin page (Deck pool).
The 8-bit layout (lbu at SLUS 0x012058) is NOT verified: it is read with the same
slot order but flagged via DropDatabase.layout_verified / layout_warnings.
"""

import struct
from typing import Dict, List, Optional, Tuple
from core.card_data import OPPONENT_NAMES, CARD_NAMES, get_card_name

# Offset in WA_MRG.MRG where drop tables begin
DROP_TABLE_BASE   = 0x00E9B000
DUELIST_STRIDE     = 0x1800        # 6,144 bytes (3 sectors) per duelist
NUM_DUELISTS       = 39
CARDS_PER_POOL     = 722
POOL_TARGET_SUM    = 2048          # RNG rolls 0..2047 (mod 2048)

# Pool that holds the opponent's DECK (not a drop). Kept separate from drop pools.
DECK_POOL_NAME = "Deck"

# The 3 real drop pools (S/A POW, B/C/D, S/A TEC). There is no BCD-POW / BCD-TEC split.
POOL_NAMES = ["SA-POW", "BCD", "SA-TEC"]

# All pools stored per duelist, in memory order.
STORED_POOL_NAMES = [DECK_POOL_NAME] + POOL_NAMES

# Pool offsets relative to duelist base (base = DROP_TABLE_BASE + duelist_idx * DUELIST_STRIDE)
# 16-bit format (2 bytes per card, uint16 LE). VERIFIED (vanilla SLUS-01411 uses this).
OFFSETS_16BIT = {
    DECK_POOL_NAME: 0x0000,
    "SA-POW":       0x05B4,   # +1460
    "BCD":          0x0B68,   # +2920
    "SA-TEC":       0x111C,   # +4380
}

# 8-bit format (1 byte per card). UNVERIFIED: no known 8-bit image to check the slot
# order against. Same slot order assumed; callers must show DropDatabase.layout_warnings.
OFFSETS_8BIT = {
    DECK_POOL_NAME: 0x0000,
    "SA-POW":       0x02D2,   # +722
    "BCD":          0x05B4,   # +1460
    "SA-TEC":       0x0886,   # +2182
}

# Calificaciones details for UI / Documentation
RANK_INFO = {
    "SA-POW": {
        "title": "S/A POW (Poder Absoluto)",
        "badge": "S/A POW",
        "description": "Rango S o A con victoria 'POW' (ofensiva: pocos turnos, daño directo).",
        "color": "#FF4444"
    },
    "BCD": {
        "title": "B/C/D (Rango regular)",
        "badge": "B/C/D",
        "description": "Rango B, C o D. Es un único pool: no distingue entre victoria POW y TEC.",
        "color": "#FF8844"
    },
    "SA-TEC": {
        "title": "S/A TEC (Técnica Suprema)",
        "badge": "S/A TEC",
        "description": "Rango S o A con victoria 'TEC' (técnica: fusiones, magias/trampas, deck-out).",
        "color": "#00D2FF"
    }
}

DECK_INFO = {
    "title": "Mazo del duelista (Deck)",
    "description": "Pool del que la IA saca las cartas de su mazo (2048 puntos). No es un drop.",
}


class DuelistDrops:
    """
    Pools of one CPU opponent.

    `pools`     -> the three DROP pools (SA-POW, BCD, SA-TEC).
    `deck_pool` -> the opponent's DECK pool. Kept apart on purpose: drop edits and
                   equalizers never touch it.
    Methods accept pool_name == "Deck" to address the deck pool explicitly.
    """

    def __init__(self, duelist_id: int):
        self.duelist_id: int = duelist_id  # 1-based (1..39)
        self.name: str = OPPONENT_NAMES[duelist_id - 1]
        # Drop pools: pool_name -> list of 722 weights (card 1 at index 0)
        self.pools: Dict[str, List[int]] = {
            p: [0] * CARDS_PER_POOL for p in POOL_NAMES
        }
        # Deck pool (722 weights, sum 2048)
        self.deck_pool: List[int] = [0] * CARDS_PER_POOL

    def _pool(self, pool_name: str) -> Optional[List[int]]:
        if pool_name == DECK_POOL_NAME:
            return self.deck_pool
        return self.pools.get(pool_name)

    def get_pool_sum(self, pool_name: str) -> int:
        """Returns the sum of all weights in the pool (should be 2048)."""
        return sum(self._pool(pool_name) or [])

    def get_card_weight(self, pool_name: str, card_id: int) -> int:
        """Returns the weight of a card (0..2048) in the given pool."""
        pool = self._pool(pool_name)
        if pool is not None and 1 <= card_id <= CARDS_PER_POOL:
            return pool[card_id - 1]
        return 0

    def get_card_percentage(self, pool_name: str, card_id: int) -> float:
        """Returns the exact probability percentage (weight / 2048 * 100%)."""
        w = self.get_card_weight(pool_name, card_id)
        return (w / float(POOL_TARGET_SUM)) * 100.0

    def set_card_weight(self, pool_name: str, card_id: int, new_weight: int) -> None:
        """Sets the weight of a card in the given pool."""
        pool = self._pool(pool_name)
        if pool is not None and 1 <= card_id <= CARDS_PER_POOL:
            pool[card_id - 1] = max(0, min(POOL_TARGET_SUM, new_weight))

    def add_cards_scaled(self, pool_name: str, new_weights: Dict[int, int]) -> int:
        """
        Añade cartas (peso 0 en el pool) con el peso pedido y reduce PROPORCIONALMENTE el
        resto de cartas del pool para que la suma vuelva a ser exactamente 2048.
        Las cartas que ya estaban conservan peso >= 1. Si lo pedido no cabe, los pesos
        nuevos se recortan. Cartas que ya tenían peso > 0 en el pool se ignoran.
        Devuelve cuántas se añadieron. Solo pools de drop (nunca Deck).
        """
        pool = self.pools.get(pool_name)
        if pool is None:
            return 0
        add = {c: max(1, int(w)) for c, w in new_weights.items()
               if 1 <= c <= CARDS_PER_POOL and pool[c - 1] == 0}
        if not add:
            return 0
        old_idx = [i for i, w in enumerate(pool) if w > 0]
        budget = POOL_TARGET_SUM - len(old_idx)   # deja >= 1 por cada carta existente
        if len(add) > budget:
            add = dict(list(add.items())[:max(0, budget)])
        tot = sum(add.values())
        if tot > budget:
            add = {c: max(1, w * budget // tot) for c, w in add.items()}
            while sum(add.values()) > budget:
                k = max(add, key=lambda c: add[c])
                add[k] -= 1
        if not add:
            return 0
        remaining = POOL_TARGET_SUM - sum(add.values())
        if old_idx:
            old_sum = sum(pool[i] for i in old_idx)
            scaled = {i: max(1, int(round(pool[i] * remaining / float(old_sum)))) for i in old_idx}
            diff = remaining - sum(scaled.values())
            order = sorted(old_idx, key=lambda i: -scaled[i])
            k = 0
            while diff != 0 and k < 100000:
                i = order[k % len(order)]
                step = 1 if diff > 0 else -1
                if scaled[i] + step >= 1:
                    scaled[i] += step
                    diff -= step
                k += 1
            for i, w in scaled.items():
                pool[i] = w
        else:
            # pool vacío: las nuevas se reparten los 2048 proporcionalmente
            tot = sum(add.values())
            add = {c: max(1, w * POOL_TARGET_SUM // tot) for c, w in add.items()}
            add[max(add, key=lambda c: add[c])] += POOL_TARGET_SUM - sum(add.values())
        for c, w in add.items():
            pool[c - 1] = w
        return len(add)

    def get_active_drops(self, pool_name: str) -> List[Tuple[int, str, int, float]]:
        """
        Returns list of (card_id, card_name, weight, percentage)
        for all cards with weight > 0 in this pool, sorted descending by weight.
        """
        drops = []
        pool = self._pool(pool_name)
        if pool is None:
            return drops
        for idx, weight in enumerate(pool):
            if weight > 0:
                cid = idx + 1
                name = get_card_name(cid)
                pct = (weight / float(POOL_TARGET_SUM)) * 100.0
                drops.append((cid, name, weight, pct))
        drops.sort(key=lambda x: (x[2], x[0]), reverse=True)
        return drops

    def get_active_deck(self) -> List[Tuple[int, str, int, float]]:
        """Same as get_active_drops, for the Deck pool."""
        return self.get_active_drops(DECK_POOL_NAME)

    def normalize_pool(self, pool_name: str) -> bool:
        """
        Auto-balances the pool weights so their total sum is exactly 2048.
        Preserves non-zero relative proportions.
        """
        pool = self._pool(pool_name)
        if pool is None:
            return False
        curr_sum = sum(pool)
        if curr_sum == 0:
            return False
        if curr_sum == POOL_TARGET_SUM:
            return True

        # Scale non-zero items
        non_zeros = [(i, w) for i, w in enumerate(pool) if w > 0]
        if not non_zeros:
            return False

        new_weights = [0] * CARDS_PER_POOL
        accum = 0
        for i, (idx, w) in enumerate(non_zeros):
            scaled = int(round((w * POOL_TARGET_SUM) / float(curr_sum)))
            if scaled < 1:
                scaled = 1
            new_weights[idx] = scaled
            accum += scaled

        # Adjust difference on the highest weight item
        diff = POOL_TARGET_SUM - accum
        if diff != 0:
            best_idx = max(non_zeros, key=lambda x: x[1])[0]
            new_weights[best_idx] = max(1, new_weights[best_idx] + diff)

        pool[:] = new_weights
        return True

    # ------------------------------------------------------------------
    # Igualadores de drops (categorías, TEC/POW y pesos)
    # SOLO tocan los pools de DROP. Nunca el pool Deck.
    # ------------------------------------------------------------------

    # SA-POW <-> SA-TEC comparten cartas. BCD es un único pool (no tiene par).
    TEC_POW_PAIRS = (("SA-POW", "SA-TEC"),)

    def _merge_pools(self, pool_names) -> int:
        """
        Une las cartas (peso > 0) de `pool_names` en cada uno de esos pools.
        Las cartas que ya estaban conservan su peso; las que se añaden entran con
        el MAYOR peso que tenían en los otros pools. Cada pool se renormaliza
        luego a 2048 (proporcional). Devuelve cuántas cartas se añadieron en total.
        Solo acepta pools de drop (el pool Deck se ignora).
        """
        names = [n for n in pool_names if n in self.pools]
        union = {}
        for n in names:
            for i, w in enumerate(self.pools[n]):
                if w > 0:
                    union[i] = max(union.get(i, 0), w)
        added = 0
        for n in names:
            pool = self.pools[n]
            changed = False
            for i, w in union.items():
                if pool[i] == 0:
                    pool[i] = w
                    added += 1
                    changed = True
            if changed:
                self.normalize_pool(n)
        return added

    def equalize_categories(self) -> int:
        """Lista unificada: los 3 pools de drop pasan a contener todas las cartas que el duelista dropea."""
        return self._merge_pools(POOL_NAMES)

    def equalize_tec_pow(self) -> int:
        """SA-POW <-> SA-TEC comparten cartas (BCD no se toca: es un único pool)."""
        return sum(self._merge_pools(pair) for pair in self.TEC_POW_PAIRS)

    def equalize_weights(self, pool_name: str) -> int:
        """
        Reparte 2048 a partes iguales entre las cartas con peso > 0 de un pool.
        El resto (2048 % N) se suma de a +1 a las cartas de menor ID (determinista),
        así el pool suma exactamente 2048. Devuelve N (0 si el pool está vacío).
        Acepta cualquier pool, incluido Deck, solo si se pide explícitamente.
        """
        pool = self._pool(pool_name)
        if not pool:
            return 0
        idxs = [i for i, w in enumerate(pool) if w > 0]
        n = len(idxs)
        if n == 0:
            return 0
        base, rem = divmod(POOL_TARGET_SUM, n)
        for k, i in enumerate(idxs):
            pool[i] = base + (1 if k < rem else 0)
        return n

    def deck_card_ids(self) -> List[int]:
        """IDs (ascendentes) de las cartas distintas del mazo del duelista (peso > 0 en el pool Deck)."""
        return [i + 1 for i, w in enumerate(self.deck_pool) if w > 0]

    def align_pool_to_deck(self, pool_name: str) -> int:
        """
        REEMPLAZA el contenido de un pool de DROP por las cartas del mazo del propio duelista, con peso igual:
        N cartas distintas -> 2048 // N cada una y el resto (2048 % N) de a +1 a las de menor ID, así el pool suma 2048.
        Mazo vacío: no toca nada y devuelve 0. Nunca modifica el pool Deck; solo acepta pools de drop.
        """
        if pool_name not in self.pools:
            return 0
        ids = self.deck_card_ids()
        n = len(ids)
        if n == 0:
            return 0
        base, rem = divmod(POOL_TARGET_SUM, n)
        pool = [0] * CARDS_PER_POOL
        for k, cid in enumerate(ids):
            pool[cid - 1] = base + (1 if k < rem else 0)
        self.pools[pool_name] = pool
        return n


class DropDatabase:
    """
    Complete Database of drops for all 39 duelists.
    Handles reading and writing from/to WA_MRG.MRG and mod format auto-detection.
    """

    def __init__(self):
        self.duelists: List[DuelistDrops] = [DuelistDrops(i + 1) for i in range(NUM_DUELISTS)]
        self.is_16bit: bool = False
        # False when the pool slot order could not be verified (8-bit layouts) or
        # the data failed sanity checks. The UI must warn instead of mislabeling.
        self.layout_verified: bool = True
        self.layout_warnings: List[str] = []

    def get_duelist(self, duelist_id: int) -> Optional[DuelistDrops]:
        """Returns DuelistDrops by 1-based ID (1..39)."""
        if 1 <= duelist_id <= NUM_DUELISTS:
            return self.duelists[duelist_id - 1]
        return None

    # ------------------------------------------------------------------
    # Format Detection and Loading
    # ------------------------------------------------------------------

    @staticmethod
    def detect_format(wa_bytes: bytes, exe_bytes: Optional[bytes] = None) -> bool:
        """
        Detects whether the pool tables are 16-bit (vanilla SLUS-01411 and the mods checked) or 8-bit (unverified layout).
        Returns True for 16-bit, False for 8-bit.
        """
        # 1. Check SLUS instruction at 0x012058 if available
        if exe_bytes and len(exe_bytes) >= 0x01205C:
            inst = struct.unpack_from('<I', exe_bytes, 0x012058)[0]
            if inst == 0x96020000:  # lhu $v0, 0($s0)
                return True
            if inst == 0x92020000:  # lbu $v0, 0($s0)
                return False

        # 2. Check WA_MRG data directly at Simon Muran's block (0xE9B000)
        if len(wa_bytes) >= DROP_TABLE_BASE + CARDS_PER_POOL * 2:
            words = [
                struct.unpack_from('<H', wa_bytes, DROP_TABLE_BASE + i * 2)[0]
                for i in range(CARDS_PER_POOL)
            ]
            if sum(words) == POOL_TARGET_SUM:
                return True

        return False

    def load_from_wa(self, wa_bytes: bytes, exe_bytes: Optional[bytes] = None) -> int:
        """
        Parses all 39 duelists (Deck pool + 3 drop pools) from WA_MRG.MRG.
        Returns the number of duelists loaded. Sets layout_verified/layout_warnings.
        """
        self.is_16bit = self.detect_format(wa_bytes, exe_bytes)
        offsets = OFFSETS_16BIT if self.is_16bit else OFFSETS_8BIT
        self.layout_verified = True
        self.layout_warnings = []

        loaded = 0
        bad_sums = 0
        for d_idx in range(NUM_DUELISTS):
            duelist = self.duelists[d_idx]
            base = DROP_TABLE_BASE + d_idx * DUELIST_STRIDE

            if base + DUELIST_STRIDE > len(wa_bytes):
                break

            for pool_name, rel_off in offsets.items():
                p_off = base + rel_off
                if self.is_16bit:
                    weights = [
                        struct.unpack_from('<H', wa_bytes, p_off + i * 2)[0]
                        for i in range(CARDS_PER_POOL)
                    ]
                else:
                    weights = [
                        int(wa_bytes[p_off + i])
                        for i in range(CARDS_PER_POOL)
                    ]
                if pool_name == DECK_POOL_NAME:
                    duelist.deck_pool = weights
                else:
                    duelist.pools[pool_name] = weights
                if sum(weights) != POOL_TARGET_SUM:
                    bad_sums += 1

            loaded += 1

        if not self.is_16bit:
            self.layout_verified = False
            self.layout_warnings.append(
                "Formato de pools de 8 bits: el orden de los pools (Deck, SA-POW, BCD, SA-TEC) "
                "NO está verificado para esta imagen. Revisa los nombres antes de editar."
            )
        if bad_sums:
            self.layout_verified = False
            self.layout_warnings.append(
                f"{bad_sums} pool(s) no suman 2048: la tabla de drops/mazo de esta imagen no sigue "
                "el layout conocido. Los nombres de los pools pueden no ser fiables."
            )

        return loaded

    # ------------------------------------------------------------------
    # Saving to WA_MRG (all 7 arenas)
    # ------------------------------------------------------------------

    def save_to_wa(self, wa_bytes: bytearray) -> int:
        """
        Serializes all 39 duelists (Deck pool + 3 drop pools) into WA_MRG.MRG.
        Returns the number of arenas updated.
        """
        offsets = OFFSETS_16BIT if self.is_16bit else OFFSETS_8BIT
        arenas_updated = 0

        # In Yu-Gi-Oh Forbidden Memories, drop tables are located at DROP_TABLE_BASE.
        # Arena stride check: the main drop table is at 0x00E9B000.
        # We write to arena 0 and replicate to any subsequent arena copies if present.
        for d_idx in range(NUM_DUELISTS):
            duelist = self.duelists[d_idx]
            base = DROP_TABLE_BASE + d_idx * DUELIST_STRIDE
            if base + DUELIST_STRIDE > len(wa_bytes):
                break

            for pool_name, rel_off in offsets.items():
                p_off = base + rel_off
                weights = duelist.deck_pool if pool_name == DECK_POOL_NAME else duelist.pools[pool_name]

                if self.is_16bit:
                    for i, w in enumerate(weights):
                        struct.pack_into('<H', wa_bytes, p_off + i * 2, max(0, min(POOL_TARGET_SUM, w)))
                else:
                    for i, w in enumerate(weights):
                        wa_bytes[p_off + i] = max(0, min(255, w))

        arenas_updated += 1
        return arenas_updated

    def cards_without_drop(self) -> List[int]:
        """IDs (1..722) sin peso > 0 en ningún pool de DROP (SA-POW, BCD, SA-TEC) de ningún duelista.
        El pool Deck no cuenta: una carta que solo está en mazos sigue sin ser dropeable."""
        have = set()
        for d in self.duelists:
            for p in POOL_NAMES:
                for i, w in enumerate(d.pools[p]):
                    if w > 0:
                        have.add(i + 1)
        return [c for c in range(1, CARDS_PER_POOL + 1) if c not in have]

    # ------------------------------------------------------------------
    # Reverse Card Search ("¿Quién da esta carta?")
    # ------------------------------------------------------------------

    def search_card_drops(self, card_id: int) -> List[Dict]:
        """
        Searches all 39 duelists and the 3 DROP pools (never the Deck pool) to find who drops the card,
        with what weight, percentage, and required rank.
        Returns sorted list of match dictionaries.
        """
        results = []
        if not (1 <= card_id <= CARDS_PER_POOL):
            return results

        card_name = get_card_name(card_id)

        for duelist in self.duelists:
            for pool_name in POOL_NAMES:
                weight = duelist.get_card_weight(pool_name, card_id)
                if weight > 0:
                    pct = (weight / float(POOL_TARGET_SUM)) * 100.0
                    results.append({
                        "duelist_id": duelist.duelist_id,
                        "duelist_name": duelist.name,
                        "pool_name": pool_name,
                        "rank_title": RANK_INFO[pool_name]["title"],
                        "rank_badge": RANK_INFO[pool_name]["badge"],
                        "weight": weight,
                        "percentage": pct,
                        "probability_str": f"{weight} / {POOL_TARGET_SUM} ({pct:.2f}%)",
                        "card_id": card_id,
                        "card_name": card_name
                    })

        # Sort descending by percentage
        results.sort(key=lambda x: x["percentage"], reverse=True)
        return results

    # ------------------------------------------------------------------
    # Import Drops from Mod
    # ------------------------------------------------------------------

    def import_deck_from_mod(self, mod_wa: bytes, mod_exe: Optional[bytes] = None) -> int:
        """Imports ONLY the Deck pools (the duelists' real decks) from a mod. Drops are untouched."""
        mod_db = DropDatabase()
        loaded = mod_db.load_from_wa(mod_wa, mod_exe)
        if loaded > 0:
            for d_idx in range(min(len(self.duelists), len(mod_db.duelists))):
                self.duelists[d_idx].deck_pool = list(mod_db.duelists[d_idx].deck_pool)
        return loaded

    def import_from_mod(self, mod_wa: bytes, mod_exe: Optional[bytes] = None,
                        include_deck: bool = True) -> int:
        """
        Imports pools from a mod ISO/BIN into this database.
        Detects the mod's format (8-bit or 16-bit) and maps cards cleanly.
        include_deck=False imports ONLY the 3 drop pools and leaves the Deck pool alone.
        Returns number of duelists imported.
        """
        mod_db = DropDatabase()
        loaded = mod_db.load_from_wa(mod_wa, mod_exe)
        if loaded > 0:
            for d_idx in range(min(len(self.duelists), len(mod_db.duelists))):
                src = mod_db.duelists[d_idx]
                dst = self.duelists[d_idx]
                for p_name in POOL_NAMES:
                    dst.pools[p_name] = list(src.pools[p_name])
                if include_deck:
                    dst.deck_pool = list(src.deck_pool)
            self.is_16bit = mod_db.is_16bit
            self.layout_verified = mod_db.layout_verified
            self.layout_warnings = list(mod_db.layout_warnings)
        return loaded
