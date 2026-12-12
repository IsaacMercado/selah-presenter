# Editor de letras — especificación 10.3

Estado: implementado en la fase 10.

## Objetivo

Permitir ajustar el aspecto del texto que se proyecta —tipografía, tamaño,
color, negrita, cursiva, alineación, contorno, sombra y márgenes— y elegir el
fondo entre los videos/imágenes existentes o una imagen propia.

El generador de fondos deja de ser una pestaña y pasa a ser una **ventana
secundaria** abierta con **Generar fondo…** desde este editor.

## Interfaz

Pestaña **Letras**:

- **Estilo del texto**:
  - fuente del sistema; el selector excluye fuentes de símbolos, emoji e iconos
    que libass terminaría sustituyendo por la fuente por defecto;
  - tamaño del título y del cuerpo; la vista previa usa un área 16:9 y la misma
    proporción que el ASS para no verse más grande que la proyección;
  - color;
  - negrita para título y cuerpo, cursiva;
  - alineación izquierda/centro/derecha;
  - contorno y sombra;
  - márgenes horizontal y vertical en porcentaje;
  - **Aplicar a los textos**, **Probar en pantalla** y **Restablecer**.
- **Texto de muestra**: título y cuerpo editables para ver el resultado.
- **Fondo**:
  - galería de videos e imágenes del directorio del usuario y del checkout;
  - **Usar fondo**, **Quitar**, **Elegir imagen…** y **Generar fondo…**.
- **Vista previa** con el fondo seleccionado y el estilo actual.

El estilo se guarda automáticamente con un pequeño retardo para no escribir en
cada pulsación. **Aplicar a los textos** lo guarda de inmediato y lo deja activo
para todas las proyecciones; **Probar en pantalla** proyecta el texto de muestra
con el estilo y el fondo actuales.

El estilo es global, no por elemento: cualquier versículo, capítulo o cita
proyectada después usa el último estilo activo. El replay desde el historial
también lo usa.

En **Himnos**, si el XML incluye letras extraídas (`<text><verse>`), el selector
**Proyectar letra** permite proyectar toda la letra o un verso con el mismo
estilo y fondo. Las diapositivas siguen disponibles con **Proyectar**.

## Persistencia

- Estilo: `config_dir/text_style.json`.
- Fondo: `config_dir/background_settings.json`.
- Una imagen elegida con el selector se copia al directorio de fondos del
  usuario para que siga disponible.
- Un archivo de estilo corrupto se informa al arrancar y se usa el estilo por
  defecto sin sobrescribirlo.
- Si la fuente guardada no existe o no es apta para texto, se usa `DejaVu Sans`
  y se avisa en el editor.

## Cómo se aplica

- Texto sin fondo o con imagen: `TextPanel` dibuja el fondo y el texto con el
  estilo.
- Texto sobre video: `build_ass` genera el subtítulo con la misma fuente,
  tamaños, color, alineación, contorno y sombra.
- mpv se configura con `sub-ass-override=no` para que respete el estilo del ASS
  aunque el `mpv.conf` del usuario tenga `force` o `strip`.
- `AppController` recibe un proveedor de estilo y lo aplica a cualquier texto
  proyectado, incluido el replay desde el historial.

## Generador de fondos

El botón **Generar fondo…** abre `BackgroundGeneratorDialog`. Ver
`docs/background-generator.md`. El video generado se agrega al fondo del usuario
y queda seleccionado/activo al cerrar la ventana.

## Fuera de alcance

- Edición de texto enriquecido por palabra.
- Diferentes estilos por elemento del historial.
- Animaciones de entrada/salida del texto.
- Recorte o retoque de videos existentes.

## Criterios de aceptación

- [x] Cambiar fuente, tamaños, color, negrita, cursiva, alineación, contorno,
      sombra y márgenes actualiza la vista previa.
- [x] El estilo se persiste y se aplica a las proyecciones nuevas y al replay.
- [x] Se puede elegir un fondo de la galería o una imagen propia.
- [x] La imagen elegida se copia al directorio de fondos.
- [x] **Generar fondo…** abre una ventana separada y el resultado se activa.
- [x] Texto con imagen usa `TextPanel`; texto con video usa ASS con el estilo.
- [x] Estilo/fondo corruptos se informan sin romper el arranque.
- [x] El modelo de estilo y ASS se prueban sin wx.
- [x] La pestaña, la vista previa y la ventana de generación se prueban con
      `SELAH_PRESENTER_GUI_TESTS=1` y `xvfb-run`.
