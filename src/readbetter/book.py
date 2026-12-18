"""Carga de libros (TXT, EPUB, PDF) y búsqueda local por BM25. No sale a Internet."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from rank_bm25 import BM25Okapi

_TOKEN = re.compile(r"[A-Za-zÀ-ÿ']+")


@dataclass
class Chunk:
    idx: int
    text: str


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text)]


def _split_paragraphs(raw: str, max_chars: int = 900) -> list[str]:
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", raw)]
    out: list[str] = []
    for p in paras:
        if not p:
            continue
        while len(p) > max_chars:  # párrafos largos: cortar en el último punto
            cut = p.rfind(". ", 0, max_chars)
            cut = cut + 1 if cut > 200 else max_chars
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            out.append(p)
    return out


def read_text(path: str | Path) -> str:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"No existe el archivo: {path}")
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return path.read_text(encoding="utf-8", errors="replace")
    if suffix == ".pdf":
        from pypdf import PdfReader

        return "\n\n".join((page.extract_text() or "") for page in PdfReader(str(path)).pages)
    if suffix == ".epub":
        from bs4 import BeautifulSoup
        from ebooklib import ITEM_DOCUMENT, epub

        book = epub.read_epub(str(path))
        # Todos los bloques con texto (no solo <p>): listas, citas, títulos menores, pies de figura, tablas.
        # Se toman los bloques «hoja» para no repetir el texto de un <li> que contiene un <p>.
        blocks = ["p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "figcaption", "dt", "dd", "td", "th", "pre"]
        parts = []
        for item in book.get_items_of_type(ITEM_DOCUMENT):
            soup = BeautifulSoup(item.get_content(), "html.parser")
            texts = [b.get_text(" ", strip=True) for b in soup.find_all(blocks) if not b.find(blocks)]
            parts.append("\n\n".join(t for t in texts if t))
        return "\n\n".join(parts)
    raise ValueError(f"Formato no soportado: {suffix} (usa .txt, .pdf o .epub)")


class BookIndex:
    """Índice local del libro cargado."""

    def __init__(self, title: str, chunks: list[Chunk]):
        if not chunks:
            raise ValueError("El libro no tiene texto legible.")
        self.title = title
        self.chunks = chunks
        self._bm25 = BM25Okapi([_tokens(c.text) or [""] for c in chunks])

    @classmethod
    def from_file(cls, path: str | Path) -> "BookIndex":
        path = Path(path)
        paras = _split_paragraphs(read_text(path))
        return cls(path.stem, [Chunk(i, t) for i, t in enumerate(paras)])

    def search(self, query: str, k: int = 3) -> list[Chunk]:
        q = _tokens(query)
        if not q:
            return []
        scores = self._bm25.get_scores(q)
        ranked = sorted(range(len(self.chunks)), key=lambda i: scores[i], reverse=True)
        return [self.chunks[i] for i in ranked[:k] if scores[i] > 0]


# Libro activo de la sesión (lo fija la CLI con set_book).
_CURRENT: BookIndex | None = None


def set_book(book: BookIndex) -> None:
    global _CURRENT
    _CURRENT = book


def get_book() -> BookIndex:
    if _CURRENT is None:
        raise RuntimeError("No hay un libro cargado. Usa /libro <ruta>.")
    return _CURRENT
