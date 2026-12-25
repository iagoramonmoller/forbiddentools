# Forbidden Tools — Yu-Gi-Oh! Forbidden Memories ROM Suite & ISO Recompiler

**Idiomas:** [🇧🇷 Português](README.md) · [🇬🇧 English](README_EN.md) · 🇪🇸 Español (este)

> ⚠️ **VERSIÓN BETA.** Esta herramienta está en fase de pruebas: las pruebas manuales siguen en curso y **pueden existir errores**. Haz copia de tus imágenes y proyectos y, si encuentras algún problema, **[abre un issue](https://github.com/iagoramonmoller/forbiddentools/issues)** — toda ayuda es bienvenida.

[![Licencia: MIT](https://img.shields.io/badge/Licencia-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

## Qué hace el programa

Forbidden Tools genera **versiones modificadas de Yu-Gi-Oh! Forbidden Memories** (PlayStation 1, `SLUS-01411`) a partir de **tu propia ISO Vanilla** del juego. Editas el juego en una interfaz gráfica y el programa graba una nueva imagen de disco (`.bin`/`.cue` y/o `.iso`) con los sectores recalculados (EDC/ECC), lista para un emulador o una consola con lector óptico.

Puedes editar:

- **Cartas** (nombre, ATK, DEF, guardian stars, contraseña, costo, descripción) y el arte de las cartas;
- **Fusiones** (crear, cambiar el resultado, borrar);
- **Oponentes** (el mazo de cada uno de los 39 duelistas) y **Drops y clasificaciones** (los tres pools S/A Pow, BCD y S/A Tec de cada duelista);
- **Mazo inicial** (los 7 pools de sorteo);
- **Motor y recompensas** (multiplicador de drops y opciones avanzadas) y la **Pantalla de inicio** (logo y fondo);
- **Proyectos `.fmproj`**: guardan solo lo que difiere de la Vanilla, se pueden abrir después (con importación selectiva por categoría) y extraer de una ISO de mod;
- **Parche `.bps` + Aplicador**: en vez de distribuir la ISO distribuyes un parche pequeño; quien juega lo aplica con el Aplicador usando su propia Vanilla.

El programa **no incluye ni distribuye ROMs o ISOs**. Necesitas tu propia imagen Vanilla.

## Estado del proyecto

- **Repositorio:** [iagoramonmoller/forbiddentools](https://github.com/iagoramonmoller/forbiddentools) (fork de [ZeuskaF/ygo-fm-rom-suite](https://github.com/ZeuskaF/ygo-fm-rom-suite)).
- **Beta.** Las funciones están completas, pero la verificación manual (extraer un mod, importar por categoría, generar la ROM y jugarla; aplicar un parche con el Aplicador; probar el motor de drops en un aparato real) sigue en curso. Pueden existir errores.
- **Cómo reportar problemas:** abre un [issue](https://github.com/iagoramonmoller/forbiddentools/issues) contando qué hiciste, qué esperabas y qué pasó (y la versión, si la sabes). No adjuntes ISOs ni ROMs.
- **La Vanilla es tuya.** Ningún dato del juego (ISO, ROM, tablas de cartas o fusiones) está en este repositorio: todo se lee de la imagen Vanilla que **tú** cargas.
- **Pruebas automatizadas:** viven solo en la máquina de desarrollo porque dependen de la imagen del juego; por eso no están en el repositorio.

## Requisitos

- **Windows 10 u 11** con el **WebView2 Runtime** (viene con el Microsoft Edge actual). Desarrollado y probado en Windows.
- Una ISO/BIN **Vanilla** de Yu-Gi-Oh! Forbidden Memories (NTSC-U, `SLUS-01411`). El programa comprueba la firma de los archivos `SLUS`, `WA_MRG.MRG` y `SU.MRG` y rechaza cualquier otra imagen como base.
- Para ejecutar desde el código: Python 3.10 o superior y las dependencias de `requirements.txt` (Pillow y pywebview).

## Cómo obtenerlo y ejecutarlo

**Ejecutable (Windows).** Todavía no hay versión publicada. Para generar el tuyo:

```powershell
pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1 -Patcher -Zip
```

La carpeta `dist\FM_Suite\` contiene `FM_Suite.exe` (y el Aplicador en `dist\FM_Suite\Aplicador\`). Los ejecutables no están firmados digitalmente: SmartScreen de Windows puede avisar en la primera ejecución («Más información» → «Ejecutar de todas formas»).

**Desde el código fuente:**

```bash
pip install -r requirements.txt
python -m webui
```

Los datos del usuario (idioma, tema, registro de errores) quedan en `%APPDATA%\ForbiddenTools\`, nunca en la carpeta del programa.

## Flujo básico

1. En **Proyecto**, carga la ISO Vanilla.
2. Edita cartas, fusiones, oponentes, drops, mazo inicial, motor o pantalla de inicio. La pantalla **Vista previa de cambios** muestra lo que difiere de la Vanilla.
3. Pulsa **Generar nueva ROM**, elige la carpeta y el nombre, marca lo que quieres grabar y confirma.
4. Opcional: **Guardar proyecto (.fmproj)** para continuar después.

### Qué puede grabar la generación (cada ítem es opcional)

- ROM (`.bin` + `.cue`) y/o copia `.iso`;
- changelog (`.md`);
- parche `.bps` + `manifest.json` (y, a su lado, el Aplicador para jugadores);
- proyecto `.fmproj` con el mismo nombre.

La imagen generada se verifica (tamaño, ISO 9660, EDC/ECC de los sectores cambiados, solo los archivos esperados modificados y SHA-256). La generación se puede cancelar; no queda nada a medias en la carpeta de salida.

## Proyectos `.fmproj`

- **Abrir proyecto (.fmproj)…** valida el archivo y abre el diálogo «Qué importar del proyecto»: una casilla por categoría que **difiere de la Vanilla**, con el conteo (cartas, fusiones, duelistas, pools…). Solo se aplica lo marcado; los conflictos con lo que ya editaste se listan antes.
- **Extraer proyecto de una ISO de mod…** es otra función: compara la ISO de un mod con la Vanilla y crea un `.fmproj`, sin cargar el mod. Además de lo que la suite edita, recupera la **pantalla de título** (logo y fondo, reconstruidos del disco) y el **arte de las cartas** (imagen grande y miniatura, copiadas fielmente del disco, solo las que difieren de la Vanilla). Atención: ese arte es de terceros; confirma con el autor del mod antes de compartir el `.fmproj`.
- Formato: ver [docs/FMPROJ.md](docs/FMPROJ.md).

## Parche `.bps` y Aplicador

El `.bps` es un parche binario (formato de byuu/higan) creado contra tu Vanilla. El `manifest.json` a su lado registra la base esperada y el SHA-256 del resultado. El **Aplicador** (`FM_Patcher.exe`) abre la Vanilla del jugador, comprueba que es la base correcta, aplica el parche, verifica el hash y graba la nueva imagen. No hace falta Python ni instalar este programa.

## Estructura del repositorio

```
core/        núcleo: lectura/escritura del disco, cartas, fusiones, drops, mazo inicial, motor, proyecto
services/    lógica sin interfaz (sesión, generación, parche BPS, i18n, preferencias…)
webui/       interfaz actual (pywebview): api.py, app.py, static/ (HTML, CSS, JS, fuente)
patcher/     Aplicador de parches (stdlib + tkinter)
locales/     textos en pt, en y es
legacy/      interfaz antigua en Tk, mantenida como referencia (ver legacy/README.md)
assets/      icono de la aplicación
tools/       build del ejecutable y generación del icono
docs/        documentación
```

## Qué cambió respecto al original

Este proyecto es un fork de [ZeuskaF/ygo-fm-rom-suite](https://github.com/ZeuskaF/ygo-fm-rom-suite). Respecto a él:

1. **Nueva interfaz web** (pywebview, WebView2) con tema claro/oscuro e idiomas PT, EN y ES, en lugar de la interfaz Tk.
2. **Capa `services/` sin interfaz**, que concentra la lógica antes atada a `gui.py` y la usa la nueva interfaz (y la antigua).
3. **Base siempre Vanilla**, validada por la firma (SHA-256) de `SLUS`, `WA_MRG.MRG` y `SU.MRG`; el flujo nuevo no usa un mod como base.
4. **Proyectos `.fmproj`** (solo las diferencias con la Vanilla, con conflictos): abrir con **importación selectiva por categoría** y **extraer** de una ISO de mod como función separada.
5. **Generación con salidas opcionales** (`.bin`+`.cue`, `.iso`, changelog, parche, proyecto), salida temporal publicada solo al final, **verificación de la imagen** y **cancelación**.
6. **Parche `.bps` + `manifest.json`** (BPS en Python puro, verificado aplicándolo a una copia) y **Aplicador** independiente para jugadores.
7. **Internacionalización** en tres idiomas, con todos los textos en catálogos (`locales/`), incluidos los mensajes del núcleo.
8. **Empaquetado con PyInstaller** (`tools/build_exe.ps1`), autotest del ejecutable (`--selftest`) y avisos de terceros.
9. **Pantalla de inicio, Vista previa de cambios, Registro, Preferencias y Zona de peligro** en la nueva interfaz, además de «Igualar categorías» e «Igualar pesos» en Drops e «Ir al primer error» en Cartas.
10. **Auditoría de compatibilidad del núcleo:** validación que bloquea exportaciones inválidas, motor de drops reescrito (multiplicador de 1 a 100), informe de bytes modificados y límite de las descripciones.
11. **Correcciones:** al guardar un drop se muestra el estado real, el multiplicador de drops tiene un valor de reserva seguro, y otras listadas en [CHANGELOG.md](CHANGELOG.md).
12. **Eliminados:** la fusión de dos ISOs (`core/merger.py`), la línea de comandos, el campo «Dificultad/Agresividad IA» y el botón «+48 peso» del mazo inicial. El «Importar de mod…» por sección se sustituyó por la importación selectiva en Proyecto.
13. **Drops: tabla «Todos» e «Igualar al mazo».** La pestaña «Todos» lista todos los drops del duelista (unión de los tres pools) en una tabla con un peso por categoría, edición directa de celdas, sumas en vivo (2048) y deshacer; «Igualar al mazo…» reemplaza las categorías elegidas por las cartas del mazo del oponente, con peso igual (cada duelista usa su propio mazo en el modo «todos los 39»), con vista previa y deshacer.
14. **Pestaña «Ausentes», mazo inicial más claro y Proyecto adaptable.** «Ausentes» es una pantalla propia dentro de Drops: lista las cartas que ningún duelista suelta (búsqueda, filtro por tipo, orden), permite marcar carta por carta el/los pool(s) de destino (SA-POW/BCD/SA-TEC) y el peso inicial (16 por defecto), muestra el resumen (cartas y suma antes → después, cierra en 2048) y aplica en lote con deshacer. En el mazo inicial cada pool aparece como «Pool N · contenido · N sorteos» (los sorteos no son editables), con «Sortea X carta(s) por mazo» y el total «= 40 cartas». La pantalla Proyecto usa todo el ancho del marco.
15. **Extraer proyecto recupera la pantalla de título y el arte de las cartas.** Además de lo que la suite ya edita, el `.fmproj` extraído de una ISO de mod trae el logo y el fondo de la pantalla de título (reconstruidos del disco) y el arte de las cartas (imagen grande y miniatura copiadas fielmente, solo las que difieren de la Vanilla, en el campo opcional `art_raw`, sin cambiar la versión del formato). Los proyectos antiguos siguen abriendo. El negro del arte importado en RGB ahora sale opaco (0x8000), como en la Vanilla.
16. **Orden por columna, pantalla de título del `.fmproj` y exportar solo el arte.** Haz clic en el encabezado de cualquier tabla para ordenar (otro clic invierte; un tercero vuelve al orden original); vale para Cartas, Fusiones (por par y grupos), Oponentes, Drops (incluidos Todos y Ausentes), la previa de cambios y los diálogos, y es solo visual. Abrir un `.fmproj` ahora carga de verdad el logo y el fondo de la pantalla de título (pestaña Pantalla de título con previa, previa de cambios, generación y al guardar el proyecto). La previa de cambios usa todo el ancho y suma la categoría **Arte**. **Exportar arte (PNG)** guarda solo la ilustración interna de la carta (102×96, con transparencia), no el marco compuesto.
17. **Avisos del núcleo en el idioma de la interfaz.** Los avisos y errores que el núcleo escribe en español (simulación de la previa, conversores de la pantalla de título, abrir/guardar/extraer proyectos, motor de drops) ahora salen en PT, EN o ES según la interfaz; lo que no tiene traducción conserva el texto original.
18. **Interfaz Tk antigua mantenida en `legacy/`**, solo como referencia hasta la 1.0.

## Créditos y licencias

- Proyecto original: **ZeuskaF**, [ygo-fm-rom-suite](https://github.com/ZeuskaF/ygo-fm-rom-suite) — licencia MIT. El aviso de copyright original está en [LICENSE](LICENSE).
- Este fork fue desarrollado por **Iago**, con la coautoría de **Claude** (Anthropic), que consta en los commits.
- Fuente **Inter** (SIL Open Font License 1.1) — `webui/static/fonts/OFL.txt`.
- Componentes de terceros del ejecutable (pywebview, pythonnet, etc.): [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Aviso legal

*Yu-Gi-Oh!* y *Yu-Gi-Oh! Forbidden Memories* son marcas y derechos de autor de Konami Digital Entertainment y Kazuki Takahashi. Este proyecto es independiente y sin fines comerciales, orientado a investigación, preservación y modding. **Aquí no se distribuye ninguna ROM, ISO ni dato propietario del juego**: usa solo tu propia copia legítima.
