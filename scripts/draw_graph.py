"""Regenera docs/grafo.mmd (y opcionalmente docs/grafo.png) desde el código, sin llaves ni modelo real.

    python scripts/draw_graph.py          # escribe docs/grafo.mmd e imprime el Mermaid
    python scripts/draw_graph.py --png    # además docs/grafo.png (usa el servicio en línea mermaid.ink)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from langchain_core.language_models.fake_chat_models import FakeListChatModel  # noqa: E402

from readbetter.book import BookIndex, set_book  # noqa: E402
from readbetter.graph import build_graph  # noqa: E402


class _Dummy(FakeListChatModel):
    """Modelo de relleno: dibujar el grafo no llama al modelo."""

    def bind_tools(self, tools, **kwargs):
        return self


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--png", action="store_true")
    a = ap.parse_args()
    set_book(BookIndex.from_file(ROOT / "data" / "sample_history.txt"))
    g = build_graph(_Dummy(responses=["-"])).get_graph()
    mmd = g.draw_mermaid()
    (ROOT / "docs" / "grafo.mmd").write_text(mmd, encoding="utf-8")
    print(mmd)
    if a.png:
        (ROOT / "docs" / "grafo.png").write_bytes(g.draw_mermaid_png())
        print("docs/grafo.png actualizado")


if __name__ == "__main__":
    main()
