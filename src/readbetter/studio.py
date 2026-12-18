"""Punto de entrada para LangGraph Studio (`langgraph dev`). Studio aporta checkpointer y store."""
from pathlib import Path

from .book import BookIndex, set_book
from .config import get_model
from .graph import build_graph

set_book(BookIndex.from_file(Path(__file__).resolve().parents[2] / "data" / "sample_history.txt"))
graph = build_graph(get_model())
