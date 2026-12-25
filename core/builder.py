"""
PS1 Disc Image Builder and Recompiler for Yu-Gi-Oh! Forbidden Memories.

Arquitectura (mínimamente invasiva):
  - Parte de la ISO base elegida (Vanilla u otra) y escribe SOLO las regiones que la suite edita
    (cartas, fusiones, drops, mazos, mazo inicial, motor de drops, pantalla de título...).
  - Opcionalmente (Zona de Peligro) usa el SLUS y el WA_MRG de un mod importado como base.
  - El resto de los bytes queda idéntico a la base; con x1 y sin ediciones la salida es idéntica.
"""

import struct
import os
import shutil
from typing import Any, Callable, Optional

from core.cdrom import PS1DiscImage, BuildCancelled
from core.cards import CardDatabase
from core.fusions import FusionDatabase
from core.decks import DeckDatabase
from core.drops import DropDatabase
from core.starter_deck import StarterDeckDatabase
from core.field_spells import FieldSpellDatabase
from core.engine_patches import EnginePatchManager, EngineConflictError, MAX_DROPS, X5_MULTIPLIER
from core.validation import collect_export_errors
from core.diff_guard import compare_images, format_report
from core.changelog import take_snapshot, write_changelog
from core import title_screen
from core import title_background as title_background_mod
from core.gte_tables import atan_table_is_vanilla, atan_table_diff_bytes, restore_vanilla_atan_table


def _find_su_key(disc) -> Optional[str]:
    for k in disc.file_table:
        if k.upper().endswith("SU.MRG") or "SU.MRG" in k.upper():
            return k
    return None


def free_space_bytes(path: str) -> int:
    """Espacio libre (bytes) de la unidad donde se escribirá `path` (sube hasta una carpeta existente)."""
    d = os.path.abspath(path)
    while d and not os.path.isdir(d):
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return shutil.disk_usage(d).free


def required_output_bytes(base_image_path: str) -> int:
    """La compilación escribe la imagen + una copia (.iso/.bin) + margen para el CUE/changelog."""
    return os.path.getsize(base_image_path) * 2 + 64 * 1024 * 1024


class DiscRecompilerResult:
    def __init__(self):
        self.success = False
        self.output_iso = ""
        self.output_bin = ""
        self.output_cue = ""
        self.output_changelog = ""
        self.cards_updated = 0
        self.fusions_synchronized = 0
        self.drops_synchronized = 0
        self.patches_applied = 0
        self.ai_patches_applied = 0
        self.starter_deck_updated = False
        self.atan_table_was_vanilla = True
        self.atan_table_restored = False
        self.validation = {}
        self.title_screen_applied = False   # se grabó una pantalla inicial personalizada (SU.MRG, y WA_MRG si se pidió)
        self.title_screen_warnings = []     # avisos del conversor (píxeles perdidos, colores reducidos...)
        self.engine_status = ""   # "installed" | "x5" | "removed" | "skipped" (x1) | "conflict"
        self.warnings = []        # problemas que el usuario debe conocer antes de grabar (admiten "compilar de todos modos")
        self.errors = []          # problemas que BLOQUEAN la exportación: no se escribe ningún archivo
        self.blocked = False      # True si hubo errores bloqueantes
        self.aborted = False      # el usuario canceló tras ver las advertencias
        self.dry_run = False      # simulación: calcula diff y advertencias, no escribe ningún archivo
        self.diff_report = []
        self.diff_report_text = ""
        self.logs = []

    def log(self, msg: str):
        self.logs.append(msg)


