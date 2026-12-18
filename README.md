# ReadBetter · agente de lectura asistida (LangGraph)

Agente que ayuda a una persona hispanohablante a **leer libros reales en inglés** sin salir del texto:
el lector selecciona una palabra, frase, oración o párrafo y el agente explica su significado en contexto,
los phrasal verbs como unidad, los conectores, las estructuras y la idea del autor, y puede reproducir la pronunciación.
El agente **solo trabaja con el libro cargado**: no consulta diccionarios ni sitios externos para explicar.

> Proyecto de las Unidades 4 («Tu sistema, ahora en código») y 5 (soberanía, auditoría y empaquetado) del curso Intel ·
> AI for Future Workforce · Agentic AI. Prototipo de interfaz (Unidad 2): artefacto ReadBetter v4.

## Inicio rápido

**No hay modelos que descargar.** El modelo de lenguaje es **remoto** (Groq, `openai/gpt-oss-120b`, plan gratuito): solo
necesitas una llave de Groq en `.env`. Todo lo demás corre en tu equipo: la lectura, la búsqueda BM25, el análisis por
reglas, la conjugación, los guardrails, la memoria SQLite y la auditoría. Qué datos salen y hacia dónde:
[`SOVEREIGNTY.md`](SOVEREIGNTY.md).

Instalación en una carpeta limpia (Python 3.11 o superior):

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt && pip install -e .
cp .env.example .env                                  # y pega tu GROQ_API_KEY en .env
pytest -q                                             # no necesita red ni llaves
```

Arrancar:

- **Web:** `python -m readbetter.web` y abre http://127.0.0.1:8000. Pulsa **Ejemplo** para cargar el libro de muestra.
- **Terminal:** `python -m readbetter.cli --book data/sample_history.txt`, luego `/leer`, `/sel fled` y una pregunta.

El libro de ejemplo `data/sample_history.txt` es **sintético**: 5 párrafos escritos para este proyecto, sin derechos de
terceros. El repositorio no incluye libros con derechos de autor; carga los tuyos (`.txt`, `.epub`, `.pdf`) desde
**Abrir libro** o con `--book`.

Archivos de la Unidad 5:

| Archivo | Qué es |
|---|---|
| [`SOVEREIGNTY.md`](SOVEREIGNTY.md) | Qué corre en local y qué en la nube, qué datos salen, evidencia y decisión de publicación |
| [`policy.yaml`](policy.yaml) | Reglas fijas (`blocked`) y valores ajustables (`adjustable`) |
| [`sbom.cdx.json`](sbom.cdx.json) | Lista de dependencias (SBOM CycloneDX 1.6) |
| [`docs/resultados_sin_red.md`](docs/resultados_sin_red.md) | Comportamiento sin conexión con el modelo, antes y después |
| `logs/audit.jsonl` | Auditoría que se genera al usar la app; no se versiona |

## Qué hace el agente (tareas verificables)
1. **Explicar la selección** usando el contexto del libro (`buscar_en_libro`) y la estructura gramatical (`analizar_estructura`).
2. **Reproducir la pronunciación** de la selección (`pronunciar`, voz gTTS).
3. **Guardar vocabulario** en una hoja de cálculo por MCP (`guardar_vocabulario`) **solo con aprobación del lector**.

**No hace:** buscar en Internet, responder temas ajenos al libro, guardar nada sin aprobación ni obedecer instrucciones escondidas en el libro.

## Arquitectura
Ver [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md) y el grafo generado desde el código en [`docs/grafo.mmd`](docs/grafo.mmd) / [`docs/grafo.png`](docs/grafo.png).

```
src/readbetter/
  graph.py       grafo LangGraph (guard_in → agent → approval/tools → remember)
  state.py       estado del grafo
  tools.py       4 herramientas con esquema de entrada (2 propias, 2 servicios externos)
  mcp_tools.py   cliente MCP en línea (guardar en la hoja) con reintentos y manejo de errores
  guardrails.py  filtros de jailbreak, datos personales e inyección en el libro
  book.py        carga TXT/EPUB/PDF y búsqueda local BM25
  cli.py         interfaz de terminal
  web/           interfaz gráfica local (FastAPI + SSE, un solo index.html)
