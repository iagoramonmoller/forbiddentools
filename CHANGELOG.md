## Auditoria de compatibilidad (02/12/2026)

- Nuevo `core/validation.py`: errores que BLOQUEAN la exportación (contraseñas de 8 dígitos y sin repetir, valores fuera de rango, pools que no suman 2048, textos que no caben). El builder no escribe nada si hay errores; la GUI avisa en tiempo real (faja roja, botón de compilar desactivado, aviso en el formulario de carta).
- Motor de drops: nueva opción «Quitar motor» (motor de la suite actual/anterior y Vanilla X5 original) y opción «Vanilla X5 original» (solo x5, copia exacta).
- Nueva pestaña «☠ Zona de Peligro»: mod importado como BASE, bono de starchips y pools de 8 bits.
- Techo de descripciones bajado a 0x1C0800 (a partir de ahí hay variables de runtime del juego).
- Eliminados `core/merger.py` y la CLI.

# Changelog 📋

All notable changes to the **Yu-Gi-Oh! Forbidden Memories ROM Suite** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Fixed (motor de drops / congelamientos en PCSX ReARMed)
- **Motor de drops reescrito (estilo Vanilla X5):** codigo estatico en la zona libre 0x801AAC40, sin codigo auto-modificable, preservando `$v0` y sin huecos de carga (load delay) del R3000. Verificado en el portatil (BellzMod 1.3 / TESTE3).
- **El motor tambien se copia a las 7 arenas del WA_MRG** (offset 0xBC1C40 + n*0x75800): el juego carga la arena sobre esa zona de RAM al iniciar el duelo y pisaba el motor, causando el congelamiento tras YOU WIN y al repartir la mano.
- Si la base ya trae un motor ajeno (p. ej. Dream), la suite no lo sobrescribe (`engine_status = conflict`).

### Removed
- **Campo «Dificultad / Agresividad IA» (SLUS 0x082090):** lectura, edición, gravación, importación, restauración, validación y changelog eliminados. Verificado en el SLUS Vanilla: 0x082090 cae dentro de la tabla de parámetros de IA (40 registros de 9 bytes en 0x081FF0), en el registro 17 byte 7; los 39 bytes que se editaban eran un recorte desalineado (fin de Kaiba y registros completos de Mage Soldier, Jono 2nd, Teana 2nd y Ocean Mage). El build ya no toca esos bytes y conserva siempre los de la base.

### Added
- **Instalador do Windows** (Inno Setup, `installer/ForbiddenTools.iss`, `tools/build_installer.ps1`): instala por usuário sem administrador, registra o programa em «Aplicativos instalados» com desinstalação, atualiza por cima mantendo as preferências. Ver `docs/INSTALADOR.md`.
- **Atualizações**: Preferências › Atualizações confere as releases do GitHub (pré-releases incluídas), mostra as novidades e, só se o usuário pedir, baixa o instalador da release, confere o SHA-256 e o abre. Conferência opcional ao abrir (no máximo 1x/dia), silenciosa sem internet. Se a API do GitHub limitar, usa o feed `releases.atom`.
- Versão 0.9.1.
- `core/diff_guard.py`: informe por region de cada byte modificado respecto a la base; lo no esperado se marca INESPERADO.
- Pruebas con emulador MIPS minimo (`tests/mips_emu.py`) y busqueda de hazards de load delay.

### Changed
- La opcion de importar un mod como base (Dream) queda desactivada por defecto y marcada como avanzada. Se eliminaron tres casillas que no escribian nada.

### Added
- **Restaurar valores originales:** menú «♻ Restaurar originales» en las pestañas Cartas, Fusiones, Oponentes, Drops y Mazo Inicial, usando como fuente la ISO original cargada con «Cargar ISO Original». Dos granularidades (selección / pestaña completa), confirmación previa, deshacer, y registro en el changelog de la ROM compilada. Permite reparar mazos de oponentes contaminados (p. ej. BellzMod 1.0) duelista por duelista.
- **Detección de la tabla atan de libgte** (SLUS 0x089E38): aviso al cargar una ISO/mod con la tabla alterada y opción de restaurar los valores vanilla al compilar.
- Aviso cuando el layout de pools de drop es de 8 bits (no verificado) en vez de etiquetarlo como si fuera conocido.

### Changed
- **Mazo (pool Deck) y drops separados:** el pool Deck (WA 0xE9B000 + 0x0) es el mazo del duelista; los drops son SA-POW (+0x5B4), BCD (+0xB68) y SA-TEC (+0x111C). Editar drops o usar los igualadores ya no altera el mazo. Etiquetas corregidas y verificadas contra datos públicos (sg4e/YGOFM-gamedata).
- Guardian Stars: orden e iconos corregidos según los ids reales del juego.
- Round trip vanilla: cargar y compilar sin ediciones solo cambia los ~420 bytes del motor de drops en SLUS; WA_MRG queda idéntico.

### Removed
- Escritura en SLUS 0x089E38–0x08A637 (era la tabla atan de libgte, no un «mazo inicial») y en WA 0xB85000 (tabla de compatibilidad de Equips, no mazos). El lector/editor de «mazos de 40 cartas» por arena y su UI se eliminaron: no leían datos reales.

---

## [1.0.0] - 2026-09-30 - Official Release 🎉

### Added
- **Visual Card Editor (001–722):** Complete attribute editing (ATK, DEF, Types, Guardian Stars, BCD Passwords, Star Chip costs).
- **Custom Card Art Ingestion:** Extraction of 16-bit BGR555 TIM textures from `DATA/CARD_TEX.MRG` and ingestion of PNG/JPG/WEBP custom artwork.
- **High-Definition Card Canvas Renderer:** Visual card generator with authentic frames, star ranks, type badges, and PNG export.
- **Authentic Description Engine:** Native decoding and encoding of PS1 3-byte escape sequences (`0xF8 0x0B <type_id>`) with support for type badges (`[Beast]`, `[Warrior]`, `[Dragon]`, `[Bestia]`, `[Guerrero]`, etc.).
- **MIPS-Symmetric Fusion Engine:** Reverse-engineered CPU comparator (`0x80019a68`), 64 KB memory bounds safety, and 7-arena synchronization in `DATA/WA_MRG.MRG`.
- **1-Click Dream Mod Fusion Importer:** Seamless import of over 31,500 advanced fusion recipes.
- **Authentic 7-Pool Starter Deck System:** Reverse-engineered Name Entry overlay in `DATA/WA_MRG.MRG` sector 7983 with exact multi-draw Poisson probabilities and 100% guaranteed card presets.
- **Field Spells & 3D Arena Customizer:** Custom stat boost/penalty editing for the 6 field spells, 3D battle arena RGB tints, and interactive visual duel grid.
- **Duelist Decks & AI Difficulty:** 40-card deck editor and aggression slider for all 39 campaign opponents.
- **Drop Tables & Reverse Search Engine:** Full SA-POW, BCD-POW, SA-TEC, BCD-TEC drop rate editing, 2,048 auto-normalization, and "Who Drops This Card?" reverse lookup.
- **Universal Rewards Engine:** Configurable drops from Drop x1 to Drop x100, direct memory trunk injection (`0x801db430`), and audio fadeout flag clearing to prevent softlocks.
- **Mode 2 Form 1 CD-ROM Recompiler:** Hardware-accurate EDC (CRC32) and Reed-Solomon L-EC (P/Q parity) regeneration across all sectors.
- **Dual Interface:** Full-featured modern Tkinter dark theme GUI + headless CLI for automation.
- **Comprehensive Test Suite:** 53 unit and integration tests passing with 100% coverage of core subsystems.
