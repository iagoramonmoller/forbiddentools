# Proyecto de la suite (`.fmproj`)

Guarda el progreso de edición **sin compilar** una ROM y permite reaplicarlo sobre una Vanilla limpia (por ejemplo
para cambiar de motor o recomenzar sin heredar nada de una compilación anterior). Código: `core/project.py`;
botones de la GUI: `ui/project_actions.py`.

## Formato (v1)
Zip con `project.json` y `assets/*`. Todo es **relativo a la ISO Vanilla (SLUS-01411)** y por campo, nunca bytes:

| Sección | Contenido |
|---|---|
| `base` | nombre y SHA-256 del SLUS y del WA_MRG de la Vanilla |
| `cards` | `{id: {campo: [de, a]}}` para nombre, atk, def, gs1, gs2, password, star_cost, description |
| `fusions` | `added [a,b,r]`, `removed [a,b,r_antes]`, `changed [a,b,de,a]` |
| `drops`, `deck_pools`, `starter` | solo los pesos cambiados `{carta: [de, a]}` (+ `draws` en el mazo inicial) |
| `fields`, `art`, `title`, `title_background` | campos de duelo, arte de carta, logo y fondo de la tela inicial (PNG en `assets/`) |
| `engine` | `mode` (siempre `suite`), `drop_multiplier`, `starchip_bonus`, `allow_8bit_drops`, `restore_atan_table`, `remove_engine` |

Al aplicar, cada edición se comprueba contra su valor «de»: si no coincide es un **conflicto** (política `keep`
u `overwrite`). Un hash de Vanilla distinto genera un aviso.

## Limitaciones
- El cambio de **tipo** de carta está bloqueado: no se guarda ni se aplica.
- No existe el motor «Vanilla X5 original»: un X5 se mapea al motor de la suite con multiplicador 5.
- Los campos de duelo son visuales de la suite (no se escriben en la ISO).
- Tela inicial: viajan el logo (`title`) y el fondo (`title_background`, 256x240 + opciones del conversor).
- Extraer de una ISO: los bytes sin función conocida en la suite (p. ej. código de IA de otros mods) **no** se
  guardan; solo se avisan. La extracción de arte y de tela inicial desde una ISO no está implementada.
