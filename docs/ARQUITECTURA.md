# Arquitectura y decisiones de diseño

## Sistema actual vs. propuesto
- **Hoy (prototipo ReadBetter v4):** el lector selecciona texto y la interfaz envía la petición a Claude dentro del artefacto; no hay memoria, ni aprobación, ni herramientas propias.
- **Propuesto (este repositorio):** un agente con entrada (selección + pregunta), modelo, 4 herramientas, estado, memoria (corto y largo plazo) y aprobación humana antes de escribir en la hoja.

## Grafo (generado desde el código)
Ver `grafo.mmd` / `grafo.png` (`app.get_graph().draw_mermaid()`).

```mermaid
graph TD;
  start([entrada]) --> guard_in
  guard_in -.bloqueado.-> fin([fin])
  guard_in -.-> agent
  agent -.sin herramientas.-> fin
  agent -.demasiados pasos.-> stop --> fin
  agent -.acción sensible.-> approval
  approval -.sí.-> tools
  approval -.no.-> rejected --> agent
  agent -.otras.-> tools --> remember --> agent
```

## Recorrido de una solicitud
1. El lector selecciona «fend off» y escribe «guárdala».
2. `guard_in` revisa jailbreak y oculta correos o teléfonos.
3. `agent` recibe el prompt de sistema (libro, selección, nivel, vocabulario guardado) y decide llamar `guardar_vocabulario`.
4. Como es una acción sensible, `approval` pausa el grafo con `interrupt()` y muestra qué se guardará.
5. Si el lector aprueba, `tools` ejecuta la herramienta (servidor MCP en línea); si rechaza, `rejected` informa al modelo.
6. `remember` guarda la palabra en el store (memoria de largo plazo) y `agent` responde.

## Memoria
- **Corto plazo:** checkpointer SQLite (`AsyncSqliteSaver`) por `thread_id`. Si el proceso se reinicia, la conversación y una aprobación pendiente se reanudan.
- **Largo plazo:** store SQLite (`AsyncSqliteStore`): nivel del lector y vocabulario guardado, por `user_id`.

## Enrutamiento y condiciones de paro
- `guard_in` → bloqueado: termina sin llamar al modelo.
- `agent` → sin `tool_calls`: termina; acción sensible: `approval`; otra: `tools`; más de 6 pasos: `stop`.

## Decisiones de diseño (completar el «porqué» con tu experiencia)
| Decisión | Opción elegida | Alternativa | Razón |
|---|---|---|---|
| Orquestación | LangGraph | LangChain (agente simple) | Estado persistente, aprobación humana con `interrupt` y reanudación tras reinicio |
| Memoria corto plazo | SQLite checkpointer | Memoria en RAM | Sobrevive a reinicios; costo: archivo local, un solo usuario |
| Memoria largo plazo | Store SQLite | Base de datos remota | Cero costo y sin llaves; no escala a varios usuarios |
| Contexto del libro | BM25 local | Embeddings + base vectorial | Sin costo ni llave y sin salir del libro; no capta sinónimos |
| Modelo | Gemini/Groq/Ollama (gratuito) | Claude por API (pago) | La rúbrica pide modelo gratuito; el proveedor es intercambiable por `.env` |
| Servicios externos | gTTS (voz) + hoja por MCP | Diccionario en línea | El agente no consulta fuentes externas para explicar |
| Seguridad | Guardrails en código | Solo prompt de sistema | El prompt no basta contra inyección en el libro |

## Requisitos no funcionales
Persistencia (SQLite), recuperación (reanudar `interrupt`, reintentos MCP), costo cero (modelo gratuito), seguridad (llaves en `.env`, aprobación, filtros), latencia (una llamada al modelo por paso, máx. 6).
