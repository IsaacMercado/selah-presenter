# Selah Presenter

[![CI](https://github.com/IsaacMercado/selah-presenter/actions/workflows/ci.yml/badge.svg)](https://github.com/IsaacMercado/selah-presenter/actions/workflows/ci.yml)

**Selah Presenter** es una aplicación para iglesia en **wxPython** con cinco
pestañas a la izquierda y un panel fijo de historial y reproducción a la
derecha:

- **Himnos**: lista y búsqueda de los 614 himnos, diapositivas originales de
  `Letra/`, sincronización por los tiempos del XML y **Proyectar letra** cuando
  el XML trae `<text>` extraído.
- **Citas**: navegador bíblico por categorías, libros, capítulos y versículos,
  textos guardados y gestor de Biblias JSON/MyBible.
- **Videos**: búsqueda en YouTube con miniatura, título, canal y duración,
  además de URL directa y archivos locales.
- **Servicio**: plan ordenado con duplicados y notas, guardable como JSON.
- **Letras**: editor de tipografía, color, sombra, márgenes y fondo para los
  textos proyectados.
- **Derecha**: historial de todo lo mostrado (himnos, versículos, textos,
  videos y YouTube) y el panel de transporte. No cambia al pasar de pestaña.

## Video incrustado (`wid`)

mpv solo puede incrustarse con `wid` en **X11/XWayland**; en Wayland nativo no
existe un ID de ventana X11 que pasarle. Por eso la app fuerza
`GDK_BACKEND=x11` al arrancar. El video se dibuja dentro del panel
“Vista integrada” y se redimensiona con la ventana.

Si prefieres Wayland nativo:

```bash
SELAH_PRESENTER_NATIVE_WAYLAND=1 ./scripts/uv run selah-presenter
```

En ese caso la vista integrada no está disponible y el video se abre en una
ventana de mpv (ESC o Q la cierran).

En YouTube el arranque puede tardar unos segundos; el panel derecho muestra
“Cargando… N s”. El selector **Calidad** permite pedir 1080p, 720p, 480p, 360p,
240p o Auto antes de reproducir. Los errores de audio y video terminan en un
estado visible; la pausa se sincroniza con mpv y el timeout de inicio solo se
aplica mientras el contenido sigue cargando. Las búsquedas usan timeout y
reintentos acotados; una búsqueda nueva descarta la respuesta de la anterior.

## Segunda pantalla

Todo lo que se proyecta vive en **una sola ventana** (`ui/projection.py`) con
una máquina de estados: `hidden`, `slide`, `text`, `video` y `text_video`.

- **slide**: imagen de la diapositiva del himno.
- **text**: título y cuerpo dibujados por wx.
- **video**: mpv incrustado con `wid` (YouTube, URL o archivo).
- **text_video**: video de fondo en bucle (los fondos animados de
  `data/backgrounds/`) y el texto como subtítulo **ASS** que dibuja libass
  sobre el video. Una sola ventana y una sola instancia de mpv.

Cada acción reemplaza lo anterior: si se proyecta un texto se detiene el video,
si se abre un video se corta el himno, y el sincronizado de diapositivas solo
sigue actualizando la pantalla mientras el modo sea `slide`. Al proyectar un
texto se detiene el himno que estuviera sonando (un solo elemento activo).

La ventana se coloca sin bordes en la segunda pantalla; con una sola pantalla
se abre como ventana normal. `ESC` detiene el video, deja la pantalla en negro
y oculta la ventana. Si mpv no puede incrustarse (Wayland nativo), el video se
abre en una ventana propia a pantalla completa y en la pantalla secundaria si
existe. Para `text_video`, el subtítulo ASS es obligatorio: si libass no puede
cargarlo, se detiene el fondo y se vuelve al panel de texto para no proyectar
una imagen sin contenido.

## Instancia única

Al abrir un archivo con el programa (o al ejecutar
`./scripts/uv run selah-presenter archivo.mp4`) se busca una instancia
abierta; si existe, se le reenvía el pedido y el segundo proceso termina.

Antes de cargar wx se adquiere un lock de proceso asociado a `data/` y se
mantiene durante toda la vida de la aplicación. Si otra instancia todavía está
arrancando, el segundo proceso reintenta el reenvío durante unos segundos. Si
el lock está ocupado pero el canal no responde, se cierra sin abrir una segunda
ventana ni escribir sobre los mismos datos.

```bash
./scripts/uv run selah-presenter                     # abre o levanta la ventana
./scripts/uv run selah-presenter video.mp4           # agrega el video al historial
./scripts/uv run selah-presenter https://youtu.be/…  # agrega el video de YouTube
./scripts/uv run selah-presenter lista.json          # carga la lista
```

El canal principal es un socket `AF_UNIX` llamado `selah-presenter-<id>` en el
directorio temporal (Linux, macOS y Windows 10+) o, como respaldo, TCP en
`127.0.0.1` con archivo de puerto y token local. Los mensajes son JSON por línea.
El servidor los encola antes de crear la interfaz y un timer de wx los procesa
en el hilo principal.

Durante la migración también se escucha el socket histórico `himnario-wx-<id>`
y se detecta una versión anterior todavía abierta. Una instalación antigua no
conoce el lock: si ambas versiones arrancan exactamente a la vez y la antigua
gana la carrera antes de publicar su socket, pueden quedar dos procesos. La
recomendación es cerrar la versión anterior antes de actualizar.
No se usan `wx.Server`/`wx.Client`: en Linux dependen de propiedades de X11 y en
Windows de DDE, y están atados a una ventana.

## Historial y reproducción

El panel derecho (fuera del `Notebook`, visible en las tres pestañas) tiene dos
partes:

- **Historial**: cada vez que se muestra o reproduce algo se agrega arriba. Si
  se repite, se mueve al principio en lugar de duplicarse. Cada fila tiene la
  miniatura, el tipo (himno, versículo, texto, video, YouTube) y cuatro botones:
  **mostrar en pantalla y reproducir**, **solo reproducir**, **añadir al plan
  de servicio** y **eliminar del historial**. Arriba están **Abrir** (cargar
  una lista guardada), **Guardar** (exportar el historial a JSON) y **Limpiar**.
- **Transporte**: anterior, reproducir/pausar, detener, siguiente, barra de
  posición, tiempo, volumen y calidad. Todas las pestañas usan este mismo
  panel; en ellas solo quedan los botones que *inician* la reproducción
  (`Reproducir`, `Proyectar`).

El historial se guarda en el directorio de datos del usuario y se restaura al
abrir. Las listas exportadas usan el mismo formato JSON, así que también sirven
como respaldo. Las miniaturas de YouTube se descargan en segundo plano y se
cachean en el directorio de caché del usuario, con límites LRU en memoria y
disco, TTL de siete días y reintento tras fallos. Todas las filas que esperan una
misma miniatura reciben la imagen cuando termina.

El modelo es `PlaylistItem` (`src/selah_presenter/playlist.py`): `kind`
(himno, versículo, texto, video, YouTube), `title`, `ref`, `subtitle`, `body`,
`thumbnail`, `duration` y `background` (video de fondo opcional para textos).
El mismo elemento sirve para el historial, para las listas guardadas y para
reproducirlo de nuevo.

## Plan de servicio

La pestaña **Servicio** mantiene una lista ordenada para el culto, distinta del
historial:

- El botón **+** de cada fila del historial agrega ese elemento al final del
  plan.
- **Subir** y **Bajar** cambian el orden; **Duplicar** repite una entrada sin
  moverla de sitio; **Nota…** agrega una indicación por entrada; **Eliminar** y
  **Limpiar** quitan entradas.
- **Proyectar** y **Reproducir** usan el mismo transporte y vuelven a registrar
  el elemento en el historial.
- **Guardar…** y **Abrir…** usan JSON. Si existe
  `servicio.json` en el directorio de datos del usuario, se carga al arrancar y
  los cambios posteriores se guardan automáticamente.

El plan conserva duplicados y orden manual a propósito; no usa la semántica MRU
del historial. El modelo está en
`src/selah_presenter/service_plan.py` y la interfaz en
`src/selah_presenter/ui/service_tab.py`.

## Navegador bíblico

La pestaña **Citas** agrupa los libros por categoría (Pentateuco, Históricos,
Poéticos, Profetas, Evangelios, Cartas y Apocalipsis) en una cuadrícula con
color, abreviatura y nombre. El filtro superior busca por nombre o abreviatura.
Al elegir un libro aparecen sus capítulos; al elegir un capítulo se listan sus
versículos y se muestra el texto del versículo seleccionado. Desde allí se puede
proyectar el versículo, proyectar el capítulo o guardarlo como cita.

La agrupación usa la posición canónica del libro, no su número interno, porque
los módulos MyBible y el JSON numeran distinto. La lógica está en
`src/selah_presenter/bible_navigation.py` y la interfaz en
`src/selah_presenter/ui/quotes_tab.py`.

## Editor de letras

La pestaña **Letras** ajusta el texto proyectado: fuente, tamaño de título y
cuerpo, color, negrita, cursiva, alineación, contorno, sombra y márgenes. El
texto de muestra y la vista previa usan el fondo seleccionado. El estilo se
guarda en `text_style.json` y se aplica a las proyecciones nuevas y al replay
desde el historial.

El selector de fuente omite familias de símbolos, emoji e iconos, que libass
terminaría reemplazando por la fuente por defecto. La vista previa usa un área
16:9 y la misma proporción que el subtítulo ASS para que el tamaño coincida con
la proyección. Si una fuente guardada no está disponible, se usa `DejaVu Sans` y
se avisa.

El estilo es **global**: **Aplicar a los textos** lo guarda y lo deja activo para
todos los textos; **Probar en pantalla** proyecta el texto de muestra con el
estilo y el fondo actuales. No hay asignación por elemento en esta versión.

En **Himnos**, cuando el XML tiene letras extraídas (`<text><verse>`), aparece
**Proyectar letra** con la opción de toda la letra o un verso. Esa proyección usa
el mismo estilo y fondo que Citas. **Proyectar** sigue mostrando las diapositivas
originales.

- La galería lista videos e imágenes del directorio de datos del usuario y de
  `data/backgrounds/`. **Usar fondo** guarda el fondo para textos; **Quitar** lo
  desactiva; **Elegir imagen…** copia una imagen al directorio de fondos.
- **Generar fondo…** abre una ventana aparte con escena, paleta, tamaño, FPS,
  semilla, fase y duración. **Vista previa** produce un PNG temporal y
  **Generar video** crea un MP4 que se agrega y activa en el editor.
- La generación corre en segundo plano y se cancela al cerrar la aplicación.
  Requiere `moderngl`/`numpy` del grupo `dev` (`./scripts/uv sync`) y `ffmpeg`.
  La galería y la vista previa de imágenes funcionan sin ese grupo; la vista
  previa de videos solo necesita `ffmpeg`.

Especificaciones: `docs/lyrics-editor.md` y `docs/background-generator.md`.

## Datos

Por defecto se intenta usar el proyecto hermano `../himnario`. Si allí faltan
`Letra/` o `Musica/`, se usan las copias locales de `data/`; el XML se toma de
`data/data.xml`. Para forzar otro árbol:

```bash
SELAH_PRESENTER_DATA=/ruta/a/himnario ./scripts/uv run selah-presenter
```

Estructura esperada:

```
himnario/
  data/data.xml            # generado por scripts/extract_data.py
  scripts/data.xml         # metadatos (número y título)
  Letra/<carpeta>/01.jpg ...
  Musica/Cantado/<carpeta>.mp3
  Biblia/rv1960.json
  Contenido/contenido.json
```

Los recursos del himnario siguen siendo de solo lectura. Los datos editables se
guardan por usuario mediante `platformdirs`:

- Datos: citas, historial y Biblias.
- Configuración: versión bíblica seleccionada.
- Caché: miniaturas y ASS temporal.
- Logs: diagnóstico rotativo.

En Linux, por ejemplo, las ubicaciones por defecto son
`~/.local/share/selah-presenter/`, `~/.config/selah-presenter/`,
`~/.cache/selah-presenter/` y `~/.local/state/selah-presenter/log/`. En una
instalación nueva se copian los datos editables que existan en el antiguo
`data/` del proyecto; el original no se modifica ni se elimina.

Las citas se siembran desde `../himnario/Contenido/contenido.json` la primera
vez. La RV1960 en JSON de `../himnario/Biblia/` se mantiene como versión
integrada.

Variables disponibles:

- `SELAH_PRESENTER_DATA`: árbol de medios del himnario.
- `SELAH_PRESENTER_USER_DATA`: raíz de datos editables.
- `SELAH_PRESENTER_CONFIG`: configuración.
- `SELAH_PRESENTER_CACHE`: caché.
- `SELAH_PRESENTER_LOG_DIR`: logs.
- `SELAH_PRESENTER_CONTENT`, `SELAH_PRESENTER_HISTORY`,
  `SELAH_PRESENTER_BIBLES` y `SELAH_PRESENTER_THUMBNAILS`: overrides puntuales.

Las variables antiguas `HIMNARIO_DATA`, `HIMNARIO_CONTENT`,
`HIMNARIO_HISTORY` y `HIMNARIO_NATIVE_WAYLAND` siguen aceptándose durante la
migración. Si ambas variantes están definidas, gana la que empieza por
`SELAH_PRESENTER_`. Las rutas relativas se resuelven contra el directorio actual
y `~` se expande al home del usuario.

Los errores y eventos de diagnóstico se registran en el directorio de logs con
rotación automática.

El historial, las citas y la configuración bíblica se guardan mediante archivos
temporales y reemplazo atómico. Se conserva una copia `.bak` de la última
versión válida; si un archivo principal está corrupto, se renombra con el
sufijo `.corrupt-<timestamp>` y la aplicación intenta recuperar la copia antes
de continuar con datos iniciales.

## Extraer tiempos de las diapositivas

`scripts/extract_data.py` recorre los videos de `data/Video/`, detecta cuándo
cambia la imagen y escribe los tiempos en `data/data.xml`, que es el XML que lee
la app. `scripts/data.xml` solo tiene los metadatos (número y título).

```bash
# Procesa todos los videos y actualiza data/data.xml
./scripts/uv run python scripts/extract_data.py all --jobs 4

# Probar primero unos pocos himnos
./scripts/uv run python scripts/extract_data.py extract --only 1,100,570 --force

# Ver qué detectó un himno concreto (video y MP3)
./scripts/uv run python scripts/extract_data.py inspect 1

# Reconstruir el XML desde la caché, sin volver a abrir los videos
./scripts/uv run python scripts/extract_data.py build

# Revisar imágenes faltantes, tiempos raros y MP3 más cortos que el video
./scripts/uv run python scripts/extract_data.py verify

# Generar un override manual con whisper.cpp + Tesseract (para casos raros)
./scripts/uv run python scripts/extract_data.py manual 330 --dry-run
./scripts/uv run python scripts/extract_data.py manual 330 --force
```

El resultado de cada himno se guarda en `data/timings/<número>.json`. Si el
video o el MP3 cambian, o si cambian los parámetros, ese himno se vuelve a
procesar; los demás se reutilizan. `--force` ignora la caché. La primera
ejecución completa tarda aproximadamente 30–60 minutos con `--jobs 4`; después
solo se procesan los himnos que hayan cambiado.

Los tiempos corregidos a mano se guardan en `data/timings/manual/<número>.json`
y `build` les da prioridad sobre la caché automática. El himno 330 usa uno de
esos overrides porque su MP3 y su video son interpretaciones distintas; los
tiempos se tomaron del MP3 con whisper.cpp y Tesseract.

El comando `manual` genera ese override automáticamente:

- Hace OCR de cada diapositiva con Tesseract (`spa`).
- Transcribe el MP3 con whisper.cpp (`-l es`).
- Alinea la primera línea de cada diapositiva con los segmentos transcritos.
- Escribe `data/timings/manual/<número>.json`.

Por defecto usa `~/.cache/whisper.cpp/ggml-base.bin`; se puede cambiar con
`--model`. `--dry-run` muestra la alineación sin escribir. `--force` sobrescribe
un override existente. `--source video` transcribe el audio del video en vez del
MP3. `--prompt` usa la letra del OCR como prompt de whisper (puede empeorar si
el OCR tiene mucho ruido).

Para revisar un override:

```bash
./scripts/uv run python scripts/extract_data.py inspect 330
```

Algunos MP3 traían mal el encabezado de duración (012, 022, 030, 041, 144, 230 y
473). Se repararon con `mp3val -f`; los originales quedaron en
`data/Musica/Cantado_backup/`.

**Los tiempos quedan en la línea de tiempo del MP3, no la del video.** El video
y el MP3 no siempre empiezan igual: en este himnario el audio del video suele
estar entre 0,5 s y 1 s retrasado respecto al MP3. Por eso el script mide el
desfase de audio de cada himno con correlación cruzada (necesita `ffmpeg`) y lo
resta. Sin ese ajuste la letra entra tarde aunque los tiempos del video sean
correctos. Se puede desactivar o forzar con `--audio-offset none` o
`--audio-offset 0.537`.

El detector compara una versión reducida de cada fotograma contra las imágenes
de `Letra/` y exige que la diapositiva se mantenga `--settle` segundos (0,3 por
defecto). Después afina el inicio con la diferencia entre fotogramas, para
quedar en el comienzo del fundido y no en su punto medio.

Si la app usa otro árbol de datos:

```bash
./scripts/uv run python scripts/extract_data.py all \
    --data-dir /ruta/a/datos --output-xml /ruta/a/himnario/data/data.xml
```

La app consulta la posición del reproductor cada `TICK_MS` (50 ms en
`playback.py`). Si se sube ese valor, la letra vuelve a entrar tarde aunque
los tiempos del XML sean exactos.

## Uso

```bash
./scripts/uv          # uv sync --locked
./scripts/uv run selah-presenter
```

`scripts/uv` solo es necesario para compilar wxPython (usa el wxWidgets de
Homebrew). Si el wheel ya está en la caché de uv, `uv run` funciona igual.

## Requisitos del sistema

- Python 3.12 o posterior.
- wxPython 4.3.2; en Linux puede requerir compilación y cabeceras GTK/GL.
- `mpv` y `libmpv` para audio y video.
- `ffmpeg` para el generador de fondos y el extractor de tiempos.
- OpenGL 3.3 para generar fondos animados.
- X11/XWayland para incrustar video; Wayland nativo usa una ventana externa.
- Fuente elegida en **Letras** (por defecto `DejaVu Sans`) disponible para
  fontconfig/libass en los subtítulos ASS.
- Conexión a Internet para YouTube y el catálogo de Biblias.

Las dependencias Python se instalan con `uv` desde `pyproject.toml` y
`uv.lock`. El wheel no incluye los binarios del sistema.

## Pruebas

La suite unitaria es hermética y no necesita el corpus externo, GUI ni mpv:

```bash
./scripts/uv run python -m unittest discover -s tests/unit -t .
```

Las pruebas de integración usan el corpus real y OpenGL cuando están
disponibles; si faltan, se marcan como omitidas:

```bash
./scripts/uv run python -m unittest discover -s tests/integration -t .
```

Las pruebas gráficas de proyección se activan explícitamente con una pantalla.
En Linux se pueden ejecutar bajo Xvfb:

```bash
SELAH_PRESENTER_GUI_TESTS=1 xvfb-run -a \
    ./scripts/uv run python -m unittest \
    tests.integration.test_projection_gui
```

Para medir cobertura:

```bash
./scripts/uv run coverage run --branch \
    -m unittest discover -s tests/unit -t .
./scripts/uv run coverage report
```

GitHub Actions ejecuta lint, formato, pruebas unitarias, cobertura, la suite de
integración y la construcción del wheel.

## Atajos

- **Himnos**: `Espacio` pausa/reanuda, `←`/`→` himno anterior/siguiente, `P`
  proyectar, `ESC` detener.
- **Proyección**: `ESC` detiene el video, deja la pantalla en negro y oculta
  la ventana; `F11` pantalla completa (una sola pantalla).
- **Videos**: doble clic en un resultado reproduce en la vista integrada
  (mpv + `wid`); el botón de pantalla lo proyecta en la segunda pantalla. `ESC`
  dentro de la proyección o **Detener** en el panel la detienen.

## Biblias MyBible

En **Citas** hay un selector de versión y el botón **Gestionar biblias…**:

- **Descargar…** abre el catálogo del registro de MyBible y muestra las Biblias
  en español (124 en el momento de escribir esto).
- **Importar archivo…** acepta un módulo `.SQLite3` de MyBible.
- **Eliminar** borra módulos descargados (no la versión JSON integrada).
- **Usar seleccionada** fija la versión por defecto.

Las Biblias se descargan únicamente por HTTPS desde el registro público que usa
la app MyBible:

- Registro: `https://mybible.zone/repository/registry/registry.zip`
- Espejo del registro: `https://mybible.infoo.pro/registry.zip`
- Hosts de módulos: `https://mybible.zone/repository/modules/%s.zip`,
  `https://mybible.infoo.pro/m/%s.zip`
- Página de módulos: `https://mybible.zone/modules/`

Cada módulo es un SQLite con las tablas `info`, `books` y `verses`. El gestor
lee esas tablas directamente y limpia el marcado de MyBible (`<pb/>`, `<f>`,
números Strong, etc.). Los módulos conservan sus licencias y derechos de autor;
revisa cada uno antes de redistribuirlo.

Las descargas tienen límites de tamaño, se validan en un archivo temporal antes
de publicarse y nunca borran una versión válida si el candidato falla. Si ya
existe un módulo con el mismo nombre, la interfaz pide confirmación antes de
reemplazarlo. La descarga del catálogo y de módulos se ejecuta como tareas de la
aplicación; mientras una descarga está en curso no se puede cerrar el catálogo,
evitando una instalación silenciosa a medias.

## Fondos animados

Generador de videos de fondo en bucle para proyectar letras y textos detrás
(`src/selah_presenter/backgrounds/`). También se abre desde **Letras → Generar
fondo…**. Renderiza con **moderngl** (OpenGL headless, sin ventana) y codifica
con **ffmpeg**; requiere el grupo `dev`.

```bash
./scripts/uv run python -m selah_presenter.backgrounds list
./scripts/uv run python -m selah_presenter.backgrounds still aurora --out /tmp/aurora.png
./scripts/uv run python -m selah_presenter.backgrounds generate aurora --palette ocean
./scripts/uv run python -m selah_presenter.backgrounds generate clouds --palette dawn \
    --seed 3 --duration 12 --out data/backgrounds/
```

Escenas: `gradient` (manchas de color), `aurora` (cortinas de luz con estrellas),
`clouds` (cielo con nubes) y `rays` (haces de luz). Paletas: `dusk`, `night`,
`ocean`, `violet`, `ember`, `dawn`, `sand` y `mist`.

Ajustes útiles: `--size 1920x1080`, `--fps 30`, `--duration`, `--zoom`,
`--detail`, `--grain`, `--safe` (oscurece el centro para que el texto se lea) y
`--encode-timeout`. `--colors "#102030,#405060,..."` reemplaza la paleta; los
colores faltantes se completan alternando los dados con menos brillo.

Los nombres de salida incluyen escena, paleta, resolución, semilla, FPS y
duración. Si el archivo ya existe hay que añadir `--force`; una ejecución normal
no sobrescribe nada.

El bucle es perfecto por construcción: todo se anima con la fase `u_phase`
(0..1) y funciones periódicas, así que el frame final empalma con el primero.
El comando mide ese empalme al terminar (`bucle: salto … x1.01, ok`). Las cuatro
escenas se prueban con todas las paletas, determinismo y fase 0/1.

Los MP4 se codifican en H.264 `yuv420p` con `+faststart` (unos 3–5 MB por cada
12 s en 1080p). La escritura es atómica: ffmpeg trabaja sobre un temporal y solo
se publica el archivo final si termina correctamente. stderr se drena a un
archivo para evitar bloqueos y el proceso se cancela al interrumpir la CLI.

```bash
mpv --loop-file=inf --no-audio data/backgrounds/<archivo>.mp4
```

La proyección de texto sobre video con ASS ya está integrada. La exportación
independiente de un video con la letra quemada sigue pendiente.

## Estado

Implementado: Himnos, Citas con gestor de Biblias (JSON + MyBible), Videos
(búsqueda en YouTube con miniaturas, URL y archivos locales), historial/listas
con panel de reproducción único, segunda pantalla unificada con texto sobre
video, instancia única por socket y el generador de fondos animados
(`python -m selah_presenter.backgrounds`).
Pendiente: selector de fondo para textos/versos en la interfaz, paginar
capítulos largos y más detalles de diseño.

El estado detallado por fases, sus dependencias y criterios de aceptación se
mantienen en [ROADMAP.md](ROADMAP.md).