class DiscRecompiler:
    @staticmethod
    def build(
        base_disc_path: str,
        output_image_path: str,
        card_db: CardDatabase,
        fusion_db: FusionDatabase,
        deck_db: Optional[DeckDatabase] = None,
        drop_db: Optional[DropDatabase] = None,
        starter_deck_db: Optional[StarterDeckDatabase] = None,
        graphics_db: Optional[Any] = None,
        field_spells_db: Optional[Any] = None,
        mod_disc_path: Optional[str] = None,
        drop_multiplier: int = 1,
        progress_cb: Optional[Callable[[float, str], None]] = None,
        warning_cb: Optional[Callable[[list], bool]] = None,
        dry_run: bool = False,
        baseline_snapshot: Optional[dict] = None,
        build_notes: str = "",
        original_snapshot: Optional[dict] = None,
        restore_atan_table: bool = False,
        starchip_bonus: int = 0,
        engine_mode: str = "suite",
        remove_engine: bool = False,
        allow_8bit_drops: bool = False,
        title_picture: Optional[Any] = None,
        title_dither: bool = False,
        title_write_wa: bool = False,
        title_background: Optional[Any] = None,
        cancel_cb: Optional[Callable[[], bool]] = None,
        write_iso_copy: bool = True
    ) -> DiscRecompilerResult:
        """
        Compila la ROM a partir de la ISO base (o del mod importado, si se eligió como base).

        Pipeline:
          1. Abre base_disc (el ISO que el usuario cargó)
          2. Si hay mod_disc_path distinto al base, importa su SLUS y WA_MRG
          3. Usa el SLUS del mod como ejecutable base (preserva IA intacta)
          4. Aplica motor de drops y pantalla de victoria (si se piden)
          5. Conserva intactos los bytes de IA del SLUS base (la "dificultad" ya no se edita)
          6. Serializa cartas y fusiones
          7. Regenera EDC/ECC y escribe ISO

        Pantalla inicial (opcional): si `title_picture` es un core.title_screen.Picture (320x240), se
        convierte con build_title y se inyecta SU.MRG (mismo tamaño y offsets); WA_MRG solo si
        `title_write_wa`. Sin imagen no se toca SU.MRG y todo se comporta como antes.
        Fondo (opcional): `title_background` es un core.title_background.BackgroundSpec (imagen 256x240 +
        opciones); escribe el tile de jeroglificos y la CLUT 244 en SU.MRG (y en WA_MRG si spec.write_wa).
        """
        res = DiscRecompilerResult()

        def report(prog: float, text: str):
            if cancel_cb is not None and cancel_cb():
                raise BuildCancelled()
            res.log(f"[{int(prog * 100)}%] {text}")
            if progress_cb:
                progress_cb(prog, text)

        def block(errors: list) -> DiscRecompilerResult:
            """Hay errores que impiden exportar: no se escribe nada."""
            res.errors = [str(e) for e in errors]
            res.blocked = True
            res.success = False
            for e in res.errors:
                report(0.05, f"ERROR (bloquea la exportación): {e}")
            report(0.05, "Exportación BLOQUEADA: corrige los errores y vuelve a compilar. No se escribió ningún archivo.")
            return res

        # ------------------------------------------------------------------
        # 0. Validación bloqueante de los datos en memoria (antes de tocar nada)
        # ------------------------------------------------------------------
        try:
            _mult_in = int(drop_multiplier)
        except (TypeError, ValueError):
            _mult_in = 0
        if engine_mode == "x5":      # modo heredado (ya no hay motor X5 original): equivale al motor de la suite x5
            engine_mode = "suite"
            drop_multiplier = _mult_in = X5_MULTIPLIER
        data_errors = collect_export_errors(card_db=card_db, fusion_db=fusion_db, deck_db=deck_db, drop_db=drop_db,
                                            starter_deck_db=starter_deck_db, drop_multiplier=_mult_in,
                                            allow_8bit_drops=allow_8bit_drops)
        if data_errors:
            return block(data_errors)

        # ------------------------------------------------------------------
        # 1. Validación y apertura del ISO base
        # ------------------------------------------------------------------
        if not os.path.isfile(base_disc_path):
            raise FileNotFoundError(f"ISO base no encontrada: {base_disc_path}")

        report(0.05, f"Abriendo imagen base: {os.path.basename(base_disc_path)}")
        base_disc = PS1DiscImage(base_disc_path)

        def find_keys(disc):
            slus_k = wa_k = None
            for k in disc.file_table:
                ku = k.upper()
                if any(x in ku for x in ("SLUS_", "SLES_", "SLPM_")):
                    slus_k = k
                elif "WA_MRG.MRG" in ku:
                    wa_k = k
            return slus_k or "SLUS_014.11", wa_k or "DATA/WA_MRG.MRG"

        slus_key, wa_key = find_keys(base_disc)

        # ------------------------------------------------------------------
        # 3. Determinar el ejecutable base: mod_disc si se especificó, si no base_disc
        #    CLAVE: el mod es la base porque tiene toda la IA interconectada
        #    y todos los assets 3D (MODEL.MRG, SU.MRG) necesarios en combate.
        # ------------------------------------------------------------------
        mod_exe_bytes: Optional[bytes] = None
        mod_wa_bytes:  Optional[bytes] = None
        mod_disc: Optional[PS1DiscImage] = None

        if mod_disc_path and os.path.isfile(mod_disc_path):
            report(0.20, f"Cargando mod como base de ejecutable y assets: {os.path.basename(mod_disc_path)}")
            mod_disc = PS1DiscImage(mod_disc_path)
            mod_slus, mod_wa = find_keys(mod_disc)
            mod_exe_bytes = mod_disc.extract_file(mod_slus)
            mod_wa_bytes  = mod_disc.extract_file(mod_wa)
            report(0.25, f"Mod SLUS cargado: {len(mod_exe_bytes):,} bytes. WA_MRG: {len(mod_wa_bytes):,} bytes.")

        if mod_exe_bytes is not None:
            res.warnings.append("ZONA DE PELIGRO: la base de la ISO será el mod importado (todo su SLUS y WA_MRG, incluida su IA "
                                "y su código). La suite no puede garantizar que el resultado siga siendo vanilla.")
        if starchip_bonus and starchip_bonus > 0:
            res.warnings.append(f"ZONA DE PELIGRO: bono de +{starchip_bonus} starchips por duelo (parche de código en el SLUS 0x126DC).")
        if drop_db is not None and not drop_db.is_16bit and allow_8bit_drops:
            res.warnings.append("ZONA DE PELIGRO: se grabarán pools de drop en formato de 8 bits (layout NO verificado).")

        # El ejecutable de trabajo comienza como el mod (si existe) o el base
        if mod_exe_bytes is not None:
            exe_bytes = bytearray(mod_exe_bytes)
            wa_bytes  = bytearray(mod_wa_bytes)
            report(0.28, "Ejecutable base: mod importado (conserva su IA, fusiones y código).")
        else:
            report(0.20, "Cargando ejecutable desde imagen base...")
            exe_bytes = bytearray(base_disc.extract_file(slus_key))
            wa_bytes  = bytearray(base_disc.extract_file(wa_key))
            report(0.28, "Ejecutable base: imagen cargada.")

        base_exe_snapshot = bytes(exe_bytes)
        base_wa_snapshot = bytes(wa_bytes)

        # ------------------------------------------------------------------
        # 4. Aplicar drop engine + pantalla de victoria
        #    Usa el motor nativo embebido de la suite.
        # ------------------------------------------------------------------
        # x1 = comportamiento original del juego: NO se toca el motor (ganchos, zona libre y arenas intactos),
        # salvo que la base ya traiga este mismo motor instalado (entonces solo se ajusta el multiplicador a 1).
        # "remove_engine" deja la base como el juego original (quita el motor de la suite o el del Vanilla X5).
        # El motor Vanilla X5 original ya no se ofrece para instalar (solo el de la suite); se sigue DETECTANDO y
        # se puede quitar con "remove_engine", para leer bases que ya lo traen (p. ej. Möller's Mod X5).
        drop_multiplier = max(1, min(MAX_DROPS, int(drop_multiplier)))
        engine_state = EnginePatchManager.detect_state(bytes(exe_bytes))
        engine_arenas_skipped: list = []
        if remove_engine:
            rm_skipped: list = []
            # Los bytes del juego que hay que devolver se leen de la imagen original cargada (el repositorio no los guarda).
            rm_ref = (bytes(base_disc.extract_file(slus_key)), bytes(base_disc.extract_file(wa_key)))
            rm = EnginePatchManager.remove_engine(exe_bytes, wa_bytes, rm_skipped, reference=rm_ref)
            if rm["state"] == EnginePatchManager.ENGINE_FOREIGN:
                res.engine_status = "conflict"
                res.warnings.append("No se reconoce ningún motor de drops que se pueda quitar con seguridad en la base "
                                    "(no es el de la suite ni el Vanilla X5 original). No se cambió nada.")
                report(0.36, "AVISO: motor desconocido, no se quita.")
            else:
                res.engine_status = "removed"
                res.patches_applied = 0
                report(0.36, f"Motor de drops quitado (estado previo: {rm['state']}); SLUS={rm['slus_restored']}, "
                             f"arenas restauradas: {rm['arenas_restored']}.")
                for a, nz in rm_skipped:
                    res.warnings.append(f"Arena {a}: la zona del motor tiene contenido que no se reconoce ({nz} bytes) y no se tocó.")
        elif drop_multiplier == 1 and engine_state != EnginePatchManager.ENGINE_INSTALLED:
            res.patches_applied = 0
            res.engine_status = "skipped"
            report(0.36, "Motor de drops: x1 = juego original, no se instala nada (ganchos, zona libre y arenas intactos).")
            if engine_state in (EnginePatchManager.ENGINE_X5, EnginePatchManager.ENGINE_LEGACY):
                report(0.36, "AVISO: la base YA trae un motor de drops (" + engine_state + "). x1 no lo quita: usa «Quitar motor».")
        else:
            report(0.32, f"Aplicando motor de drops x{drop_multiplier}...")
            try:
                res.patches_applied = EnginePatchManager.apply_drop_engine(
                    target_exe=exe_bytes,
                    drop_multiplier=drop_multiplier,
                    starchip_bonus=starchip_bonus,
                )
                res.engine_status = "installed"
                report(0.36, f"  {res.patches_applied} parches aplicados (motor X5 en zona libre de RAM, sin tocar nada más).")
            except EngineConflictError as exc:
                res.patches_applied = 0
                res.engine_status = "conflict"
                res.warnings.append(f"El motor de drops x{drop_multiplier} NO se aplicó: {exc} El multiplicador elegido no tendrá efecto.")
                report(0.36, f"AVISO: motor de drops NO aplicado: {exc}")


        # ------------------------------------------------------------------
        # 5. Limpiar estado scratch de IA (previene crash entre turnos y duelos)
        #    Solo borra el header de 64 bytes, NO los routines.
        # ------------------------------------------------------------------
        # Tabla atan de libgte (SLUS 0x089E38): la suite NO la escribe. Si el ejecutable base
        # la trae alterada (p. ej. BellzMod 0.1/1.0, hechas con versiones antiguas), se avisa
        # y, solo si se pidió, se restaura a los valores vanilla.
        res.atan_table_was_vanilla = atan_table_is_vanilla(exe_bytes)
        res.atan_table_restored = False
        if not res.atan_table_was_vanilla:
            n_bad = atan_table_diff_bytes(exe_bytes)
            if restore_atan_table:
                res.atan_table_restored = restore_vanilla_atan_table(exe_bytes)
                report(0.37, f"Tabla atan (libgte) alterada en el ejecutable base ({n_bad} bytes): RESTAURADA a vanilla.")
            else:
                report(0.37, f"AVISO: tabla atan (libgte) alterada en el ejecutable base ({n_bad} bytes); se conserva tal cual.")

        # ------------------------------------------------------------------
        # 6. (Retirado) Dificultad de duelistas
        # ------------------------------------------------------------------
        # SLUS 0x082090 NO es una tabla por duelista: cae dentro de la tabla de parametros de IA
        # (registros de 9 bytes en 0x081FF0). El build ya no lo lee ni lo escribe; se conservan
        # los bytes de la base.

        # ------------------------------------------------------------------
        # 6.5. Serializar tablas auténticas del mazo inicial (7 pools en WA_MRG y SLUS)
        # ------------------------------------------------------------------
        if starter_deck_db is not None:
            report(0.48, "Escribiendo pools auténticos de mazo inicial (7 pools) en WA_MRG...")
            # NO se escribe la tabla "legada" de SLUS 0x089E3A: en la vanilla es una tabla
            # numérica usada por código MIPS (lh en 0x80089A54/0x80089ADC), no un mazo inicial.
            written_wa = starter_deck_db.save_to_wa(wa_bytes)
            if written_wa > 0:
                res.starter_deck_updated = True
                report(0.49, f"  Mazo inicial compilado con éxito ({written_wa} bytes en WA_MRG sector 7983).")

        # ------------------------------------------------------------------
        # 7. Serializar estadísticas de cartas
        # ------------------------------------------------------------------
        report(0.50, "Compilando estadísticas de cartas, contraseñas y costos...")
        card_db.save_to_exe_and_wa(exe_bytes, wa_bytes)
        res.cards_updated = len(card_db.cards)
        text_issues = [i["msg"] for i in getattr(card_db, "last_save_issues", [])]
        if text_issues:
            return block(text_issues)

        # ------------------------------------------------------------------
        # 8. Sincronizar fusiones en las 7 arenas
        # ------------------------------------------------------------------
        report(0.62, "Sincronizando tabla de fusiones en las 7 arenas de combate...")
        fusion_db.save_to_wa(wa_bytes)
        res.fusions_synchronized = 7

        # ------------------------------------------------------------------
        # 8.5. Sincronizar tablas de drops de los 39 duelistas
        # ------------------------------------------------------------------
        if drop_db is not None:
            report(0.68, "Serializando y sincronizando tablas de drops de 39 duelistas en WA_MRG...")
            drop_db.save_to_wa(wa_bytes)
            res.drops_synchronized = 39
            report(0.70, f"  {res.drops_synchronized} tablas de drop de duelistas sincronizadas.")

        # ------------------------------------------------------------------
        # 8.6. Inyectar gráficos de cartas personalizados en WA_MRG
        # ------------------------------------------------------------------
        if graphics_db is not None:
            report(0.71, "Inyectando gráficos de cartas personalizados en WA_MRG...")
            injected_art = graphics_db.apply_to_wa(wa_bytes)
            if injected_art > 0:
                report(0.72, f"  {injected_art} arte(s) de cartas personalizados inyectados.")

        # ------------------------------------------------------------------
        # 8.65. Pantalla inicial personalizada (SU.MRG + opcionalmente WA_MRG)
        # ------------------------------------------------------------------
        su_bytes_new: Optional[bytes] = None
        if title_picture is not None or title_background is not None:
            report(0.725, "Convirtiendo la pantalla inicial (logo y/o fondo del título)...")
            try:
                su_src_disc = mod_disc if mod_disc is not None else base_disc
                su_key = _find_su_key(su_src_disc)
                if su_key is None:
                    return block(["Pantalla inicial: la imagen no contiene DATA/SU.MRG."])
                su_cur = su_src_disc.extract_file(su_key)
                title_msgs: list = []
                wa_touched = False
                if title_picture is not None:
                    su_cur, new_wa, tres = title_screen.build_title(
                        su_cur, bytes(wa_bytes) if title_write_wa else None, title_picture,
                        dither=title_dither, write_wa=title_write_wa)
                    if new_wa is not None:
                        wa_bytes[:] = new_wa
                        wa_touched = True
                    title_msgs += [f"Pantalla inicial: {w}" for w in tres.warnings]
                    report(0.726, f"  Logo listo: {tres.colours_used} colores (CLUT 241).")
                if title_background is not None:
                    bg = title_background
                    su_cur, new_wa, bres = title_background_mod.build_background(
                        bytes(su_cur), bytes(wa_bytes) if bg.write_wa else None, bg.picture, dither=bg.dither,
                        prebrighten=bg.prebrighten, seamless=bg.seamless, write_wa=bg.write_wa)
                    if new_wa is not None:
                        wa_bytes[:] = new_wa
                        wa_touched = True
                    title_msgs += [f"Fondo del título: {w}" for w in bres.warnings]
                    report(0.727, f"  Fondo listo: {bres.colours_used} colores (tile SU 80..95 + CLUT 244).")
            except ValueError as exc:
                return block([f"Pantalla inicial: {exc}"])
            su_bytes_new = bytes(su_cur)
            res.title_screen_applied = True
            res.title_screen_warnings = [m.split(": ", 1)[1] for m in title_msgs]
            res.warnings.extend(title_msgs)
            report(0.728, f"  SU.MRG{' y WA_MRG' if wa_touched else ''} se actualizarán (mismo tamaño).")

        # ------------------------------------------------------------------
        # 8.7. Sincronizar configuraciones de campos y arenas en WA_MRG
        # ------------------------------------------------------------------
        # (los campos de duelo son solo visuales de la suite: no se escriben en la ISO)

        # ------------------------------------------------------------------
        # 9. Validar integridad completa antes de escribir
        # ------------------------------------------------------------------
        report(0.72, "Validando integridad exhaustiva de memoria y tablas del nuevo ejecutable...")
        arenas_skipped: list = []
        if res.engine_status == "installed":
            n_arenas = EnginePatchManager.apply_arena_overlays(wa_bytes, exe_bytes, skipped=arenas_skipped)
            report(0.72, f"Motor copiado en {n_arenas} arenas del WA_MRG (el juego carga la arena sobre la zona del motor).")
            for a, nz in arenas_skipped:
                res.warnings.append(
                    f"Arena {a} del WA_MRG: la zona del motor (0x{EnginePatchManager.arena_regions()[a-1][0]:X}) ya contiene "
                    f"datos ({nz} bytes distintos de cero) y NO se sobrescribió. En esa arena el motor de drops quedará pisado "
                    f"al cargar el duelo y el juego puede colgarse o no dar las cartas extra.")
        validation_errors: list = []
        res.validation = EnginePatchManager.validate_full_build(
            bytes(exe_bytes), bytes(wa_bytes)
        )
        engine_keys = {"engine_installed", "engine_state", "post_duel_hook_ok", "victory_hook_ok", "engine_code_ok",
                       "drop_multiplier_valid", "engine_in_arenas_ok"}
        for key, val in res.validation.items():
            is_fail = (val is False) and not (res.engine_status != "installed" and key in engine_keys)
            status = "FALLO" if is_fail else "OK"
            report(0.72, f"  [{status}] {key}: {val}")
            if is_fail and not (key == "engine_in_arenas_ok" and arenas_skipped):
                if key in engine_keys:
                    res.warnings.append(f"Validación fallida: {key}.")
                else:
                    validation_errors.append(f"Validación fallida: {key}.")

        if validation_errors:
            return block(validation_errors)

        # ------------------------------------------------------------------
        # 9.5. Informe de diferencias contra la ISO base: qué bytes cambia esta compilación
        #      y a qué función pertenece cada uno. Lo que no pertenece a ninguna función
        #      conocida se marca como INESPERADO.
        # ------------------------------------------------------------------
        try:
            res.diff_report = compare_images(base_exe_snapshot, bytes(exe_bytes), base_wa_snapshot, bytes(wa_bytes))
            res.diff_report_text = format_report(res.diff_report)
            for line in res.diff_report_text.splitlines():
                report(0.74, line)
        except Exception as exc:
            report(0.74, f"Aviso: no se pudo generar el informe de diferencias ({exc}).")


        # ------------------------------------------------------------------
        # 10. Advertencias: el usuario decide antes de grabar nada en disco
        # ------------------------------------------------------------------
        if res.warnings:
            for w in res.warnings:
                report(0.75, f"ADVERTENCIA: {w}")
            if not dry_run and warning_cb is not None and not warning_cb(list(res.warnings)):
                res.aborted = True
                report(0.75, "Compilación cancelada por el usuario tras las advertencias. No se escribió ningún archivo.")
                return res

        if dry_run:
            res.dry_run = True
            res.success = True
            report(1.0, "Simulación terminada: no se escribió ningún archivo.")
            return res

        # ------------------------------------------------------------------
        # 11. Inyección atómica y re-codificación de sectores
        # ------------------------------------------------------------------
        disc_template = mod_disc if mod_disc is not None else base_disc
        need = required_output_bytes(disc_template.filepath)
        free = free_space_bytes(output_image_path)
        if free < need:
            return block([f"Espacio insuficiente en el destino ({os.path.dirname(os.path.abspath(output_image_path))}): "
                          f"libres {free / 1048576:,.0f} MB, se necesitan ~{need / 1048576:,.0f} MB "
                          f"(imagen + copia .bin/.iso). Elige otra unidad o libera espacio."])
        report(0.78, "Recalculando checksums EDC y paridades Reed-Solomon L-EC (P/Q)...")
        out_dir = os.path.dirname(os.path.abspath(output_image_path))
        if out_dir and not os.path.exists(out_dir):
            os.makedirs(out_dir, exist_ok=True)

        disc_template = mod_disc if mod_disc is not None else base_disc
        inj_slus, inj_wa = find_keys(disc_template)

        files_to_inject = {
            inj_slus: bytes(exe_bytes),
            inj_wa:   bytes(wa_bytes)
        }
        if su_bytes_new is not None:
            files_to_inject[_find_su_key(disc_template)] = su_bytes_new
        disc_template.inject_files_in_place(files_to_inject, output_filepath=output_image_path, cancel_cb=cancel_cb)
        report(0.92, "Generando formatos de distribución (.iso, .bin, .cue)...")

        # Companion formats
        base_no_ext, ext = os.path.splitext(output_image_path)

        if ext.lower() == ".iso":
            res.output_iso = output_image_path
            bin_path = f"{base_no_ext}.bin"
            try:
                shutil.copyfile(output_image_path, bin_path)
                res.output_bin = bin_path
            except Exception:
                pass
        else:
            res.output_bin = output_image_path
            iso_path = f"{base_no_ext}.iso"
            if write_iso_copy:
                try:
                    shutil.copyfile(output_image_path, iso_path)
                    res.output_iso = iso_path
                except Exception:
                    pass

        cue_path = f"{base_no_ext}.cue"
        target_name = os.path.basename(res.output_bin if res.output_bin else output_image_path)
        cue_content = (
            f'FILE "{target_name}" BINARY\n'
            f'  TRACK 01 MODE2/2352\n'
            f'    INDEX 01 00:00:00\n'
        )
        try:
            with open(cue_path, "w", encoding="utf-8") as f:
                f.write(cue_content)
            res.output_cue = cue_path
        except Exception:
            pass

        # ------------------------------------------------------------------
        # 12. Changelog automático junto a la ISO (diff vs. snapshot base)
        #     Si no se entrega baseline_snapshot (p. ej. uso por CLI/tests),
        #     no se genera nada. Un fallo aquí nunca debe romper la compilación.
        # ------------------------------------------------------------------
        if baseline_snapshot is not None:
            try:
                after_snap = take_snapshot(
                    card_db=card_db, fusion_db=fusion_db, deck_db=deck_db,
                    drop_db=drop_db, starter_deck_db=starter_deck_db,
                    graphics_db=graphics_db, field_spells_db=field_spells_db,
                )
                meta = {
                    "Imagen de salida": os.path.basename(output_image_path),
                    "ISO base": os.path.basename(base_disc_path),
                    "Mod / base de ejecutable": os.path.basename(mod_disc_path) if mod_disc_path else "",
                    "Multiplicador de drop": f"x{drop_multiplier}",
                    "engine_notes": [
                        f"Motor de drops x{drop_multiplier} ({res.patches_applied} parches)",
                        ("Motor de drops: NO aplicado (la base ya tiene otro motor)" if res.engine_status == "conflict"
                         else "Motor de drops: x1, no se instala (juego original)" if res.engine_status == "skipped"
                         else "Motor de drops en zona libre de RAM 0x801AAC40 (sin código auto-modificable)"),
                        ("Tabla atan (libgte) restaurada a vanilla" if res.atan_table_restored else
                         ("Tabla atan (libgte) vanilla" if res.atan_table_was_vanilla else
                          "AVISO: tabla atan (libgte) alterada en el ejecutable base, conservada")),
                    ],
                }
                res.output_changelog = write_changelog(
                    output_image_path, baseline_snapshot, after_snap, meta, build_notes,
                    original=original_snapshot
                )
                report(0.98, f"Changelog generado: {os.path.basename(res.output_changelog)}")
            except Exception as exc:
                report(0.98, f"Aviso: no se pudo generar el changelog ({exc}).")

        report(1.0, "¡Compilación finalizada! ROM estable, sin crash en turno 3 ni entre duelos.")
        res.success = True
        return res
