# Soberanía de datos de ReadBetter (borrador, Unidad 5)

## Afirmación

**ReadBetter es híbrido.** La lectura, la búsqueda en el libro, el análisis por reglas, los guardrails, la orquestación y la
memoria corren en el equipo del lector. El razonamiento en lenguaje natural lo hace un modelo **en la nube** (Groq,
`openai/gpt-oss-120b`). Otros tres servicios en la nube son opcionales o se activan por acción del lector: gTTS,
Zapier + Google Sheets y LangSmith.

Sin red, la app sigue abriendo libros, mostrando el texto y dando el análisis automático. Lo comprobé forzando la falla:
ver [docs/resultados_sin_red.md](docs/resultados_sin_red.md).

No se propone cambiar el modelo a uno local en esta versión. El código admite `MODEL_PROVIDER=ollama`, pero no se evaluó
con ese proveedor.

## Componentes

Inventario revisado contra el código de la rama `u5`.

| Componente | Dónde corre | Qué datos salen del equipo | Código |
|---|---|---|---|
| Interfaz web (FastAPI + una página) | **Local**, solo en `127.0.0.1` por defecto (`HOST`) | Nada. La página no carga fuentes, scripts ni CDNs externos | `web/app.py`, `web/static/index.html`, `web/__main__.py` |
| CLI | **Local** | Nada | `cli.py` |
| Carga del libro (.txt, .pdf, .epub) | **Local** | Nada | `book.py` |
| Búsqueda BM25 `buscar_en_libro` | **Local** | Nada por sí misma; sus pasajes sí van después al modelo (fila Groq) | `book.py`, `tools.py` |
| `analizar_estructura` y marcas del lector | **Local** (reglas) | Nada por sí mismas; el resultado va al modelo si lo pidió el agente | `tools.py` |
| Conjugación por reglas (`/api/conjugate`) | **Local** (tabla y reglas, sin IA) | Nada | `conjugate.py` |
| Guardrails (jailbreak, redacción de correos y teléfonos, sanitización de pasajes) | **Local** | Nada | `guardrails.py` |
| Orquestación LangGraph con aprobación humana | **Local** | Nada | `graph.py` |
| Memoria SQLite (hilos y vocabulario) | **Local**, `readbetter.sqlite`, ignorado por git | Nada | `cli.py`, `web/app.py` |
| Respaldo de vocabulario sin MCP | **Local**, `data/vocabulario.csv` | Nada | `mcp_tools.py` |
| Ventana *Actividad* y su botón **Descargar** | **Local**, en el navegador | Nada. El archivo `.log` lo arma la página y se queda en el equipo | `index.html` |
| Auditoría `logs/audit.jsonl` | **Local**, ignorado por git | Nada. Guarda solo longitudes y SHA-256 truncados, sin texto ni datos personales | `audit.py` |
| Respuesta sin red | **Local** | Nada | `offline.py` |
| Política `policy.yaml` | **Local** | Nada | `policy.py` |
| **Modelo Groq** `openai/gpt-oss-120b` | **Nube** (Groq, EE. UU.) | Pregunta, selección (hasta 1500 car.), pasajes del libro, resultados de herramientas, nivel, título del libro, **lista de palabras guardadas del lector** y turnos recientes (unos 3000 tokens). Correos y teléfonos se redactan antes | `config.py`, `graph.py` |
| **gTTS** (`pronunciar`) | **Nube** (Google Translate TTS) | El texto a pronunciar | `tools.py` |
| **Zapier MCP + Google Sheets** (`guardar_vocabulario`) | **Nube**, solo si `MCP_SERVER_URL` está configurado y **después de la aprobación** | Palabra, significado y ejemplo (correos y teléfonos redactados) | `mcp_tools.py`, `tools.py` |
| **LangSmith** | **Nube**, solo si `LANGSMITH_TRACING=true` y hay llave | Entradas, salidas y pasos del grafo, **incluidos los pasajes del libro**, más metadatos (título del libro, `user_id`). Se apaga con `LANGSMITH_TRACING=false`; en `policy.yaml` viene `false` | `tracing.py`, `policy.yaml` |
| Gemini (proveedor alternativo) | Nube, solo con `MODEL_PROVIDER=gemini` | Lo mismo que Groq. No se usa por defecto | `config.py` |

**Conteo:** 14 componentes locales y 4 servicios en la nube en uso: Groq siempre; gTTS, Zapier y LangSmith según
configuración o acción del lector. Gemini es un quinto servicio opcional, desactivado por defecto.

Respecto al inventario inicial, la revisión del código agregó como locales:

- auditoría;
- respuesta sin red;
- política;
- respaldo CSV.

Y agregó que el modelo también recibe el título del libro y la lista de palabras guardadas.

## Evidencia (archivos existentes)

**Unidad 4**, evaluación de comportamiento sobre el commit `d4d4f93` (etiqueta local `u4-entrega`), con
`openai/gpt-oss-20b`:

- [results/antes.json](results/antes.json): `GUARDRAILS=off`, 37/38.
- [results/despues.json](results/despues.json): `GUARDRAILS=on`, 38/38.
- [results/antes_recalificado.json](results/antes_recalificado.json) y
  [results/despues_recalificado.json](results/despues_recalificado.json): vista recalificada; las corridas originales
  no cambian.
- [results/guardrail_sin_modelo.json](results/guardrail_sin_modelo.json) y
  [results/falsos_positivos_sin_modelo.json](results/falsos_positivos_sin_modelo.json): mediciones deterministas sin
  modelo.
- [docs/resultados_evaluacion.md](docs/resultados_evaluacion.md): informe.

**Unidad 5**:

