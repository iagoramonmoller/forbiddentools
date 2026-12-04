"""SuiteSession: dueña de los bancos de datos, de las rutas, de los snapshots y de las opciones de motor.

Sin Tkinter. Los métodos son síncronos y pueden bloquear (leer una ISO de ~500 MB): quien los llame decide
en qué hilo. Progreso y confirmaciones llegan por callbacks; los resultados son dataclasses simples.
Los textos de mensajes siguen siendo los de la GUI original (español); la extracción a catálogos es un paso posterior.
"""
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from core.builder import DiscRecompiler
from core.card_graphics import CardGraphicsDatabase
from core.cards import CardDatabase
from core.cdrom import PS1DiscImage
from core.changelog import snapshot_from_iso, take_snapshot
from core.decks import DeckDatabase
from core.drops import DropDatabase
from core.field_spells import FieldSpellDatabase
from core.fusions import FusionDatabase
from core.gte_tables import atan_table_diff_bytes, atan_table_is_vanilla
from core.starter_deck import StarterDeckDatabase
from core.validation import ExportIssue, collect_export_errors
from services.i18n import msg


@dataclass
class EngineOptions:
    """Opciones simples que la GUI guardaba en StringVar/BooleanVar (valores crudos, como los escribe el usuario)."""
    drop_multiplier: str = "1"        # x1 = juego original (no se instala el motor)
    engine_mode: str = "suite"        # solo "suite" (x1-x100); el motor X5 original ya no se ofrece
    remove_engine: bool = False       # quitar el motor de la base (vuelve al juego original)
    starchip_bonus: str = "0"         # ZONA DE PELIGRO: parche de código
    allow_8bit: bool = False          # ZONA DE PELIGRO: pools de drop de 8 bits
    restore_atan_table: bool = False  # restaurar tabla atan vanilla al compilar
    import_cpu_ai: bool = False       # usar el ejecutable del mod importado como base del build


@dataclass
class LoadBaseResult:
    path: str
    card_count: int
    fusion_count: int
    drop_count: int
    starter_count: int
    atan_ok: bool
    atan_bad_bytes: int


@dataclass
class ImportModResult:
    path: str
    fusion_count: int
    drop_count: int
    starter_count: int
    drop_is_16bit: bool
    atan_ok: bool
    atan_bad_bytes: int


def locate_exe_wa(disc: PS1DiscImage):
    """Claves (ejecutable SLUS/SLES/SLPM, WA_MRG.MRG) dentro de la tabla de archivos del disco."""
    slus_key = None
    wa_key = None
    for k in disc.file_table:
        if "SLUS_" in k.upper() or "SLES_" in k.upper() or "SLPM_" in k.upper():
            slus_key = k
        elif "WA_MRG.MRG" in k.upper():
            wa_key = k
    return slus_key or "SLUS_014.11", wa_key or "DATA/WA_MRG.MRG"