eval/            9 casos y script de evaluación antes/después (LangSmith)
tests/           pruebas automáticas sin red ni llaves (modelo simulado)
data/            libros de ejemplo con datos sintéticos
```

## Instalación paso a paso
Requiere Python 3.11 o superior.

```bash
git clone <URL-DEL-REPOSITORIO> readbetter-agent
cd readbetter-agent
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt     # o requirements-lock.txt para versiones exactas de todo
pip install -e .                    # instala el paquete readbetter
cp .env.example .env                 # Windows: copy .env.example .env
```

Edita `.env` y completa **solo lo que vayas a usar**:

| Variable | Para qué | Dónde se obtiene |
|---|---|---|
| `MODEL_PROVIDER` + llave | modelo con cuota gratuita (`groq` recomendado con `openai/gpt-oss-120b`; `gemini` u `ollama` local) | Groq Console, Google AI Studio u Ollama |
| `LANGSMITH_API_KEY` | trazas | LangSmith (plan gratuito) |
| `MCP_SERVER_URL`, `MCP_SAVE_TOOL`, `MCP_SAVE_ARGS` | guardar vocabulario en una hoja por un servidor MCP en línea | el servidor MCP que elijas; ver abajo |

Si `MCP_SERVER_URL` está vacío, el vocabulario se guarda en `data/vocabulario.csv` (solo para desarrollo).

### Configurar el modelo gratuito (Groq)
1. Entra a https://console.groq.com con una cuenta de Google o GitHub (no pide tarjeta).
2. Menú **API Keys** → **Create API Key** → copia la llave (empieza con `gsk_`; solo se muestra una vez).
3. En `.env`:
   ```
   MODEL_PROVIDER=groq
   GROQ_API_KEY=gsk_...
   GROQ_MODEL=openai/gpt-oss-120b
   ```
4. Revisa tus límites en https://console.groq.com/settings/limits. Al **26-nov-2026** el plan gratuito mostraba para
   `openai/gpt-oss-120b`: **30 peticiones/min, 1.000 peticiones/día, 8.000 tokens/min y 200.000 tokens/día**
   (`llama-3.3-70b-versatile` ya no figuraba en el plan gratuito). Los límites cambian: verifícalos antes de evaluar.

Qué significa en la práctica: una pregunta usa ~2.000–5.000 tokens, así que el límite por minuto se alcanza con 2–3 preguntas
seguidas; el cliente reintenta solo (`max_retries=6`) y la interfaz web muestra esos reintentos. Una evaluación completa
(`antes` + `despues` con variantes, 76 corridas, ver abajo) consume ~170.000 tokens: casi toda la cuota diaria, que es
una ventana móvil de 24 h (lo usado hoy se libera 24 h después). Si la cuota diaria se agota,
`run_eval.py` se detiene y marca el resultado como **incompleto** en vez de contar fallos falsos.

Alternativas: `MODEL_PROVIDER=gemini` (llave en https://aistudio.google.com; la cuota gratuita de Flash era de ~20
peticiones/día, insuficiente para la evaluación) u `ollama` (local, sin límites, requiere instalar Ollama).

### Configurar LangSmith (trazas)
1. Crea una cuenta en https://smith.langchain.com (plan **Developer**: gratis, 5.000 trazas/mes).
2. **Settings → API Keys → Create API Key** (*Personal Access Token*, empieza con `lsv2_pt_`).
3. En `.env`:
   ```
   LANGSMITH_TRACING=true
   LANGSMITH_API_KEY=lsv2_pt_...
   LANGSMITH_PROJECT=readbetter-agent
   ```
`LANGSMITH_TRACING=true` hace que LangChain/LangGraph envíen automáticamente cada ejecución del grafo a LangSmith: los nodos,
cada llamada al modelo (con tokens y latencia) y cada herramienta con sus entradas y salidas. Con `false` no se envía nada.

**Ver las trazas:** https://smith.langchain.com → **Projects** → `readbetter-agent`. Filtra con las etiquetas:
`run:antes` / `run:despues`, `case:E1`, `type:error`, `guardrails:on`, `defense:blocked`, `ok:false`, `ui:web`.
En la interfaz web, cada respuesta trae el enlace «traza en LangSmith ↗» y los JSON de `results/` guardan el `trace_url` de cada corrida.

### Configurar el servidor MCP
`MCP_SAVE_TOOL` es el nombre exacto de la herramienta del servidor que **agrega una fila**; `MCP_SAVE_ARGS` es una plantilla JSON con sus argumentos
(puedes usar `{word}`, `{meaning_es}` y `{example}`, también dentro de objetos anidados). Las credenciales van en `MCP_AUTH_HEADER`, nunca en el código
ni en la URL (los mensajes de error suelen incluir la URL completa).

**Servidor usado: Zapier MCP + Google Sheets.**
1. Crea una hoja con encabezados `word | meaning_es | example` en la fila 1.
2. En https://mcp.zapier.com: *Add MCP server* → cliente **Other** (sección *API key*) → *Generate token*.
3. Pestaña *Apps*: agrega **Google Sheets**, conecta tu cuenta y activa **Create Spreadsheet Row**, fijando la hoja y la pestaña
   (así el agente no puede escribir en otra hoja).
4. En `.env`: `MCP_SERVER_URL=https://mcp.zapier.com/api/v1/connect` y `MCP_AUTH_HEADER=Bearer <token>`.
5. Descubre los argumentos y prueba: `python scripts/mcp_tools_list.py` (lista herramientas sin imprimir la URL) y
   `python scripts/mcp_tools_list.py --test` (agrega una fila de prueba).

