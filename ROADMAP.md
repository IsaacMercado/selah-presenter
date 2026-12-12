# Hoja de ruta de Selah Presenter

Estado de la planificación: **4 de diciembre de 2026**.

La aplicación ya está publicada en `IsaacMercado/selah-presenter`, rama `main`.
El commit base de esta hoja de ruta es `f6671a8` (*Initial commit: Selah
Presenter*).

## Cómo se controla el avance

- Una fase solo se marca como completada cuando cumple todos sus criterios de
  salida.
- Cada fase debe incluir pruebas de regresión para el comportamiento que
  modifica.
- Los cambios funcionales no se mezclan con migraciones de datos, nombres o
  infraestructura.
- Cada lote debe dejar `main` ejecutable y actualizar esta hoja de ruta.
- Las tareas movidas a otra fase se registran explícitamente; no se eliminan sin
  justificación.

## Panel de fases

| Fase | Estado | Depende de |
| --- | --- | --- |
| 0. Identidad y primera publicación | Completada | — |
| 1. Red de seguridad y CI | Completada | Fase 0 |
| 2. Integridad de datos | Completada | Fase 1 |
| 3. Instancia única e IPC | Completada | Fase 1, fase 2 |
| 4. Reproducción y proyección | Completada | Fase 1 |
| 5. Red, tareas y miniaturas | Completada | Fase 1 |
| 6. Rutas y empaquetado | Completada | Fase 2 |
| 7. Generador de fondos | Completada | Fase 1 |
| 8. Arquitectura y testabilidad | Completada | Fase 4 |
| 9. Rendimiento medido | Completada | Fases 3, 4 y 5 |
| 10. Funciones de producto | En curso | Fase 8 |

---

## Fase 0 — Identidad y primera publicación

**Estado:** completada.

**Objetivo:** dejar de usar la identidad de ejemplo y publicar una base estable.

Completado:

- [x] Distribución `selah-presenter`.
- [x] Paquete Python `selah_presenter`.
- [x] Comando `selah-presenter`.
- [x] Nombre visible **Selah Presenter**.
- [x] README, imports, tests y user agents actualizados.
- [x] Variables `SELAH_PRESENTER_*` con compatibilidad temporal para
      `HIMNARIO_*`.
- [x] `uv sync --locked`, 82 tests, Ruff y wheel verificados.
- [x] Primer commit y rama `main` publicados en `origin`.

Trasladado a fases posteriores:

- [x] Renombrar el socket interno `himnario-wx`; completado en la fase 3. Se
      conserva un alias temporal para versiones anteriores.
- [ ] Renombrar la carpeta raíz del repositorio, si se decide hacerlo. No es
      necesario para la identidad del paquete y corresponde a la fase 6.
- [ ] Migrar `data/` a rutas de usuario. Corresponde a la fase 6.

Deuda conocida al cerrar la fase:

- `tests/test_extract_data.py` no pasaba el formateador antes del primer commit;
  resuelto en la fase 1.
- La suite no cubre reproducción, proyección, GUI, caché de miniaturas ni
  procesos externos; resolverlo progresivamente desde la fase 1.

---

## Fase 1 — Red de seguridad y CI

**Estado:** completada.

**Objetivo:** poder modificar reproducción y persistencia con pruebas que
detecten regresiones.

Tareas:

- [x] Configurar CI para lint, formato, tests unitarios y construcción del wheel.
- [x] Separar pruebas unitarias de integración con datos externos, mpv, OpenGL
      y ffmpeg.
- [x] Crear fixtures propios para himnario, Biblia, historial y citas.
- [x] Crear un reproductor falso y utilidades de reloj/timer.
- [x] Normalizar el formato pendiente de `tests/test_extract_data.py`.
- [x] Añadir logging mínimo y un manejador global de errores.
- [x] Medir una cobertura inicial sin fijar todavía un porcentaje arbitrario.

Evidencia:

- 83 pruebas unitarias herméticas.
- 10 pruebas de integración locales cuando hay corpus, OpenGL, ffmpeg y libmpv;
  se omiten limpiamente cuando faltan.
- Cobertura inicial: **20 %**, sin umbral artificial.
- Workflow `CI` con los jobs *Lint, unit tests and coverage* y *Build
  distribution*.
- Ejecución de CI validada: `47428331041`.
- Commits: `fc49f0a`, `c1ea7df` y `f1b4758`.
- Logs rotativos, actualmente en el directorio de logs del usuario.

Criterio de salida:

- [x] CI reproducible sin depender del corpus externo.
- [x] Pruebas de integración ejecutables de forma explícita.
- [x] Reproductor falso reutilizable por las fases 4 y 8.

---

## Fase 2 — Integridad de datos

**Estado:** completada.

**Objetivo:** impedir pérdida de historial, citas o Biblias.

Tareas:

- [x] Helper único de escritura atómica con temporal, `fsync` y reemplazo.
- [x] Aplicarlo a historial, citas y configuración bíblica.
- [x] Persistir una copia candidata antes de modificar el estado en memoria.
- [x] Conservar archivos corruptos y recuperar la aplicación sin borrar datos.
- [x] Validar esquema y entradas por tipo en playlists y contenido.
- [x] Descargar e importar Biblias mediante staging y validación previa.
- [x] No reemplazar ni borrar una Biblia válida por un candidato inválido.
- [x] Añadir límites de descarga/descompresión y usar solo HTTPS.
- [x] Añadir `BibleManager.close()` y un refresco por operación.

Evidencia:

- `storage.py` centraliza temporales, `fsync`, reemplazo, copias `.bak` y
  cuarentena `.corrupt-<timestamp>`.
- Historial y citas restauran automáticamente la última copia válida.
- Importaciones y descargas MyBible se validan en staging y piden confirmación
  antes de reemplazar un módulo existente.
- 108 pruebas unitarias y 10 de integración locales.
- Cobertura: **25 %**.
- CI validada: `47430924699`.
- Commits: `56ea03d` y `404a78c`.

Criterio de salida:

- [x] Un fallo de disco no impide reproducir ni proyectar.
- [x] Un archivo inválido nunca destruye la versión válida anterior.
- [x] Existen pruebas de escritura fallida, corrupción y colisiones.

---

## Fase 3 — Instancia única e IPC

**Estado:** completada.

**Objetivo:** garantizar que solo un proceso controle y escriba los datos.

Tareas:

- [x] Adquirir un lock antes de cargar wx y mantenerlo durante todo el proceso.
- [x] Distinguir “sin instancia”, “instancia encontrada” y “error de IPC”.
- [x] Reintentar el reenvío durante el arranque y no abrir otra UI si falla.
- [x] Verificar el servidor TCP antes de reemplazar su archivo de puerto.
- [x] Añadir autenticación con token al fallback TCP.
- [x] Renombrar el socket principal a `selah-presenter-*`.
- [x] Documentar y probar la convivencia con la instalación anterior.

Evidencia:

- `ProcessLock` usa `flock` en Unix y `msvcrt.locking` en Windows.
- El lock se adquiere antes de importar wx y se libera en un `finally`.
- El servidor IPC se inicia antes de construir `MainFrame`; los mensajes se
  encolan y se procesan con un timer de wx.
- El fallback TCP usa token local y no reemplaza un puerto activo.
- Se conserva temporalmente el listener `himnario-wx-*` para reenviar desde una
  versión anterior y permitir que una versión anterior se cierre sola.
- Prueba entre procesos reales para el lock.
- Smoke test con Xvfb: una segunda ejecución reenvió y terminó sin abrir UI.
- 120 pruebas unitarias y 11 de integración locales.
- Cobertura: **28 %**.
- CI validada: `47432819529`.
- Commit: `a52f822`.

Criterio de salida:

- [x] Dos arranques simultáneos no pueden escribir los mismos datos.
- [x] El socket histórico ya no es la identidad principal; el alias se conserva
      solo como compatibilidad temporal documentada.

---

## Fase 4 — Reproducción y proyección

**Estado:** completada.

**Objetivo:** eliminar estados inconsistentes durante la operación en vivo.

Tareas:

- [x] Corregir la reentrada del timer durante el inicio de video.
- [x] Eliminar `wx.YieldIfNeeded` de las transiciones críticas.
- [x] Separar tipo de medio y estado de reproducción.
- [x] Procesar `end-file` de audio y distinguir EOF, error y parada.
- [x] Sincronizar la pausa real de mpv y aplicar timeout solo durante carga.
- [x] Tratar `sub-add` como obligatorio para texto sobre video.
- [x] Hacer fallback a `TextPanel` si falla el subtítulo.
- [x] Corregir el fallback Wayland: fullscreen, pantalla y ventana negra.
- [x] Usar un archivo ASS único por proceso.
- [x] Separar himno seleccionado de himno en reproducción al filtrar.

Evidencia:

- `MediaKind` y `PlaybackStatus` separan tipo de contenido y estado operativo.
- El controlador acepta audio, timer, reloj, scheduler y fábrica de video
  inyectables, por lo que se prueba sin wx ni libmpv.
- Las transiciones detienen el timer y bloquean eventos reentrantes.
- Audio y video procesan `end-file`; los errores no avanzan al siguiente himno.
- El timeout solo se evalúa durante `LOADING`.
- Una pausa nativa de mpv se refleja en el siguiente tick.
- El fallback de proyección abre la ventana externa a pantalla completa en la
  pantalla secundaria.
- Los tests GUI bajo Xvfb verifican que no queda una proyección negra y que un
  fallo ASS vuelve a `TextPanel`.
- 135 pruebas unitarias y 13 de integración locales.
- Cobertura: **36 %**.
- CI validada: `47434918477`.
- Commit: `22e26d4`.

Criterio de salida:

- [x] Es imposible reproducir con el controlador en `idle`.
- [x] Todo error de audio o video termina en un estado visible.
- [x] No puede proyectarse un fondo silenciosamente sin texto.

---

## Fase 5 — Red, tareas y miniaturas

**Estado:** completada.

**Objetivo:** controlar el ciclo de vida de operaciones asíncronas.

Tareas:

- [x] Crear un gestor de tareas propiedad de la aplicación.
- [x] Añadir generación de operación para ignorar respuestas obsoletas.
- [x] Definir cancelación y comportamiento al cerrar diálogos.
- [x] Configurar timeout y reintentos de `yt-dlp`.
- [x] Validar hosts e IDs de YouTube.
- [x] Registrar todos los callbacks pendientes por miniatura.
- [x] Dejar de memorizar fallos de miniatura permanentemente.
- [x] Añadir TTL/LRU a memoria y disco.

Evidencia:

- `TaskManager` usa generaciones por clave, tokens de cancelación y descarta
  callbacks obsoletos o posteriores al cierre.
- `MainFrame` posee el gestor y lo cierra antes de destruir la interfaz.
- Las búsquedas nuevas cancelan la anterior; resultados tardíos se ignoran.
- Catálogo y descarga de Biblias usan tareas; no se puede cerrar el catálogo
  mientras una instalación sigue en curso.
- `yt-dlp` usa timeout, `noplaylist` y reintentos acotados.
- El parser acepta solo hosts reales de YouTube y valida el formato del ID.
- La caché de miniaturas notifica a todos los solicitantes, reintenta fallos,
  limita memoria/disco y aplica TTL de siete días.
- 151 pruebas unitarias y 13 de integración locales.
- Cobertura: **38 %**.
- CI validada: `47436823908`.
- Commits: `39e7650` y `e13115d`.

Criterio de salida:

- [x] Cerrar un diálogo no deja una instalación silenciosa a medias.
- [x] Una búsqueda bloqueada no inutiliza la pestaña indefinidamente.
- [x] Todas las filas que esperan una miniatura reciben notificación.

---

## Fase 6 — Rutas y empaquetado

**Estado:** completada.

**Objetivo:** que el wheel funcione fuera del árbol de desarrollo.

Tareas:

- [x] Crear e inyectar `AppPaths`.
- [x] Separar recursos, datos de usuario, configuración, caché y logs.
- [x] Migrar datos actuales con copia de seguridad.
- [x] Resolver `~`, rutas relativas y variables de entorno.
- [x] Probar el wheel en un entorno limpio.
- [x] Documentar requisitos de wxPython, mpv/libmpv, ffmpeg y OpenGL.
- [x] Decidir si se renombra la carpeta raíz: se conserva para no romper
      worktrees ni automatizaciones; no afecta al nombre del paquete.

Evidencia:

- `AppPaths` usa `platformdirs` y separa datos, configuración, caché y logs.
- La app inyecta rutas en `MainFrame`; las pestañas dejaron de depender de
  constantes globales.
- La primera ejecución copia contenido, historial, configuración, Biblias y
  miniaturas desde el antiguo `data/`; los originales permanecen intactos.
- El lock y el socket usan la identidad del directorio de datos de usuario.
- CI construye el wheel, lo instala sin dependencias en un entorno limpio y
  ejecuta CLI, backgrounds y verificación de rutas.
- 155 pruebas unitarias y 13 de integración locales.
- Cobertura: **39 %**.
- CI validada: `47439989495`.
- Commit: `a0fb8f6`.

Criterio de salida:

- [x] El wheel no escribe dentro de la instalación Python.
- [x] Los datos sobreviven a una actualización mediante migración no
      destructiva.
- [x] La instalación funciona fuera del checkout.

---

## Fase 7 — Generador de fondos

**Estado:** completada.

**Objetivo:** hacer determinista y atómica la generación de fondos.

Tareas:

- [x] Corregir GLSL indefinido en `pow` y `smoothstep`.
- [x] Probar todas las escenas y paletas.
- [x] Verificar cierre del bucle y determinismo.
- [x] Validar valores finitos y rangos de CLI.
- [x] Añadir `--force` y evitar sobrescrituras accidentales.
- [x] Codificar a temporal y publicar el MP4/PNG al finalizar.
- [x] Drenar stderr de ffmpeg y añadir timeout/cancelación.
- [x] Corregir el relleno de colores personalizados.
- [x] Aislar el monkeypatch de detección de libmpv.

Evidencia:

- Se eliminaron `pow()` con base negativa y los `smoothstep()` invertidos.
- Todas las combinaciones de escena y paleta renderizan de forma determinista
  y con movimiento.
- La CLI valida tamaño, FPS, duración, CRF, preset, zoom, detalle, safe,
  vignette, grain, timeout y valores no finitos.
- Los nombres de salida incluyen los parámetros relevantes.
- Sin `--force`, un archivo existente no se sobrescribe.
- ffmpeg escribe en temporales; MP4 y PNG se publican solo al completar.
- stderr se redirige a un archivo, evitando bloqueos por pipe.
- Un timeout, cancelación o excepción mata ffmpeg y conserva el destino previo.
- La detección de libmpv restaura `find_library` y `LD_LIBRARY_PATH`.
- Smoke real: video de 64×36 generado con bucle `x0.84 ok`.
- 170 pruebas unitarias y 15 de integración locales.
- Cobertura: **42 %**.
- CI validada: `47442474842`.
- Commit: `ebf967e`.

Criterio de salida:

- [x] Un fallo de ffmpeg no deja un MP4 parcial en el destino.
- [x] Todas las escenas pasan las pruebas de bucle y determinismo.
- [x] La CLI rechaza configuraciones inválidas o peligrosas.

---

## Fase 8 — Arquitectura y testabilidad

**Estado:** completada.

**Objetivo:** separar casos de uso, UI e infraestructura sin reescribir.

Tareas:

- [x] Extraer el núcleo de reproducción fuera de `ui/`.
- [x] Definir un protocolo de reproductor y un adaptador wx.
- [x] Extraer `AppController` y reducir responsabilidades de `MainFrame`.
- [x] Pasar interfaces reducidas a las pestañas.
- [x] Convertir errores de frontera en tipos explícitos.
- [x] Añadir validación por tipo y migraciones a `PlaylistItem`.
- [x] Separar conceptualmente historial de lista de servicio.

Evidencia:

- `src/selah_presenter/playback.py` contiene el estado y la lógica de
  reproducción; ya no importa wx ni construye adaptadores concretos.
- `PlaybackHost`, `ProjectionPort`, `AudioPort`, `VideoPort` y `TimerPort`
  describen las fronteras; `ui/playback_wx.py` concentra el timer, `wx.CallAfter`
  y la detección de pantallas.
- `src/selah_presenter/app_controller.py` reúne historial, reproducción,
  proyección, replay y apertura de archivos/URLs.
- Las pestañas y el panel de historial reciben `HymnsContext`, `QuotesContext`,
  `VideosContext` y `HistoryContext` desde `ui/contexts.py`, sin depender de la
  ventana completa.
- `errors.AppError` es la base de `StorageError`, `PlaylistError`,
  `ContentStoreError`, `BibleError` y `ServicePlanError`.
- Las listas usan esquema v2; la migración v1 canoniza enlaces de YouTube y la
  clave de historial deduplica distintas variantes de la misma URL. Los campos
  se validan por tipo al leer y al agregar.
- `HistoryStore` representa el historial MRU; `ServicePlan` conserva orden,
  duplicados y notas para una futura planificación de servicio.
- 185 pruebas unitarias y 15 de integración locales; los flujos de reproducción,
  historial y planes corren sin wx, mpv ni pantalla.
- Pruebas GUI de proyección verificadas con `xvfb-run`.
- Cobertura: **44 %**.
- CI validada: `48880954219`.
- Commit: `48dac2d`.

Criterio de salida:

