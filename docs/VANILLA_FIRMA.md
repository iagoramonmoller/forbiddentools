# Firma de la ISO Vanilla (SLUS-01411)

La nueva interfaz solo trabaja sobre la **Vanilla**; `services/vanilla.py` decide si una imagen lo es.

## Qué se firma

SHA-256 de tres **archivos** leídos del sistema de archivos ISO 9660 del disco (no del `.bin`/`.img` entero, así no depende del
layout de pistas ni de subcanales del volcado):

1. `SLUS_014.11` (ejecutable)
2. `DATA/WA_MRG.MRG` (cartas, fusiones, drops, mazos)
3. `DATA/SU.MRG` (pantalla inicial)

**Firma combinada** = `sha256(sha256(SLUS) ‖ sha256(WA_MRG) ‖ sha256(SU.MRG))` (digests binarios concatenados, en ese orden).
Los dos primeros digests coinciden con `base.slus_sha256` / `base.wa_mrg_sha256` que `core/project.py` guarda en cada `.fmproj`.

## Valor de referencia

Generado a partir de `Vanilla.img` (carpeta `Yu-Gi-Oh! Forbidden Memories ISO Images\Vanilla`, o la ruta de la variable
`FM_VANILLA_IMG` para los tests):

| Archivo | SHA-256 |
|---|---|
| SLUS_014.11 | `84a54ed74f3d0edd6d81380839f7e4ef5bfb21ecea18be9a062bd6bfa5a45c88` |
| WA_MRG.MRG | `2026d85d3f224e04afc74e6fde70938195048883192fe845ffcadb8b286cc3f4` |
| SU.MRG | `c34d1eef2445e15ed40d20ad325c9907c55123d03f35b8693e7031966ef52e51` |
| **Firma combinada** | `b754384147227690ed60a1cd21ac5981400f9fc61b41e8f916a38559de78a921` |

`VANILLA_SIGNATURES` es una **lista**: si aparece otro dump Vanilla válido se agrega su firma combinada sin tocar el resto.
Los mods de ejemplo (Möller's Mod) cambian SLUS y WA_MRG, y a veces SU.MRG, así que dan otra firma y se rechazan.

## API

`check_vanilla(path)` -> `{ok, esperado, encontrado, motivo}` (dato puro, sin textos):

| `motivo` | Cuándo |
|---|---|
| `ok` | la firma combinada está en `esperado` |
| `not_vanilla` | es una imagen PS1 válida pero otra (mod, otra región) |
| `not_an_image` | cabecera ISO 9660 inválida (no es un disco PS1) |
| `missing_files` | falta SLUS, WA_MRG o SU.MRG |
| `not_found` | la ruta no existe o no es un archivo |
| `read_error` | lectura truncada u otro error de disco |

`encontrado` = `{firma, slus, wa, su}` (o `None` si no se pudo leer). Tarda ~2 s con la Vanilla y 8-13 s con un mod (la
extracción de archivos grandes); la UI lo ejecuta en un hilo con diálogo de progreso.