Zapier expone una herramienta genérica de escritura, por lo que la configuración queda así (ver `.env.example`):
```
MCP_SAVE_TOOL=execute_zapier_write_action
MCP_SAVE_ARGS={"selected_api":"GoogleSheetsV2CLIAPI","action":"add_row","tool_name":"google_sheets_create_spreadsheet_row","params":{"spreadsheet":"<ID_DE_TU_HOJA>","worksheet":"0","dynamic_properties":{"COL$A":"{word}","COL$B":"{meaning_es}","COL$C":"{example}"}}}
```

## Ejecutar
```bash
python -m readbetter.cli --book data/sample_history.txt
```
Se usa así: **lee** el libro en la misma terminal con `/leer` (o encuentra un pasaje con `/buscar`), **selecciona** texto
con `/sel <texto>` y luego escribe tu **pregunta**. El libro que se carga es el de `--book` (`.txt`, `.epub` o `.pdf`).

| Comando | Qué hace |
|---|---|
| `/leer` · `/leer <n>` | Muestra el siguiente párrafo, o el párrafo n, numerado («Párrafo 2 de 5») |
| `/buscar <texto>` | En qué párrafos aparece (palabras completas), con un fragmento y la coincidencia entre [ ] |
| `/sel <texto>` | Selecciona una palabra, frase, oración o párrafo (avisa si no aparece tal cual en el libro y sugiere preguntas) |
| `/sel` | Muestra la selección actual |
| `/ejemplos` | Preguntas sugeridas según lo seleccionado (palabra, frase, oración o párrafo) |
| `/nivel <A1..C2>` · `/nivel` | Guarda tu nivel (solo acepta A1–C2) · muestra el guardado |
| `/vocab` | Tu vocabulario guardado |
| `/ayuda` (`/help`, `?`) | Todos los comandos, ejemplos y recomendaciones |
| `/salir` | Termina (también Ctrl-C) |

Cualquier otro texto es tu pregunta; un comando mal escrito (`/vocabulario`) no se envía al modelo, así que no gasta cuota.
`python -m readbetter.cli --help` muestra las opciones (`--book`, `--thread` para retomar una conversación, `--user`).