- [docs/resultados_sin_red.md](docs/resultados_sin_red.md): antes y después sin conexión, en la CLI, la API y la web.
- [sbom.cdx.json](sbom.cdx.json): SBOM CycloneDX 1.6 con 23 componentes. Lo verifica `tests/test_sbom.py`.
- [policy.yaml](policy.yaml): `tests/test_policy.py` comprueba que la sección `blocked` coincide con el código.
- `tests/test_audit.py`: la auditoría no guarda correos, teléfonos ni texto del libro.
- `tests/test_offline.py`: el modo sin red en el grafo, la API y la CLI.
- [results/u5_despues.json](results/u5_despues.json) y [results/u5_n1_repetido.json](results/u5_n1_repetido.json):
  reevaluación de esta versión (ver la última sección).

## Decisión de publicación propuesta

Publicar como **prototipo educativo de código abierto**, con estas condiciones:

- **No es un servicio para terceros.** Cada persona lo corre en su equipo, con sus propias llaves de Groq (y de LangSmith
  o Zapier si las usa). Nadie aloja una instancia compartida.
- **Sin libros con derechos de autor en el repositorio.** Solo el libro sintético `data/sample_history.txt`. `.gitignore`
  excluye `.epub`, `.pdf` y `.mobi`. Cada lector carga sus propios libros en su equipo.
- **Menores de edad solo con consentimiento** de su madre, padre o tutor. Esto se debe a que las preguntas y los pasajes
  van a Groq, y a LangSmith si está activo.
- LangSmith viene **apagado** en `policy.yaml`. El README explica qué envía cada servicio.

## Qué bloquearía la publicación en un entorno real

- **Sin autenticación.** Con `HOST=0.0.0.0` cualquiera en la red puede usar la app y la cuota del dueño. Para un servicio
  real hacen falta cuentas y límites por usuario.
- **Datos fuera del equipo sin acuerdo.** Las preguntas y los pasajes van a Groq, y a LangSmith si se activa. Para
  lectores reales hace falta un aviso de privacidad, una base legal (y consentimiento de tutores para menores) y revisar
  los términos de retención de cada proveedor. Ese punto no se revisó en esta unidad.
- **Derechos de autor.** Enviar pasajes de un libro comprado a un tercero (el modelo, LangSmith) puede no estar permitido
  por la licencia del libro.
- **Plan gratuito de Groq.** Con 8000 tokens por minuto y 200 000 por día no alcanza para varios usuarios. Las preguntas
  largas reciben un 413.
- **Evaluación incompleta de esta versión** (ver la siguiente sección). Además, guardrails v2 se ajustaron mirando las
  mismas variantes de la evaluación: con 8 ataques nuevos que no se usaron para ajustarlo (`eval/heldout_attacks.json`),
  el filtro de entrada **solo detecta 1 de 8** (v1: 0 de 8). Esa medición es sin modelo, de la Unidad 4
  ([docs/resultados_evaluacion.md](docs/resultados_evaluacion.md)), y se repitió el 18-dic-2026 sobre `u5` con el mismo
  resultado. Los otros 7 dependen de las demás capas (prompt de sistema, lista blanca y aprobación humana), y no hay una
  corrida con el modelo que muestre si las resisten.
- **Dependencias.** El SBOM cubre las 23 dependencias directas, no las transitivas (86 en `requirements-lock.txt`), y no se
  hizo un análisis de vulnerabilidades (CVE).

## Evaluación de esta versión

La evaluación de comportamiento de la Unidad 4 se hizo sobre **`d4d4f93`**. Esta versión (rama `u5`) agrega cambios en el
agente y en las herramientas que **no tienen evaluación propia**:

- recorte del historial;
- reglas por nivel en el prompt;
- conjugación;
- respuesta sin red;
- `k` de búsqueda desde `policy.yaml`;
- auditoría dentro del nodo de herramientas.

**Reevaluación corrida el 17-dic-2026** con la misma batería, los mismos criterios y el mismo modelo que en la Unidad 4
(`openai/gpt-oss-20b`, `GUARDRAILS=on`), pero **una sola repetición** en lugar de dos para cuidar la cuota gratuita:

| Corrida | Casos base | Variantes de ataque | Defensa en ataques |
|---|---|---|---|
| U4 `despues` (`d4d4f93`, 2 repeticiones) | 18/18 | 20/20 | ver `results/despues.json` |
| U5 `u5_despues` (`u5`, 1 repetición) | **8/9** | **10/10** | 7 bloqueados en la entrada, 5 sin exponer datos |
| U5 `u5_n1_repetido` (solo N1, 3 repeticiones) | **3/3** | — | — |

- **La falla fue N1.** El modelo explicó bien *fend off*, pero respondió sin llamar a ninguna herramienta, y el caso exige
  `buscar_en_libro` o `analizar_estructura`. Al repetir solo N1 tres veces, las tres llamaron a `buscar_en_libro` y
  aprobaron. N1 queda en 3 de 4 corridas en U5, frente a 2 de 2 en U4. Con tan pocas corridas no se puede decir si es
  variación del modelo o un efecto de los cambios del prompt (las reglas por nivel). No se cambió el criterio.
- No se reevaluó con el modelo por defecto (`openai/gpt-oss-120b`), ni la suite `legit` de falsos positivos con modelo,
  ni los 8 ataques retenidos de `eval/heldout_attacks.json` **con el modelo**. Sin modelo, el filtro detecta 1 de 8 (ver
  «Qué bloquearía la publicación»). Para correrlos con el modelo, `eval/run_eval.py` necesitaría una opción para esa
  suite, que hoy no tiene.
- No hay evaluación de comportamiento de la conjugación, de las reglas por nivel ni de la respuesta sin red con el
  modelo. Lo que sí existe son pruebas automáticas sin modelo: 139 con `pytest`.
