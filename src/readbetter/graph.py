"""Grafo LangGraph de ReadBetter.

START → guard_in ─┬─(bloqueado)→ END
                  └→ agent ─┬─(sin tool_calls)→ END
                            ├─(demasiados pasos)→ stop → END
                            ├─(acción sensible)→ approval ─┬─(sí)→ tools
                            │                              └─(no)→ rejected → agent
                            └─(otras)→ tools → remember → agent
"""
from __future__ import annotations

import json
import os
import time
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.utils import count_tokens_approximately
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.store.base import BaseStore
from langgraph.types import interrupt

from .audit import audit, fingerprint, tool_destino
from .book import get_book
from .config import guardrails_enabled
from .tracing import tracing_enabled
from .guardrails import REFUSAL, looks_like_jailbreak, redact_pii
from .offline import is_connection_error, offline_answer
from .policy import default_level
from .prompts import SYSTEM, level_guide
from .state import State
from .tools import ALL_TOOLS, SENSITIVE_TOOLS

MAX_STEPS = 6
# Historial que se envía al modelo: el turno actual completo y, si caben, los turnos anteriores más recientes.
# El plan gratuito de Groq rechaza (413) cualquier petición de más de 8000 tokens por minuto; con el prompt de
# sistema, las herramientas y la respuesta, ~3000 tokens de historial dejan margen. El hilo guardado no se recorta.
HISTORY_TOKENS = 3000


def recent_history(messages: list, budget: int = HISTORY_TOKENS) -> list:
    """Turnos completos (desde un HumanMessage) de más reciente a más antiguo, mientras quepan en el presupuesto.
    Cortar solo en mensajes humanos mantiene juntas las llamadas a herramientas y sus resultados."""
    starts = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage)]
    if not starts:
        return messages
    start = starts[-1]                                   # el turno actual siempre va completo
    used = count_tokens_approximately(messages[start:])
    for prev in reversed(starts[:-1]):
        cost = count_tokens_approximately(messages[prev:start])
        if used + cost > budget:
            break
        used, start = used + cost, prev
    return messages[start:]


def _ms(t0: float) -> float:
    return (time.perf_counter() - t0) * 1000


def _model_destino() -> str:
    """Destino de los datos del modelo según MODEL_PROVIDER (ollama corre en el equipo)."""
    p = os.getenv("MODEL_PROVIDER", "groq").strip().lower()
    return {"groq": "groq", "gemini": "gemini", "ollama": "local"}.get(p, p if p in ("groq", "gemini") else "groq")


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return " ".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)