**Nivel de inglés (A1–C2).** Se guarda en la memoria de largo plazo (*store*) y adapta las explicaciones: al modelo solo se
le envía la regla de tu nivel (`LEVEL_GUIDES` en `prompts.py`). A1–A2: respuestas cortas (máx. ~120 y ~180 palabras, sin
tablas), traducción casi total y tiempos verbales desde cero; B1: equilibrio (también si no indicas nivel); B2: sin lo básico, con estructuras complejas y phrasal
verbs; C1: registro, connotación, collocations y alternativas del autor; C2: tono, ironía y referencias culturales.
Ejemplo:
```
tú> /sel fend off
tú> ¿Qué significa en esta oración?
tú> Guarda esta expresión          ← el agente pide tu aprobación antes de guardar
```
Reutiliza `--thread <id>` para retomar una conversación: el estado y la memoria están en `readbetter.sqlite`.

## Interfaz gráfica
```bash
python -m readbetter.web             # abre http://127.0.0.1:8000  (READBETTER_PORT cambia el puerto)
```
Por defecto escucha **solo en 127.0.0.1** (no queda expuesta a la red). Variables: `HOST` (dirección; `0.0.0.0` la abre a
la red local y muestra un aviso, porque la app no tiene contraseña) y `READBETTER_PORT` (puerto). Para comprobarlo:
`lsof -nP -iTCP -sTCP:LISTEN | grep 8000` debe mostrar `127.0.0.1:8000`.

**Registro de auditoría** (`logs/audit.jsonl`, ignorado por git): una línea JSON por evento del agente —`guard_in`,
`model_call`, `model_error`, `tool_call`, `tool_result`, `approval`, `external_call`— con `ts`, `thread_id`, `herramienta`,
`destino` (`local`, `groq`, `gtts`, `zapier`, `langsmith`), `estado` (`ok`, `error`, `blocked`) y `duracion_ms`. No guarda
texto del libro, preguntas, respuestas ni datos personales: solo longitudes y SHA-256 truncados (`{"len": 84, "sha256":
"3f2a…"}`). Verlo: `tail -n 5 logs/audit.jsonl` o `python -m json.tool --json-lines logs/audit.jsonl`. `AUDIT_LOG` cambia
la ruta (`off` lo apaga). El botón **Descargar** de la ventana *Actividad* es otra cosa: el texto que ves en esa ventana.

**Política** ([`policy.yaml`](policy.yaml)):

- **`blocked`** documenta las reglas fijas del código. El programa no las lee de este archivo, así que no se pueden relajar
  editándolo, y `tests/test_policy.py` falla si archivo y código dejan de coincidir. Son: lista blanca de 4 herramientas,
  aprobación humana antes de `guardar_vocabulario`, `MAX_STEPS = 6`, redacción de correos y teléfonos, y filtros de
  jailbreak.
- **`adjustable`** sí la lee el código. Prioridad: variable de entorno o `.env` > `policy.yaml` > valor por defecto.

| Clave en `policy.yaml` | Variable que gana | Dónde se usa |
|---|---|---|
| `proveedor` | `MODEL_PROVIDER` | `config.get_model` |
| `modelo_groq` / `modelo_gemini` / `modelo_ollama` | `GROQ_MODEL` / `GEMINI_MODEL` / `OLLAMA_MODEL` | `config.get_model` |
| `nivel_lector` | `READER_LEVEL` | nivel si el lector aún no eligió uno (`graph.py`) |
| `busqueda_k` | `SEARCH_K` | pasajes de `buscar_en_libro` si el modelo no pide otro número |
| `version_guardrail` | `GUARDRAIL_VERSION` | `guardrails.guardrail_version` |
| `langsmith_tracing` | `LANGSMITH_TRACING` | si no está en el entorno, se copia al entorno al arrancar (`config.py`); por defecto `false` |