- [x] Los flujos críticos se prueban sin wx, mpv ni pantalla.
- [x] `MainFrame` deja de contener reglas de negocio.
- [x] No se introduce un event bus ni un contenedor DI innecesario.

---

## Fase 9 — Rendimiento medido

**Estado:** completada.

**Objetivo:** mejorar fluidez sin optimizaciones especulativas.

Tareas:

- [x] Medir arranque, cambio de pestaña, alta en historial, memoria y proyección.
- [x] Eliminar refrescos duplicados de `BibleManager`.
- [x] Actualizar el historial de forma incremental.
- [x] Cachear layout de texto por contenido y tamaño.
- [x] Evitar reescalado de alta calidad durante redimensionados interactivos.
- [x] Aplicar políticas LRU/TTL a miniaturas.

Evidencia:

- `scripts/benchmark.py` mide los flujos de la fase con `xvfb-run`; no se
  ejecuta en CI para evitar falsos positivos por máquina.
- El alta en un historial de 200 elementos bajó de **476 ms** a **14 ms**.
  `HistoryPanel.sync()` aplica inserción, expulsión, movimiento o eliminación;
  `ui/history_diff.py` decide el cambio y se prueba sin wx.
- El layout de texto pasó de **226 ms por repintado** a **0.007 ms** con caché
  por título, cuerpo, ancho y alto.
- El escalado interactivo usa `IMAGE_QUALITY_NEAREST` y difiere la calidad alta
  160 ms; además no repite trabajo si tamaño y calidad no cambiaron.
- `QuotesTab` refresca las versiones una sola vez por cambio; se eliminó la
  recarga posterior al cierre del diálogo y el refresco accidental del manager.
- La caché de miniaturas conserva LRU en memoria (64 elementos en la prueba),
  TTL de disco de 7 días y límite de archivos; se añadió la prueba de expulsión.
- Arranque, cambio de pestaña, proyección y memoria se midieron sin regresiones
  atribuibles: pico de arranque 14.42 MB, ciclo de pestañas ≈0.7 ms y ASS
  <0.2 ms.
- Detalle y tabla antes/después: `docs/performance.md`.
- 193 pruebas unitarias y 17 de integración (4 omitidas sin pantalla); con
  `xvfb-run` se ejecutan también las 3 pruebas GUI de rendimiento.
- Cobertura: **43 %**.
- CI validada: `48884342694`.
- Commit: `4065e47`.

Criterio de salida:

- [x] Cada cambio tiene una medición antes y después.
- [x] No se migra a SQLite ni se indexan himnos sin evidencia de necesidad.

---

## Fase 10 — Funciones de producto

**Estado:** en curso.

**Objetivo:** ampliar la aplicación sobre una base estable.

### 10.1 Plan de servicio separado del historial

**Estado:** completada.

Especificación y criterios: `docs/service-plan.md`.

- [x] Agregar desde el historial al final del plan.
- [x] Subir, bajar y duplicar entradas.
- [x] Nota por entrada y eliminación individual.
- [x] Limpiar el plan con confirmación.
- [x] Proyectar o reproducir una entrada.
- [x] Guardar y abrir en JSON.
- [x] Cargar y autoguardar `servicio.json` del directorio de datos.
- [x] Manejar archivos inválidos sin reemplazar el plan en memoria.
- [x] Pruebas del modelo sin wx y de la pestaña con `xvfb-run`.

Evidencia:

- `src/selah_presenter/service_plan.py` conserva orden, duplicados y notas;
  `set_note`, `duplicate_at`, `save` y `load` tienen pruebas unitarias.
- `src/selah_presenter/ui/service_tab.py` implementa la pestaña **Servicio**;
  `HistoryPanel` añade el botón **+** para agregar al plan.
- Si `servicio.json` existe al arrancar, se carga; si está corrupto, se informa
  y no se sobrescribe. Los cambios posteriores se guardan automáticamente.
- 197 pruebas unitarias y 22 de integración (9 omitidas sin pantalla); con
  `xvfb-run` pasan las 22, incluidas las 4 del plan de servicio.
- Cobertura: **42 %**.
- CI validada: `48887531565`.
- Commit: `5b1fc37`.

### 10.2 Navegador bíblico visual

**Estado:** completada.

Especificación y criterios: `docs/bible-navigator.md`.

- [x] Libros agrupados por categoría canónica, con color y abreviatura.
- [x] Filtro por nombre o abreviatura.
- [x] Cuadrícula de capítulos y lista de versículos.
- [x] Vista previa del versículo seleccionado.
- [x] Proyectar versículo/capítulo y guardar cita.
- [x] Conservar el libro al cambiar de versión.
- [x] Agrupación probada sin wx y navegación con `xvfb-run`.

