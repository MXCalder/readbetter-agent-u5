# Sin conexión con el modelo: antes y después

Corridas reales del 17-dic-2026, en este equipo y con el libro sintético `data/sample_history.txt`.

**Cómo se forzó la falla.** El modelo de Groq apuntó a un puerto local cerrado, así que no hay red hacia el modelo:
`GROQ_API_BASE=http://127.0.0.1:9`. También `LANGSMITH_TRACING=false`. El SDK de Groq reintenta por su cuenta
(`max_retries=6` en `config.py`), por eso cada pregunta tarda unos 20 s en fallar. Ese tiempo no cambió: se cambió qué
pasa después.

Pregunta en los dos casos: selección `fled`, «¿Qué significa aquí?».

| | ANTES (`3e8e013`, sin el cambio) | DESPUÉS (con `offline.py`) |
|---|---|---|
| **CLI** `python -m readbetter.cli --book data/sample_history.txt` | 22,4 s y **se cierra** (código de salida 1) con un *traceback* de Python que termina en `groq.APIConnectionError: Connection error.` Se pierde la sesión. | 21,3 s y **sigue abierta** (código 0). Responde «Sin conexión con el modelo: puedes seguir leyendo y ver el análisis automático.» y luego el análisis local: estructura, el párrafo del libro donde aparece y la conjugación de *flee*. Después `/leer 1` funcionó. |
| **API** `POST /api/ask` (curl contra el servidor en `127.0.0.1:8020`) | 20,3 s. Eventos: `start`, `node`, 6 × `retry`, `error` («APIConnectionError: Connection error.»), `done`. **Sin respuesta** (`answer`). | 22,1 s. Eventos: `start`, 2 × `node`, 6 × `retry`, `token`, `offline`, `answer`, `done`. **Sin `error`.** `answer` lleva el aviso y el análisis local. |
| **Interfaz web** | La nota mostraba «No se pudo completar. Abre Actividad para ver el detalle…» (texto fijo del caso `error` en `index.html`). | Comprobado en el navegador: barra de estado con el aviso. Notas: 1 «Sin conexión con el modelo», 2 conjugación completa de *flee* (por reglas), 3 análisis automático, 4 «En el libro (párrafo 2)». |
| **Auditoría** `logs/audit.jsonl` | No existía. | `guard_in` (local, ok) y `model_error` (groq, error, ~20 500 y ~22 000 ms), uno por pregunta. |

Notas:

- La fila ANTES de la interfaz web se deduce del código y del evento `error` de la API; no se tomó captura antes del
  cambio.
- Solo se trata como «sin red» un error de conexión: `APIConnectionError`, tiempo agotado o DNS. Un 413 por el límite de
  tokens o una llave inválida siguen mostrándose como error, porque reintentar más tarde o cambiar la llave sí los arregla.
- Pruebas automáticas: `tests/test_offline.py`. Cubren el grafo, la API y la CLI con un modelo que lanza un
  `APIConnectionError` simulado.