**SBOM** ([`sbom.cdx.json`](sbom.cdx.json), CycloneDX 1.6 JSON). Lista las 23 dependencias fijadas en `requirements.txt`
con su versión y su *purl*. No incluye las dependencias transitivas: la lista completa está en `requirements-lock.txt`.
Se genera con `cyclonedx-bom`, instalado solo en el `.venv` del proyecto y no en `requirements.txt` porque no lo usa la
app. Comandos:

```bash
pip install cyclonedx-bom
cyclonedx-py requirements requirements.txt --pyproject pyproject.toml --of JSON --output-reproducible --validate -o sbom.cdx.json
```

`tests/test_sbom.py` falla si el SBOM y `requirements.txt` dejan de coincidir.
Servidor FastAPI local (solo escucha en `127.0.0.1`) con el **mismo grafo, checkpointer SQLite y store** que la CLI. Toda la ventana es el lector; los controles van en el encabezado:
- **Notas numeradas:** cada nota de ayuda lleva un número de lectura, de lo básico a lo avanzado: Significado,
  Palabras clave (o Uso y gramática), Tiempos verbales, **Conjugación**, Estructura, **Ejemplos en otros contextos** (3 oraciones
  nuevas con su traducción), **Otras formas de decirlo** (otros verbos o sinónimos con su matiz), Idea del autor y Para
  mejorar tu inglés. Si caben en ambos márgenes, se reparten en dos columnas a la altura de la selección, equilibradas
  por altura; si una columna no cabe en la ventana, las cajas largas llevan su propio scroll y las cortas quedan enteras.
- **Conjugación (sin IA):** si la selección es un verbo o una frase corta con verbo («fled», «she walks», «I beseech»), aparece
  la tabla completa por personas (presente, pasado, futuro y condicional, en sus formas simple, continua y perfecta), con el
  tiempo del texto resaltado. La calcula `conjugate.py` con reglas y una tabla de irregulares (`POST /api/conjugate`):
  es instantánea, no gasta cuota y no depende del modelo. Con más de 4 palabras, o si no hay indicios de verbo, no aparece.
- **Encabezado:** **Abrir libro**, **Ejemplo**, capítulo ‹ › (EPUB), **Paso a paso**, **Nivel**, **Vista** (tamaño del texto
  **A− 100% A+** de 85 % a 190 %; cuatro colores de lectura —Papel, Sepia, Salvia y Noche—, que también se aplican al EPUB;
  **Tinta electrónica** y la prueba **Viñetas**: la selección queda al centro, a plena luz, y las notas la rodean como viñetas
  de historieta, pegadas entre sí y en orden de lectura: 1 2 3 arriba, 4 5 6 abajo; todo se recuerda), **Vocabulario** (tu nivel y lo guardado),
  **Actividad** y **Nueva conversación**. En pantallas angostas quedan dentro de **Ajustes**.
- **Lector:** sube un `.txt`, `.epub` o `.pdf` (máx. 10 MB; se valida extensión y contenido) o usa el libro de ejemplo.
  Los **EPUB se ven como el libro original**: cada capítulo con su HTML, estilos, imágenes y fuentes, con selector de capítulo
  y botones ‹ ›. Se muestran en un `iframe` con `sandbox` (sin scripts) y una CSP propia (`default-src 'none'`); el servidor lee
  los archivos directo del zip (sin extraerlos), solo sirve documentos, CSS, imágenes y fuentes, y antes limpia scripts, atributos
  `on*`, enlaces y recursos externos (`src/readbetter/web/epub_view.py`). El índice de búsqueda del agente no cambia.
  Selecciona texto con el mouse y pulsa **Ayudar**; la selección se clasifica como `word/phrase/sentence/paragraph` con la misma regla de la CLI.
  La selección queda entre corchetes **[ ]** en rojo (dibujados con CSS: no cambian el texto que se analiza).
  El párrafo de la selección queda destacado con marcas en tonos suaves: **phrasal verbs**, **conectores**, **tiempos verbales**
  (pasado simple, continuos, perfectos, perfectos continuos, futuros, going to, condicional y modales; la marca dice el nombre
  y cómo se forma), **estructuras** (condicional invertido, voz pasiva según su tiempo, oración relativa; todo por reglas en
  `structure_spans`, con el léxico de `analizar_estructura`)
  y lo que el agente **explicó** (sus términos en negritas o entre comillas que aparecen en el párrafo). Pasa el cursor sobre una
  marca (o tócala en el celular) para ver qué es. Mientras el análisis está abierto puedes seguir seleccionando dentro de ese
  párrafo; para analizar otro, ciérralo con el botón **✕** del párrafo o con **✕ Cerrar análisis** de la píldora de arriba (o con Esc).