Evidencia:

- `src/selah_presenter/bible_navigation.py` agrupa por posición canónica para
  no depender de la numeración distinta de JSON y MyBible.
- `src/selah_presenter/ui/quotes_tab.py` reemplaza los selectores planos por la
  cuadrícula de libros, capítulos, lista de versículos y vista previa.
- 3 pruebas unitarias de agrupación y 2 pruebas GUI de navegación/proyección.

### 10.3 Editor de letras y generador de fondos

**Estado:** completada.

Especificaciones y criterios: `docs/lyrics-editor.md` y
`docs/background-generator.md`.

- [x] Fuente, tamaños de título/cuerpo, color, negrita, cursiva y alineación.
- [x] Contorno, sombra y márgenes horizontal/vertical.
- [x] Vista previa con texto de muestra y fondo seleccionado.
- [x] Galería de fondos del usuario y del checkout, sin duplicados.
- [x] Elegir una imagen y copiarla al directorio de fondos.
- [x] Fondo predeterminado para textos, persistido en configuración.
- [x] Estilo persistido y aplicado a proyecciones nuevas y replay.
- [x] **Aplicar a los textos** y **Probar en pantalla** con el estilo/fondo actuales.
- [x] Generador de fondos como ventana secundaria desde **Generar fondo…**.
- [x] Texto con imagen usa `TextPanel`; texto con video usa ASS con el estilo.
- [x] Letras de himnos extraídas (`<text><verse>`) proyectables con **Proyectar letra**.
- [x] Archivos de estilo/fondo corruptos informados sin romper el arranque.

Evidencia:

- `src/selah_presenter/text_style.py` define el estilo y su almacén JSON;
  `backgrounds/settings.py` conserva el fondo activo.
- `ui/text_panel.py` dibuja fondo, tipografía, color, contorno, sombra,
  alineación y márgenes; `ui/text_overlay.py` replica el estilo en ASS.
- `ui/lyrics_tab.py` implementa el editor; `ui/backgrounds_dialog.py` es la
  ventana separada del generador.
- `AppController` recibe `default_style` y lo aplica a cualquier texto, incluido
  el replay del historial.
- `models.Hymn` y `library.py` leen `<text><verse>`; `HymnsTab` ofrece
  **Proyectar letra** (toda o por verso) con el estilo/fondo activos, sin
  reemplazar las diapositivas.
- `MPVVideo` fuerza `sub-ass-override=no` para que mpv no reemplace la fuente,
  tamaño, color ni sombra del ASS con su estilo por defecto.
- El selector de fuentes excluye familias de símbolos/emoji/iconos y el
  `TextPanel` convierte píxeles a puntos con la métrica real; la vista previa se
  limita a un área 16:9 para tener el mismo tamaño relativo que el ASS.
- 229 pruebas unitarias y 34 de integración (16 omitidas sin pantalla); con
  `xvfb-run` pasan las 34.
- Cobertura: **40 %**.
- Commits: `9ec2302`, `5c13d01`, `d077c15`, `e1f683d`, `cdc6648`, `e880f42`, `4675449`, `b425369`.

### Estado de pruebas de la fase 10

- 229 pruebas unitarias y 34 de integración; las GUI se ejecutan con
  `SELAH_PRESENTER_GUI_TESTS=1` y `xvfb-run`.
- Cobertura: **40 %**.
- CI validada: `48917403891`.

### Otros candidatos

- [ ] Preflight de archivos, Biblias, fondos, red y segunda pantalla.
- [ ] Paginación real de textos largos.
- [ ] Presets de estilos de letras.
- [ ] Búsqueda bíblica por texto y referencia directa.
- [ ] Selección y recuperación de pantallas de proyección.
- [ ] Exportación/importación de un paquete portable de servicio.

Cada función necesitará su propia especificación y criterios de aceptación antes
de implementarse.

---

## Definición de terminado

Una tarea solo se considera terminada cuando:

- [ ] Tiene prueba de regresión o justificación explícita de por qué no aplica.
- [ ] El error se maneja de forma visible y registrable.
- [ ] Ruff y los tests pasan.
- [ ] La documentación y esta hoja de ruta están actualizadas.
- [ ] No introduce escrituras no atómicas, procesos sin timeout ni nuevas
      dependencias sin justificar.
- [ ] Se verificó manualmente el flujo afectado.
