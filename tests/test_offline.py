"""Sin red con el modelo: mensaje claro en español, model_error en la auditoría y análisis local, sin error."""
import json
import os

import httpx
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from readbetter.graph import build_graph
from readbetter.offline import OFFLINE_MSG, is_connection_error

from .conftest import ScriptedModel
from .test_web import ask, make_client  # noqa: F401  (fixture)


class APIConnectionError(Exception):
    """Imita groq.APIConnectionError: el SDK la lanza tras sus reintentos cuando no hay conexión."""


def sin_red():
    try:
        raise httpx.ConnectError("[Errno 8] nodename nor servname provided, or not known")
    except httpx.ConnectError as e:
        try:
            raise APIConnectionError("Connection error.") from e
        except APIConnectionError as outer:
            return outer


def test_distingue_red_de_otros_errores():
    assert is_connection_error(sin_red()) and is_connection_error(ConnectionError("x"))
    assert not is_connection_error(ValueError("Error code: 413 - Request too large"))


async def test_grafo_responde_con_analisis_local():
    graph = build_graph(ScriptedModel(script=[sin_red()]), checkpointer=InMemorySaver(), store=InMemoryStore())
    res = await graph.ainvoke({"messages": [HumanMessage(content="¿Qué significa?")], "selection": "fled", "selection_kind": "word"},
                              {"configurable": {"thread_id": "t-off", "user_id": "u1"}})
    out = res["messages"][-1].content
    assert OFFLINE_MSG in out and "Análisis automático" in out and "En el libro" in out and "**flee**" in out
    recs = [json.loads(x) for x in open(os.environ["AUDIT_LOG"], encoding="utf-8").read().splitlines()]
    assert [r["estado"] for r in recs if r["evento"] == "model_error"] == ["error"]


def test_api_sin_red_avisa_y_no_da_error(make_client):  # noqa: F811
    c = make_client([sin_red()])
    evs = ask(c, selection="fled", question="¿Qué significa?")
    types = [e["type"] for e in evs]
    assert "error" not in types and "offline" in types
    answer = next(e for e in evs if e["type"] == "answer")["text"]
    assert OFFLINE_MSG in answer and "flee" in answer


def test_cli_sin_red_sigue_funcionando(monkeypatch, tmp_path, capsys):
    import readbetter.cli as cli
    model = ScriptedModel(script=[sin_red()])
    monkeypatch.setattr(cli, "get_model", lambda: model)
    monkeypatch.setattr(cli, "DB", str(tmp_path / "cli.sqlite"))
    feed = iter(["/sel fled", "¿Qué significa aquí?", "/leer 1", "/salir"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(feed))
    import argparse
    import asyncio
    from .conftest import ROOT
    asyncio.run(cli.amain(argparse.Namespace(book=str(ROOT / "data" / "sample_history.txt"), thread="t", user="u")))
    out = capsys.readouterr().out
    assert OFFLINE_MSG in out and "Párrafo 1 de 5" in out     # avisa y se puede seguir leyendo
