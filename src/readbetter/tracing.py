"""Utilidades de LangSmith compartidas por la interfaz web y la evaluación."""
from __future__ import annotations

import asyncio
import os
import warnings

_PROJECT_IDS: dict[str, str] = {}


def tracing_enabled() -> bool:
    return os.getenv("LANGSMITH_TRACING", "").lower() == "true" and bool(os.getenv("LANGSMITH_API_KEY"))


def trace_url(run_id: str) -> str | None:
    """URL de la traza raíz `run_id` en LangSmith (None si el trazado está apagado o falla)."""
    if not tracing_enabled():
        return None
    try:
        from langsmith import Client

        client = Client()
        project = os.getenv("LANGSMITH_PROJECT", "default")
        if project not in _PROJECT_IDS:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                _PROJECT_IDS[project] = str(client.read_project(project_name=project).id)
        # run_id es la raíz de la traza, así que trace_id = run_id
        resp = client.runs.get_url(str(run_id), project_id=_PROJECT_IDS[project], trace_id=str(run_id))
        if asyncio.iscoroutine(resp):  # algunas versiones lo exponen como asíncrono; se llama desde un hilo sin bucle
            resp = asyncio.run(resp)
        return getattr(resp, "url", None) or (resp.get("url") if isinstance(resp, dict) else None)
    except Exception:
        return None
