# Mapa rúbrica → repositorio → capturas

| Sección | Dónde está | Capturas obligatorias (con Figura N y pie) |
|---|---|---|
| 1. Problema y alcance | README «Qué hace»; informe | datos de entrada sintéticos (`data/*.txt`); árbol de carpetas |
| 2. Diseño | `docs/ARQUITECTURA.md`, `graph.py`, `state.py` | diagrama; `draw_mermaid()` (`docs/grafo.png`); definición del estado |
| 3. Funcionamiento | README, `tools.py`, `mcp_tools.py` | terminal instalando y arrancando; conversación con la herramienta llamada; resultado en la hoja; config MCP y `.gitignore` con `.env` |
| 4. Pruebas | `eval/cases.json`, `tests/` | traza LangSmith de 1 caso por tipo; un caso fallido y su versión corregida |
| 5. Riesgos y controles | `guardrails.py`, `graph.py` | código del guardrail; comparación antes/después en LangSmith; jailbreak bloqueado |

Oculta llaves, tokens, correos y datos personales en todas las capturas.

> **Nota sobre la interfaz gráfica.** La ventana «Actividad del agente» (`python -m readbetter.web`) muestra en vivo los nodos,
> herramientas, argumentos, resultados y aprobaciones de cada corrida. Es **evidencia complementaria**: ayuda a ilustrar el
> funcionamiento en las capturas, pero **no reemplaza las trazas de LangSmith**, que son el registro oficial (con tiempos,
> entradas/salidas completas y etiquetas por caso para comparar antes/después).
