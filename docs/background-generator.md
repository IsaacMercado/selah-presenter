# Generador de fondos — especificación 10.3.1

Estado: implementado en la fase 10.

## Objetivo

Generar videos de fondo sin salir de la aplicación, en una ventana separada del
editor de letras.

## Interfaz

`BackgroundGeneratorDialog` se abre con **Generar fondo…** desde la pestaña
**Letras**:

- Vista previa del frame actual.
- Escena, paleta, tamaño, FPS, semilla, fase y duración.
- **Vista previa** renderiza un PNG temporal.
- **Generar video** escribe un MP4 en el directorio de fondos del usuario.
- **Cerrar** vuelve al editor; mientras genera no se permite cerrar.

Al terminar un video, el editor lo agrega a la galería y lo activa como fondo
para textos.

## Dependencias

- `moderngl` y `numpy` del grupo `dev` (`./scripts/uv sync`).
- `ffmpeg` en `PATH`.

La galería y la vista previa de imágenes del editor funcionan sin `moderngl`; la
vista previa de videos solo necesita `ffmpeg`.

## Criterios de aceptación

- [x] La ventana valida escena, paleta, tamaño, FPS, fase y duración.
- [x] **Vista previa** produce un PNG.
- [x] **Generar video** produce un MP4 y lo devuelve al editor.
- [x] No se puede cerrar mientras hay una generación en curso.
- [x] La generación corre en `TaskManager` y se cancela al cerrar la aplicación.