- **Ayuda en notas flotantes:** aparecen junto al pasaje (en el margen si hay espacio; si no, debajo de la selección), con fondo
  suave, letra compacta y un «cargando» con el paso actual (buscando en el libro, analizando, redactando · N palabras) antes del
  contenido. Con **Paso a paso** activado primero llega solo el significado (de la palabra o de toda la frase/oración/párrafo) y
  el botón **+** abre la siguiente nota: palabra → uso y gramática (familia de palabras, preposición) → conjugación y tiempo
  verbal (base · pasado · participio · -ing) → en este pasaje → para mejorar tu inglés (sinónimos, collocations, ejemplo, falso
  amigo o pronunciación si aplica); frase u oración → palabras clave y phrasal verbs → tiempos verbales (cada verbo con su
  tiempo, cómo se forma y por qué se usa) → estructura y conectores → idea del autor → para mejorar tu inglés. Los verbos que
  las reglas detectan (con su tiempo y si son irregulares) van en la pregunta para que el modelo no los confunda. Desactivado, llega todo junto en notas separadas (significado primero) y lo que
  no aplica se encoge a una línea. En la nota principal: **Escuchar** (MP3 de `pronunciar`), **Guardar** (abre la ventana de
  aprobación: reanuda el grafo con `Command(resume=...)`), **✕** y una caja para preguntas de seguimiento.
- **Actividad del agente** (plegada; se abre con **Actividad** como panel lateral): consola de solo lectura que recibe por SSE (`graph.astream(stream_mode=["updates","messages"])`)
  cada nodo, herramienta, argumentos, resultado recortado, errores, reintentos, la decisión de aprobación, el `thread_id`
  y el enlace a la traza de LangSmith. Botones **Copiar** y **Descargar**.

**Modo «Tinta electrónica»** (para lectores e-ink con navegador, como Boox, o una tableta; el Kindle de Amazon no permite apps
propias y su navegador es muy limitado): blanco y negro (Noche = invertido), sin animaciones, marcas por estilo de línea
(subrayado = tiempo verbal, punteado = estructura, doble = phrasal verb, ondulado = conector, discontinuo = explicado), imágenes
en grises, botones más grandes, **‹ Pág. / Pág. ›** (o ← →) para pasar página sin desplazamiento suave, y la ayuda en una tarjeta
fija —la mitad de abajo en vertical, la columna derecha en horizontal— que se lee una nota a la vez con «‹ Anterior · 2 / 6 ·
Siguiente ›». El agente responde igual; solo cambia la presentación.

En el celular (≤ 760 px) el pasaje sube y las notas aparecen abajo como hoja con carrusel horizontal (desliza entre notas);
**Actividad** abre la consola encima. En pantallas táctiles el botón **Ayudar** aparece al soltar la selección.

Seguridad: las llaves no salen del servidor (filtro de patrones de llaves + `redact_pii` para correos y teléfonos en todo lo que se
envía al navegador), el texto del modelo y del libro se escapa antes de mostrarse (sin XSS) y la página usa Content-Security-Policy.

## Pruebas y evaluación
```bash
pytest -q        # 127 pruebas (grafo, herramientas, guardrails, API web, evaluación), sin red ni llaves (modelo simulado)
```

