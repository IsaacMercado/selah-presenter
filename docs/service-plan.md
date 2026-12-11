# Plan de servicio — especificación 10.1

Estado: implementado en la fase 10.

## Objetivo

Permitir preparar el orden de un culto con himnos, versículos, textos y videos,
sin perder duplicados intencionales ni el orden elegido. El historial sigue
siendo MRU y automático; el plan de servicio es una lista manual y explícita.

## Alcance de esta primera versión

- Pestaña **Servicio** dentro del `Notebook` principal.
- Agregar al final desde el botón **+** de una fila del historial.
- Reordenar con **Subir** y **Bajar**.
- **Duplicar** una entrada conservando su nota.
- Editar una **Nota** por entrada.
- **Eliminar** una entrada y **Limpiar** el plan completo.
- **Proyectar** o **Reproducir** una entrada con el transporte existente.
- **Guardar…** y **Abrir…** en JSON.
- Persistencia automática si existe `servicio.json` en el directorio de datos
  del usuario; también se guarda automáticamente después de la primera vez que
  el usuario elige un archivo.

## Fuera de alcance

- Arrastrar y soltar para reordenar.
- Varios planes abiertos a la vez.
- Plantillas, duración estimada o preflight del servicio.
- Exportación a PDF u otros formatos.
- Sincronización entre equipos.

## Modelo y persistencia

`ServicePlan` (`src/selah_presenter/service_plan.py`) contiene una lista de
`ServiceEntry`:

```json
{
  "version": 1,
  "kind": "service_plan",
  "entries": [
    {"item": {"kind": "hymn", "title": "001 · Cantad alegres", "ref": "1"}, "note": "Entrada"}
  ]
}
```

- El orden del arreglo es el orden del servicio.
- Se permiten elementos repetidos.
- La nota es texto libre; se recorta al guardar.
- Los elementos se validan con `PlaylistItem.validate()`.
- Un archivo inválido no reemplaza el plan en memoria ni cambia su ruta.

## Criterios de aceptación

- [x] Agregar desde el historial conserva el elemento y permite repetirlo.
- [x] Subir/Bajar cambian el orden y la selección sigue a la entrada movida.
- [x] Duplicar inserta una copia inmediatamente después y conserva la nota.
- [x] Editar nota persiste al guardar y al reabrir.
- [x] Eliminar y limpiar actualizan la lista y los botones.
- [x] Proyectar y reproducir delegan en `AppController` y registran historial.
- [x] Guardar/Abrir usan JSON y muestran errores visibles.
- [x] Si `servicio.json` existe al arrancar, se carga; si está corrupto, se
      informa y no se sobrescribe.
- [x] Las operaciones del modelo se prueban sin wx.
- [x] La interfaz se prueba con `SELAH_PRESENTER_GUI_TESTS=1` y `xvfb-run`.
