"""
Opponent list for Yu-Gi-Oh! Forbidden Memories.

This module no longer reads or writes anything in SLUS or WA_MRG.

- WA_MRG 0x00B85000 is the EQUIP COMPATIBILITY table, not duelist decks. The real duelist
  deck is the "Deck" pool (see core.drops).
- The old "difficulty" field (39 bytes at SLUS 0x082090) was removed. Checked against the
  retail SLUS: 0x082090 is NOT a per-duelist table. It falls inside the AI parameter table
  (40 records x 9 bytes at SLUS 0x081FF0 / RAM 0x800917F0), at record 17 byte 7, so the 39
  bytes spanned the tail of Kaiba's record and the whole records of Mage Soldier, Jono 2nd,
  Teana 2nd and Ocean Mage. The build now never touches those bytes: the base's are kept.
"""

from typing import List, Optional
from core.card_data import OPPONENT_NAMES

NUM_DUELISTS = 39


class DuelistDeck:
    """One CPU duelist entry (id + name). Cards live in core.drops (Deck pool)."""

    def __init__(self, duelist_id: int):
        self.duelist_id: int = duelist_id          # 1-based (1..39)
        self.name: str = OPPONENT_NAMES[duelist_id - 1]

    def __repr__(self) -> str:
        return f"DuelistDeck({self.duelist_id}, {self.name!r})"


class DeckDatabase:
    """List of the 39 duelists. Read-only metadata: it holds nothing that is written to the disc."""

    def __init__(self):
        self.decks: List[DuelistDeck] = []

    def load_from_wa_and_exe(self, wa_bytes: bytes, exe_bytes: bytes) -> int:
        """Builds the 39 duelist entries. The arguments are unused (kept for API compatibility)."""
        self.decks = [DuelistDeck(i + 1) for i in range(NUM_DUELISTS)]
        return len(self.decks)

    def get(self, duelist_id: int) -> Optional[DuelistDeck]:
        """Return entry by 1-based duelist ID (1..39)."""
        idx = duelist_id - 1
        if 0 <= idx < len(self.decks):
            return self.decks[idx]
        return None
