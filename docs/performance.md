# Rendimiento medido — fase 9

Fecha: 11 de diciembre de 2026.

Las cifras se obtuvieron con `scripts/benchmark.py` sobre Linux, Python 3.12.11,
`xvfb-run`, los datos reales del proyecto (`data/data.xml` y
`../himnario/Biblia/rv1960.json`) y un historial de 200 elementos. Cada valor es
la media de 5 iteraciones; la máquina no es un entorno aislado, así que las
comparaciones entre corridas tienen ruido. Por eso también se reportan
comparaciones hechas dentro de la misma corrida.

## Antes y después

| Flujo | Antes | Después | Nota |
| --- | --- | --- | --- |
| Alta en historial (200 filas) | 476 ms | 14 ms | Reconstrucción completa vs. `HistoryPanel.sync()`. En la misma corrida, un refresco completo cuesta 774 ms. |
| Layout de texto | 226 ms por repintado | 0.007 ms con caché | Medido en la misma corrida: `_compute_layout` vs. `_ensure_layout` con la misma clave. |
| Cambio de pestaña (ciclo 3 páginas) | 0.82 ms | 0.73 ms | Sin regresión apreciable. |
| Arranque de `MainFrame` | 129 ms | 153 ms | Diferencia atribuible al ruido entre corridas; el código de arranque no cambió salvo la carga de versiones. |
| Memoria al arrancar (pico) | 14.42 MB | 14.42 MB | Sin cambio. |
| `BibleManager.refresh()` | 17.9 ms | 21.4 ms | Sin cambio de algoritmo; el ruido domina. Se eliminó una recarga de UI duplicada (≈5.5 ms por cambio). |
| Proyección: construir ASS | 0.034 ms | 0.031 ms | Sin cambio. |
| Proyección: escribir ASS | 0.176 ms | 0.172 ms | Sin cambio. |
| Escalado de imagen 3840→1280 | 35.4 ms (HIGH) | 30.0 ms (NEAREST) | Durante el arrastre se usa NEAREST; HIGH se ejecuta una sola vez, 160 ms después del último evento. |
| Miniaturas en memoria | — | 64 elementos | Límite LRU configurado; el disco conserva TTL de 7 días y límite de archivos. |

## Cambios aplicados

- **Historial incremental.** `ui/history_diff.py` decide si el cambio es una
  inserción al frente, una inserción con expulsión, un movimiento al frente o
  una eliminación. `HistoryPanel.sync()` aplica solo ese cambio; `refresh()`
  queda para cargas completas y casos irregulares.
- **Caché de layout de texto.** `TextPanel` guarda el layout por título,
  cuerpo, ancho y alto. El repintado al mismo tamaño no vuelve a medir cada palabra.
- **Escalado interactivo.** `SlidePanel` usa `IMAGE_QUALITY_NEAREST` durante
  `EVT_SIZE` y programa la versión `IMAGE_QUALITY_HIGH` con `wx.CallLater` para
  cuando el usuario suelta el divisor. También evita repetir el escalado si el
  tamaño y la calidad no cambiaron.
- **Refresco único de Biblias.** `QuotesTab._load_versions()` ya no puede
  refrescar el `BibleManager` por accidente ni se ejecuta otra vez después de
  cerrar el diálogo; cada mutación notifica una sola vez.
- **LRU de miniaturas.** Se añadió la prueba que fija el comportamiento de
  expulsión en memoria; el TTL y el límite de disco ya existían.

## Cómo repetir

```bash
xvfb-run -a ./scripts/uv run python scripts/benchmark.py
xvfb-run -a ./scripts/uv run python scripts/benchmark.py --iterations 7 --json /tmp/perf.json
```

El benchmark no forma parte de CI: los tiempos absolutos son dependientes de la
máquina y se usarían como falsos positivos. Sirve para comparar el mismo entorno
antes y después de un cambio.
