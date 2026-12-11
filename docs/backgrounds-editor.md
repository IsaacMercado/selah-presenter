# Editor de fondos — especificación 10.3

Estado: implementado en la fase 10.

## Objetivo

Permitir elegir el fondo que acompaña a los textos proyectados y generar fondos
nuevos sin salir de la aplicación.

## Alcance de esta versión

- Pestaña **Fondos** con galería de videos e imágenes.
- Búsqueda de fondos en:
  - el directorio de datos del usuario (`backgrounds/`);
  - el directorio incluido en el checkout (`data/backgrounds/`), si existe.
- Vista previa:
  - imágenes cargadas directamente;
  - videos con un frame extraído con ffmpeg y caché en el directorio de caché.
- **Usar para textos** guarda el fondo predeterminado en
  `background_settings.json`; **Quitar fondo** lo desactiva.
- Generador con escena, paleta, tamaño, FPS, semilla, fase y duración.
- **Vista previa** renderiza un PNG temporal.
- **Generar video** escribe un MP4 en el directorio de fondos del usuario y lo
  agrega a la galería.

La generación corre en segundo plano con `TaskManager`; si la aplicación se
cierra, las tareas se cancelan.

Requiere `moderngl` y `numpy` del grupo `dev` (`./scripts/uv sync`) y `ffmpeg`.
La galería y la vista previa de imágenes funcionan sin ese grupo; la vista previa
de videos solo necesita `ffmpeg`.

## Uso del fondo predeterminado

`QuotesTab` consulta el fondo configurado al proyectar un versículo, un capítulo
o una cita guardada. El valor vacío significa «sin video de fondo» y la
proyección usa el panel de texto normal. Cada elemento del historial conserva el
fondo que tenía al mostrarse.

## Fuera de alcance

- Recortar, rotar o retocar videos existentes.
- Fondos distintos por cada elemento de forma explícita (el modelo ya guarda
  `background`, pero la UI usa un valor predeterminado).
- Progreso detallado o pausa de la generación.
- Catálogo remoto de fondos.

## Criterios de aceptación

- [x] La galería lista videos e imágenes y no duplica nombres entre directorios.
- [x] Seleccionar una imagen muestra la vista previa.
- [x] Seleccionar un video extrae un frame con caché y lo muestra.
- [x] Usar/Quitar fondo persiste la preferencia y actualiza la marca ★.
- [x] El fondo configurado se pasa al proyectar textos de la pestaña Citas.
- [x] El formulario valida escena, paleta, tamaño, FPS, fase y duración.
- [x] Generar vista previa produce un PNG.
- [x] Generar video produce un MP4 y lo selecciona en la galería.
- [x] Un archivo de preferencias corrupto se informa sin romper el arranque.
- [x] El descubrimiento y la preferencia se prueban sin wx.
- [x] La galería y el formulario se prueban con `SELAH_PRESENTER_GUI_TESTS=1`.
