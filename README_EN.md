# Forbidden Tools — Yu-Gi-Oh! Forbidden Memories ROM Suite & ISO Recompiler

**Languages:** [🇧🇷 Português](README.md) · 🇬🇧 English (this one) · [🇪🇸 Español](README_ES.md)

> ⚠️ **BETA VERSION.** This tool is still being tested: manual testing is under way and **bugs may exist**. Back up your images and projects and, if you hit a problem, **[open an issue](https://github.com/iagoramonmoller/forbiddentools/issues)** — all help is welcome.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

## What the program does

Forbidden Tools builds **modified versions of Yu-Gi-Oh! Forbidden Memories** (PlayStation 1, `SLUS-01411`) from **your own Vanilla ISO** of the game. You edit the game in a graphical interface and the program writes a new disc image (`.bin`/`.cue` and/or `.iso`) with the sectors recalculated (EDC/ECC), ready for an emulator or a console with an optical drive emulator.

You can edit:

- **Cards** (name, ATK, DEF, guardian stars, password, cost, description) and card art;
- **Fusions** (create, change the result, delete);
- **Opponents** (the deck of each of the 39 duelists) and **Drops and rankings** (the three pools S/A Pow, BCD and S/A Tec of each duelist);
- **Starting deck** (the 7 draw pools);
- **Engine and rewards** (drop multiplier and advanced options) and the **Title screen** (logo and background);
- **`.fmproj` projects**: they store only what differs from the Vanilla, can be reopened later (with selective import by category) and extracted from a mod ISO;
- **`.bps` patch + Patcher**: instead of distributing the ISO you distribute a small patch; players apply it with the Patcher using their own Vanilla.

The program **does not include or distribute ROMs or ISOs**. You need your own Vanilla image.

## Project status

- **Repository:** [iagoramonmoller/forbiddentools](https://github.com/iagoramonmoller/forbiddentools) (fork of [ZeuskaF/ygo-fm-rom-suite](https://github.com/ZeuskaF/ygo-fm-rom-suite)).
- **Beta.** The features are complete, but manual verification (extracting a mod, importing by category, generating the ROM and playing it; applying a patch with the Patcher; testing the drop engine on real hardware) is still in progress. Bugs may exist.
- **Reporting problems:** open an [issue](https://github.com/iagoramonmoller/forbiddentools/issues) saying what you did, what you expected and what happened (and the version, if you know it). Do not attach ISOs or ROMs.
- **The Vanilla is yours.** No game data (ISO, ROM, card or fusion tables) is in this repository: everything is read from the Vanilla image **you** load.
- **Automated tests** live only on the development machine because they depend on the game image; that is why they are not in the repository.

## Requirements

- **Windows 10 or 11** with the **WebView2 Runtime** (included with the current Microsoft Edge). Developed and tested on Windows.
- A **Vanilla** ISO/BIN of Yu-Gi-Oh! Forbidden Memories (NTSC-U, `SLUS-01411`). The program checks the signature of the `SLUS`, `WA_MRG.MRG` and `SU.MRG` files and refuses any other image as the base.
- To run from source: Python 3.10 or newer and the dependencies in `requirements.txt` (Pillow and pywebview).

## Getting and running it

**Executable (Windows).** There is no published release yet. To build your own:

```powershell
pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1 -Patcher -Zip
```

The `dist\FM_Suite\` folder contains `FM_Suite.exe` (and the Patcher in `dist\FM_Suite\Aplicador\`). The executables are not digitally signed: Windows SmartScreen may warn on first run ("More info" → "Run anyway").

**From source:**

```bash
pip install -r requirements.txt
python -m webui
```

User data (language, theme, error log) lives in `%APPDATA%\ForbiddenTools\`, never in the program folder.

## Basic workflow

1. In **Project**, load the Vanilla ISO.
2. Edit cards, fusions, opponents, drops, starting deck, engine or title screen. The **Change preview** screen shows what differs from the Vanilla.
3. Click **Generate new ROM**, pick the folder and name, tick what you want written and confirm.
4. Optional: **Save project (.fmproj)** to continue later.

### What generation can write (each item is optional)

- ROM (`.bin` + `.cue`) and/or `.iso` copy;
- changelog (`.md`);
- `.bps` patch + `manifest.json` (and the Patcher for players next to it);
- `.fmproj` project with the same name.

The generated image is verified (size, ISO 9660, EDC/ECC of the changed sectors, only the expected files changed, and SHA-256). Generation can be cancelled; nothing is left half-written in the output folder.

## `.fmproj` projects

- **Open project (.fmproj)…** validates the file and opens the "What to import from the project" dialog: one checkbox per category that **differs from the Vanilla**, with the count (cards, fusions, duelists, pools…). Only what is ticked is applied; conflicts with what you already edited are listed first.
- **Extract a project from a mod ISO…** is a separate function: it compares a mod's ISO with the Vanilla and creates a `.fmproj`, without loading the mod. Besides what the suite edits, it recovers the **title screen** (logo and background, rebuilt from the disc) and the **card artwork** (large image and thumbnail, copied faithfully from the disc, only the ones that differ from the Vanilla). Note: that artwork belongs to third parties; check with the mod's author before sharing the `.fmproj`.
- Format: see [docs/FMPROJ.md](docs/FMPROJ.md) (Spanish).

## `.bps` patch and Patcher

The `.bps` is a binary patch (byuu/higan format) made against your Vanilla. The `manifest.json` next to it records the expected base and the SHA-256 of the result. The **Patcher** (`FM_Patcher.exe`) opens the player's Vanilla, checks that it is the right base, applies the patch, verifies the hash and writes the new image. No Python and no need to install this program.

## Repository layout

```
core/        engine: disc read/write, cards, fusions, drops, starting deck, drop engine, project
services/    UI-free logic (session, generation, BPS patch, i18n, preferences…)
webui/       current interface (pywebview): api.py, app.py, static/ (HTML, CSS, JS, font)
patcher/     patch Patcher (stdlib + tkinter)
locales/     texts in pt, en and es
legacy/      old Tk interface, kept for reference (see legacy/README.md)
assets/      application icon
tools/       executable build and icon generation
docs/        documentation
```

## What changed from the original

This project is a fork of [ZeuskaF/ygo-fm-rom-suite](https://github.com/ZeuskaF/ygo-fm-rom-suite). Compared to it:

1. **New web interface** (pywebview, WebView2) with light/dark themes and PT, EN and ES languages, replacing the Tk interface.
2. **UI-free `services/` layer** holding the logic that used to be stuck in `gui.py`, used by the new interface (and the old one).
3. **Always a Vanilla base**, validated by the SHA-256 signature of `SLUS`, `WA_MRG.MRG` and `SU.MRG`; the new flow does not use a mod as the base.
4. **`.fmproj` projects** (only the differences from the Vanilla, with conflicts): opening with **selective import by category** and **extracting** from a mod ISO as a separate function.
5. **Generation with optional outputs** (`.bin`+`.cue`, `.iso`, changelog, patch, project), temporary output published only at the end, **image verification** and **cancellation**.
6. **`.bps` patch + `manifest.json`** (pure-Python BPS, verified by applying it to a copy) and a standalone **Patcher** for players.
7. **Internationalization** in three languages, with every text in catalogs (`locales/`), including the core's messages.
8. **PyInstaller packaging** (`tools/build_exe.ps1`), executable self-test (`--selftest`) and third-party notices.
9. **Title screen, Change preview, Log, Preferences and Danger zone** in the new interface, plus "Equalize categories" and "Equalize weights" in Drops and "Go to first error" in Cards.
10. **Core compatibility audit:** validation that blocks invalid exports, rewritten drop engine (multiplier 1 to 100), changed-bytes report and description limit.
11. **Fixes:** the real state is shown when saving a drop, the drop multiplier has a safe fallback value, and others listed in [CHANGELOG.md](CHANGELOG.md).
12. **Removed:** the two-ISO merge (`core/merger.py`), the command line, the "AI Difficulty/Aggressiveness" field and the starting deck's "+48 weight" button. The per-section "Import from mod…" was replaced by selective import in Project.
13. **Drops: “All” table and “Match to deck”.** The “All” tab lists every drop of the duelist (union of the three pools) in one table with a weight per category, direct cell editing, live sums (2048) and undo; “Match to deck…” replaces the chosen categories with the cards of the opponent's deck, with equal weight (each duelist uses their own deck in the “all 39” mode), with a preview and undo.
14. **«Missing» tab, clearer starter deck and responsive Project screen.** «Missing» is its own screen inside Drops: it lists the cards no duelist drops (search, type filter, sorting), lets you tick, card by card, the destination pool(s) (SA-POW/BCD/SA-TEC) and the initial weight (16 by default), shows a summary (cards and sum before → after, closing at 2048) and applies in batch with undo. In the starter deck each pool reads «Pool N · content · N draws» (draws are not editable), with «Draws X card(s) per deck» and the total «= 40 cards». The Project screen now uses the full width of the frame.
15. **Extracting a project recovers the title screen and card artwork.** Besides what the suite already edits, a `.fmproj` extracted from a mod ISO now carries the title-screen logo and background (rebuilt from the disc) and the card artwork (large image and thumbnail copied faithfully, only the ones that differ from the Vanilla, in the optional `art_raw` field, without changing the format version). Old projects still open. Black in artwork imported as RGB now comes out opaque (0x8000), as in the Vanilla.
16. **Column sorting, the `.fmproj` title screen and artwork-only export.** Click any table header to sort (click again to reverse; a third click restores the original order); it covers Cards, Fusions (by pair and groups), Opponents, Drops (including All and Missing), the change preview and dialogs, and is view-only. Opening a `.fmproj` now really loads the title-screen logo and background (Title screen tab with preview, change preview, generation and when saving the project). The change preview uses the full width and gained an **Artwork** category. **Export artwork (PNG)** saves only the card's inner illustration (102×96, with transparency), not the composed frame.
17. **Core warnings in the interface language.** Warnings and errors the core writes in Spanish (change-preview simulation, title-screen converters, opening/saving/extracting projects, drop engine) now show in PT, EN or ES to match the interface; anything without a translation keeps its original text.
18. **Old Tk interface kept in `legacy/`**, for reference only until 1.0.

## Credits and licenses

- Original project: **ZeuskaF**, [ygo-fm-rom-suite](https://github.com/ZeuskaF/ygo-fm-rom-suite) — MIT license. The original copyright notice is in [LICENSE](LICENSE).
- This fork was developed by **Iago**, co-authored with **Claude** (Anthropic), as recorded in the commits.
- **Inter** typeface (SIL Open Font License 1.1) — `webui/static/fonts/OFL.txt`.
- Third-party components in the executable (pywebview, pythonnet, etc.): [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Legal notice

*Yu-Gi-Oh!* and *Yu-Gi-Oh! Forbidden Memories* are trademarks and copyrights of Konami Digital Entertainment and Kazuki Takahashi. This project is independent and non-commercial, aimed at research, preservation and modding. **No ROM, ISO or proprietary game data is distributed here**: use only your own legitimate copy.
