from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

ROOT = Path(__file__).resolve().parents[1]


class ScriptedModel(BaseChatModel):
    """Modelo simulado: devuelve respuestas predefinidas (sirve para probar el grafo sin red ni llaves)."""

    script: list[Any]  # AIMessage, o una excepción para simular un error del proveedor
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        item = self.script[min(self.calls, len(self.script) - 1)]
        object.__setattr__(self, "calls", self.calls + 1)
        if isinstance(item, Exception):
            raise item
        msg = item.model_copy(update={"id": None})
        return ChatResult(generations=[ChatGeneration(message=msg)])


def tool_call(name: str, args: dict, id_: str = "c1") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": id_}])


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("GUARDRAILS", "on")
    monkeypatch.setenv("AUDIT_LOG", str(tmp_path / "audit.jsonl"))  # las pruebas no escriben en logs/ del proyecto
    monkeypatch.setenv("LANGSMITH_TRACING", "false")  # las pruebas no salen a la red aunque .env active trazas
    monkeypatch.delenv("MCP_SERVER_URL", raising=False)
    monkeypatch.delenv("MCP_SAVE_TOOL", raising=False)
    import readbetter.mcp_tools as m

    monkeypatch.setattr(m, "LOCAL_CSV", tmp_path / "vocab.csv")
    from readbetter.book import BookIndex, set_book

    set_book(BookIndex.from_file(ROOT / "data" / "sample_history.txt"))
