# Navegador bíblico — especificación 10.2

Estado: implementado en la fase 10.

## Objetivo

Reemplazar los selectores planos de libro/capítulo/versículo por un navegador
visual que permita encontrar una cita en pocos clics, manteniendo la lectura y
la proyección existentes.

## Interfaz

La pestaña **Citas** se divide en dos zonas:

- **Navegador bíblico** (izquierda):
  - selector de versión y botón **Gestionar biblias…**;
  - filtro por nombre o abreviatura del libro;
  - libros agrupados por categoría canónica, con color y abreviatura;
  - capítulos del libro seleccionado en una cuadrícula;
  - lista de versículos del capítulo con el texto completo;
  - vista previa del versículo seleccionado;
  - **Proyectar versículo**, **Proyectar capítulo** y **Guardar como cita**.
- **Citas guardadas y nueva cita** (derecha): se conserva el comportamiento
  anterior para listar, proyectar, eliminar y crear textos.

## Categorías

El agrupamiento usa la posición canónica del libro, no su número interno:

1. Pentateuco
2. Históricos
3. Poéticos
4. Profetas mayores
5. Profetas menores
6. Evangelios y Hechos
7. Cartas de Pablo
8. Cartas generales
9. Apocalipsis

Esto evita depender de la numeración de cada módulo: el JSON y los módulos
MyBible usan números distintos para el mismo libro.

## Criterios de aceptación

- [x] Los libros se muestran agrupados y con un color por categoría.
- [x] El filtro reduce la cuadrícula por nombre o abreviatura.
- [x] Al elegir un libro se cargan sus capítulos.
- [x] Al elegir un capítulo se cargan sus versículos.
- [x] Al elegir un versículo se actualiza la vista previa.
- [x] Proyectar y guardar usan el libro, capítulo y versículo seleccionados.
- [x] Cambiar de versión conserva el libro si existe en la nueva versión.
- [x] Sin biblias instaladas, el navegador queda deshabilitado y muestra ayuda.
- [x] La agrupación se prueba sin wx.
- [x] La navegación se prueba con `SELAH_PRESENTER_GUI_TESTS=1` y `xvfb-run`.