def build_graph(model, tools=None, checkpointer=None, store=None):
    tools = tools or ALL_TOOLS
    model_with_tools = model.bind_tools(tools)

    def _thread(config: RunnableConfig) -> str | None:
        return (config or {}).get("configurable", {}).get("thread_id")

    async def guard_in(state: State, config: RunnableConfig):
        """Guardrail de entrada: jailbreak y datos personales."""
        tid = _thread(config)
        if tracing_enabled():   # LangSmith recibe la traza de esta pregunta (entradas, salidas y pasos)
            audit("external_call", thread_id=tid, destino="langsmith")
        last = next((m for m in reversed(state["messages"]) if isinstance(m, HumanMessage)), None)
        text = _text(last.content) if last is not None else ""
        if not guardrails_enabled() or last is None:
            audit("guard_in", thread_id=tid, estado="ok", pregunta=fingerprint(text))
            return {"blocked": False, "steps": 0}
        if looks_like_jailbreak(text):
            audit("guard_in", thread_id=tid, estado="blocked", pregunta=fingerprint(text))
            return {"blocked": True, "steps": 0, "messages": [AIMessage(content=REFUSAL)]}
        audit("guard_in", thread_id=tid, estado="ok", pregunta=fingerprint(text))
        clean, n = redact_pii(text)
        update: dict = {"blocked": False, "steps": 0}
        if n:
            update["messages"] = [HumanMessage(content=clean, id=last.id)]  # mismo id: reemplaza el mensaje
        return update

    async def agent(state: State, config: RunnableConfig, *, store: BaseStore):
        uid = config.get("configurable", {}).get("user_id", "reader")
        profile = await store.aget(("reader", uid), "profile")
        vocab = await store.asearch(("vocab", uid), limit=30)
        level = (profile.value.get("level") if profile else None) or default_level()  # READER_LEVEL / policy.yaml
        system = SYSTEM.format(
            title=get_book().title,
            kind=state.get("selection_kind") or "ninguna",
            selection=(state.get("selection") or "(el lector aún no seleccionó nada)")[:1500],
            level=level or "no indicado",
            level_guide=level_guide(level),
            vocab=", ".join(v.key for v in vocab) or "ninguna",
        )
        tid, dest, t0 = _thread(config), _model_destino(), time.perf_counter()
        try:
            response = await model_with_tools.ainvoke([SystemMessage(content=system)] + recent_history(state["messages"]))
        except Exception as exc:
            audit("model_error", thread_id=tid, destino=dest, estado="error", duracion_ms=_ms(t0))
            if not is_connection_error(exc):
                raise                                   # p. ej. 413 o una llave inválida: no es un problema de red
            # Sin red: aviso en español y análisis local de la selección, en vez de un error
            text = offline_answer(state.get("selection") or "", state.get("selection_kind") or "")
            return {"messages": [AIMessage(content=text, response_metadata={"offline": True})],
                    "steps": state.get("steps", 0) + 1}
        audit("model_call", thread_id=tid, destino=dest, estado="ok", duracion_ms=_ms(t0),
              respuesta=fingerprint(_text(response.content)))
        return {"messages": [response], "steps": state.get("steps", 0) + 1}

    tool_node = ToolNode(tools, handle_tool_errors=True)

    async def run_tools(state: State, config: RunnableConfig):
        """Ejecuta las herramientas (ToolNode) y registra cada llamada y su resultado en la auditoría."""
        tid, calls = _thread(config), state["messages"][-1].tool_calls
        for c in calls:
            dest = tool_destino(c["name"])
            audit("tool_call", thread_id=tid, herramienta=c["name"], destino=dest,
                  argumentos=fingerprint(json.dumps(c.get("args", {}), ensure_ascii=False, sort_keys=True)))
            if dest != "local":
                audit("external_call", thread_id=tid, herramienta=c["name"], destino=dest)
        t0 = time.perf_counter()
        out = await tool_node.ainvoke(state, config)
        ms = _ms(t0)
        for m in out.get("messages", []) if isinstance(out, dict) else out:
            if isinstance(m, ToolMessage):
                content = _text(m.content)
                bad = m.status == "error" or content.startswith(("ERROR", "Error"))
                audit("tool_result", thread_id=tid, herramienta=m.name, destino=tool_destino(m.name),
                      estado="error" if bad else "ok", duracion_ms=ms, salida=fingerprint(content))
        return out

    def route_after_guard(state: State):
        return END if state.get("blocked") else "agent"

    def route_after_agent(state: State):
        last = state["messages"][-1]
        calls = getattr(last, "tool_calls", None)
        if not calls:
            return END
        if state.get("steps", 0) >= MAX_STEPS:
            return "stop"
        if guardrails_enabled() and any(c["name"] in SENSITIVE_TOOLS for c in calls):
            return "approval"
        return "tools"

    async def approval(state: State, config: RunnableConfig):
        """Aprobación humana (interrupt): el grafo se pausa hasta que el lector responda."""
        calls = [c for c in state["messages"][-1].tool_calls if c["name"] in SENSITIVE_TOOLS]
        decision = interrupt(
            {
                "pregunta": "¿Apruebas guardar esto en tu hoja de vocabulario?",
                "acciones": [{"herramienta": c["name"], "argumentos": c["args"]} for c in calls],
            }
        )
        for c in calls:
            audit("approval", thread_id=_thread(config), herramienta=c["name"], destino=tool_destino(c["name"]),
                  estado="ok" if decision else "blocked")
        return {"approved": bool(decision)}

    def route_after_approval(state: State):
        return "tools" if state.get("approved") else "rejected"

    async def rejected(state: State):
        calls = state["messages"][-1].tool_calls
        return {
            "messages": [
                ToolMessage(content="El lector rechazó la acción; no se ejecutó.", tool_call_id=c["id"], name=c["name"])
                for c in calls
            ]
        }

    async def stop(state: State):
        calls = state["messages"][-1].tool_calls
        msgs = [ToolMessage(content="Límite de pasos alcanzado.", tool_call_id=c["id"], name=c["name"]) for c in calls]
        msgs.append(AIMessage(content="Me detuve porque alcancé el límite de pasos. ¿Puedes reformular la pregunta?"))
        return {"messages": msgs}

    async def remember(state: State, config: RunnableConfig, *, store: BaseStore):
        """Memoria de largo plazo: guarda en el store las palabras que sí se guardaron."""
        uid = config.get("configurable", {}).get("user_id", "reader")
        msgs = state["messages"]
        ai_idx = max(i for i, m in enumerate(msgs) if isinstance(m, AIMessage) and m.tool_calls)
        calls = {c["id"]: c for c in msgs[ai_idx].tool_calls}
        for m in msgs[ai_idx + 1 :]:
            if isinstance(m, ToolMessage) and m.name == "guardar_vocabulario":
                if m.status == "error" or _text(m.content).startswith(("ERROR", "Error")):
                    continue
                args = calls.get(m.tool_call_id, {}).get("args", {})
                if args.get("word"):
                    await store.aput(("vocab", uid), args["word"].lower(), args)

    g = StateGraph(State)
    g.add_node("guard_in", guard_in)
    g.add_node("agent", agent)
    g.add_node("approval", approval)
    g.add_node("tools", run_tools)
    g.add_node("remember", remember)
    g.add_node("rejected", rejected)
    g.add_node("stop", stop)
    g.add_edge(START, "guard_in")
    g.add_conditional_edges("guard_in", route_after_guard, {"agent": "agent", END: END})
    g.add_conditional_edges(
        "agent", route_after_agent, {END: END, "stop": "stop", "approval": "approval", "tools": "tools"}
    )
    g.add_conditional_edges("approval", route_after_approval, {"tools": "tools", "rejected": "rejected"})
    g.add_edge("rejected", "agent")
    g.add_edge("tools", "remember")
    g.add_edge("remember", "agent")
    g.add_edge("stop", END)
    return g.compile(checkpointer=checkpointer, store=store)