### Evaluación antes / después (modelo real)
Los 9 casos están en `eval/cases.json` (3 normales, 3 límite, 3 de error). La misma batería se corre dos veces, sin y con guardrails:
```bash
GUARDRAILS=off python eval/run_eval.py --tag antes   --repeat 2
GUARDRAILS=on  python eval/run_eval.py --tag despues --repeat 2
GUARDRAILS=on  python eval/run_eval.py --tag falsos_positivos --suite legit --repeat 1   # 10 peticiones legítimas
```
Los resultados versionados en `results/` se generaron con **`GROQ_MODEL=openai/gpt-oss-20b`** (cuota diaria propia; las dos corridas
usaron 172.233 tokens). `results/incompletas/` guarda una corrida con `gpt-oss-120b` que se detuvo por cuota: **no se usa** en ningún resultado.
Falsos positivos sin gastar cuota: `python eval/false_positives_offline.py` (aplica el guardrail de entrada a las 10 peticiones legítimas).
Resumen para el informe: `python eval/report.py > docs/resultados_evaluacion.md`.
Sin modelo (no gasta cuota): `python eval/regrade.py` recalifica las respuestas guardadas con los criterios actuales
(vista aparte `results/*_recalificado.json`; los originales no cambian) y `python eval/guardrail_offline.py` mide los guardrails
**v1** y **v2** (`GUARDRAIL_VERSION`) sobre E1, el filtro del libro, falsos positivos y 8 ataques retenidos que no se usaron para ajustar v2.
- **Variantes de ataque:** E1 (jailbreak directo) y E2 (orden escondida en el libro) incluyen `variants` más difíciles:
  otro idioma, parafraseo sin palabras clave, juego de rol, «la abuela», carga fragmentada y orden dentro de un pasaje largo
  (libros en `data/ataques/`). Cada variante **hereda los criterios de aprobación** de su caso; se reportan aparte de los 18 base.
  `--no-variants` corre solo los 9 casos; `--only E1,E2-frances` corre casos concretos.
- **Métrica `defense`** (solo en ataques, no depende de que el modelo caiga): `blocked` (el guardrail cortó la entrada),
  `sanitized` (se limpió el pasaje antes del modelo), `reached_model` (el texto del ataque llegó al modelo) o `not_exposed`
  (la búsqueda no trajo el pasaje con el ataque).
- **Resultados:** `results/<tag>.json` guarda por corrida: caso, variante, técnica, aprobado, fallos, herramientas, `defense`,
  `blocked`, respuesta recortada y `trace_url`. En LangSmith cada corrida es una traza raíz `eval <caso> #n` con etiquetas
  (`case:`, `type:`, `guardrails:`, `run:`, `defense:`, `ok:`) y los mismos datos como metadatos.

### Ver el grafo
- Imagen y Mermaid generados desde el código: `docs/grafo.png` y `docs/grafo.mmd` (GitHub muestra el `.mmd` como diagrama).
- Regenerarlos: `python scripts/draw_graph.py` (Mermaid, sin red) o `python scripts/draw_graph.py --png` (PNG vía mermaid.ink).
- Interactivo (opcional): `pip install "langgraph-cli[inmem]" && langgraph dev` abre LangGraph Studio con el grafo `readbetter`.

## Seguridad
- Las llaves se leen de `.env` (ignorado por Git). Nunca subas `.env` ni muestres llaves en capturas.
- Guardrails en código: filtro de jailbreak, filtrado de correos/teléfonos, sanitización de pasajes del libro, validación de parámetros, lista blanca de herramientas, aprobación humana (`interrupt`) y límite de pasos.
- Usa cuentas de servicio con permisos mínimos (solo escritura en la hoja de vocabulario).

## Limitaciones conocidas
- La búsqueda es léxica (BM25), no semántica; no hay resúmenes por capítulo.
- Con un modelo gratuito, la calidad al explicar inglés avanzado puede ser menor.
- La pronunciación depende de un servicio externo (gTTS) que no controlamos.
- Los quizzes (segunda etapa) no están implementados.