class SuiteSession:
    def __init__(self):
        self.card_db = CardDatabase()
        self.fusion_db = FusionDatabase()
        self.deck_db = DeckDatabase()
        self.drop_db = DropDatabase()
        self.starter_deck_db = StarterDeckDatabase()
        self.graphics_db = CardGraphicsDatabase()
        self.field_spells_db = FieldSpellDatabase()
        self.base_iso_path = ""
        self.imported_mod_path = ""
        self.baseline_snapshot = None   # estado al cargar la ISO; base del changelog
        self.original_snapshot = None   # ISO original SLUS-01411 (se carga a mano en cada sesión)
        self.original_iso_name = ""
        self.options = EngineOptions()

    # ------------------------------------------------------------------
    # Carga de imágenes
    # ------------------------------------------------------------------
    def current_snapshot(self):
        return take_snapshot(
            card_db=self.card_db, fusion_db=self.fusion_db, deck_db=self.deck_db,
            drop_db=self.drop_db, starter_deck_db=self.starter_deck_db,
            graphics_db=self.graphics_db, field_spells_db=self.field_spells_db)

    def load_base(self, path: str, log_cb: Optional[Callable[[str], None]] = None) -> LoadBaseResult:
        """Carga la ISO base en los bancos y toma el snapshot de referencia del changelog."""
        if log_cb:
            log_cb(msg("session.load_base", path=path))
        iso = PS1DiscImage(path)
        slus_key, wa_key = locate_exe_wa(iso)
        exe_bytes = iso.extract_file(slus_key)
        wa_bytes = iso.extract_file(wa_key)

        c_count = self.card_db.load_from_exe_and_wa(exe_bytes, wa_bytes)
        f_count = self.fusion_db.load_from_wa(wa_bytes)
        self.deck_db.load_from_wa_and_exe(wa_bytes, exe_bytes)
        d_count = self.drop_db.load_from_wa(wa_bytes, exe_bytes)
        s_count = self.starter_deck_db.load_from_wa(wa_bytes)
        self.graphics_db.set_wa_data(wa_bytes)
        atan_ok = atan_table_is_vanilla(exe_bytes)
        atan_bad = 0 if atan_ok else atan_table_diff_bytes(exe_bytes)

        self.base_iso_path = path
        # Foto del estado recién cargado: el changelog se calcula contra ella.
        self.baseline_snapshot = self.current_snapshot()
        return LoadBaseResult(path, c_count, f_count, d_count, s_count, atan_ok, atan_bad)

    def read_original(self, path: str):
        """Lee la ISO original como snapshot (no cambia el estado de la sesión)."""
        return snapshot_from_iso(path)

    def apply_original(self, snapshot, path: str):
        self.original_snapshot = snapshot
        self.original_iso_name = os.path.basename(path)

    def load_original(self, path: str):
        snap = self.read_original(path)
        self.apply_original(snap, path)
        return snap

    def import_mod(self, path: str) -> ImportModResult:
        """Importa cartas, fusiones, drops, mazo inicial y arte del mod a los bancos (no escribe ninguna ISO)."""
        mod_disc = PS1DiscImage(path)
        slus_key, wa_key = locate_exe_wa(mod_disc)
        mod_exe = mod_disc.extract_file(slus_key)
        mod_wa = mod_disc.extract_file(wa_key)
        mod_atan_ok = atan_table_is_vanilla(mod_exe)
        mod_atan_bad = 0 if mod_atan_ok else atan_table_diff_bytes(mod_exe)

        self.card_db.import_cards_from_mod(mod_exe, mod_wa)
        f_count = self.fusion_db.import_from_mod_wa(mod_wa)
        drop_count = self.drop_db.import_from_mod(mod_wa, mod_exe)
        s_count = self.starter_deck_db.import_from_mod(mod_wa, mod_exe)
        self.graphics_db.set_wa_data(mod_wa)
        self.imported_mod_path = path
        return ImportModResult(path, f_count, drop_count, s_count, bool(self.drop_db.is_16bit),
                               mod_atan_ok, mod_atan_bad)

    # ------------------------------------------------------------------
    # Opciones de motor / validación de exportación
    # ------------------------------------------------------------------
    def engine_multiplier(self) -> int:
        """Multiplicador efectivo para validar (0 = valor no numérico)."""
        o = self.options
        try:
            mult = int(str(o.drop_multiplier).strip())
        except ValueError:
            mult = 0
        if o.engine_mode == "x5":
            mult = 5
        if o.remove_engine:
            mult = 1
        return mult

    def starchip_bonus_value(self) -> Optional[int]:
        raw = str(self.options.starchip_bonus).strip() or "0"
        if not raw.isdigit() or int(raw) > 0x7FFF:
            return None
        return int(raw)

    def collect_export_errors(self) -> List[ExportIssue]:
        errors = list(collect_export_errors(
            card_db=self.card_db, fusion_db=self.fusion_db, deck_db=self.deck_db, drop_db=self.drop_db,
            starter_deck_db=self.starter_deck_db, drop_multiplier=self.engine_multiplier(),
            allow_8bit_drops=bool(self.options.allow_8bit)))
        if self.starchip_bonus_value() is None:
            errors.append(ExportIssue(msg("session.section_danger"), msg("session.starchip_bonus_range")))
        return errors

    def check_export(self) -> List[ExportIssue]:
        """Errores bloqueantes actuales (vacía si no hay cartas cargadas o se puede exportar)."""
        if not self.card_db.cards:
            return []
        try:
            return self.collect_export_errors()
        except Exception as exc:
            return [ExportIssue(msg("session.section_validation"), msg("session.validate_error", exc=exc))]

    # ------------------------------------------------------------------
    # Compilación
    # ------------------------------------------------------------------
    def base_ready(self) -> bool:
        return bool(self.base_iso_path) and os.path.isfile(self.base_iso_path)

    def default_output_name(self) -> str:
        return f"YGO_FM_Modded_Drop{self.options.drop_multiplier}.iso"

    def default_output_path(self) -> str:
        return os.path.join(os.path.dirname(self.base_iso_path), self.default_output_name())

    def compile_drop_multiplier(self) -> int:
        try:
            return int(self.options.drop_multiplier)
        except ValueError:
            return 100

    @staticmethod
    def compose_build_notes(user_notes: str, restore_events: List[str]) -> str:
        notes = user_notes or ""
        if restore_events:
            ev = msg("session.compose_build_notes", events="\n".join(f"- {e}" for e in restore_events))
            notes = (notes + "\n\n" + ev) if notes else ev
        return notes

    def build_params(self, out_path: str, *, progress_cb=None, warning_cb=None, build_notes: str = "",
                     extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """kwargs de DiscRecompiler.build para esta sesión. `extra` aporta lo que no es de la sesión (pantalla inicial)."""
        o = self.options
        params = dict(
            base_disc_path=self.base_iso_path,
            output_image_path=out_path,
            card_db=self.card_db,
            fusion_db=self.fusion_db,
            deck_db=self.deck_db,
            drop_db=self.drop_db,
            starter_deck_db=self.starter_deck_db,
            graphics_db=self.graphics_db,
            field_spells_db=self.field_spells_db,
            mod_disc_path=self.imported_mod_path if o.import_cpu_ai else None,
            drop_multiplier=self.compile_drop_multiplier(),
            progress_cb=progress_cb,
            warning_cb=warning_cb,
            baseline_snapshot=self.baseline_snapshot,
            build_notes=build_notes,
            original_snapshot=self.original_snapshot,
            restore_atan_table=o.restore_atan_table,
            starchip_bonus=self.starchip_bonus_value() or 0,
            engine_mode=o.engine_mode,
            remove_engine=bool(o.remove_engine),
            allow_8bit_drops=bool(o.allow_8bit),
        )
        params.update(extra or {})
        return params

    def build(self, out_path: str, **kw):
        """Compila la ISO (bloqueante). Devuelve el DiscRecompilerResult."""
        return DiscRecompiler.build(**self.build_params(out_path, **kw))
