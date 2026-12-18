"""Vista fiel de un EPUB para el lector web: capítulos con su HTML, estilos, imágenes y fuentes originales.

El EPUB es contenido NO confiable. Nada se extrae a disco: cada archivo se lee del zip solo si figura en él, y
antes de servirlo se limpia:
- XHTML: se quitan scripts, iframes, formularios, atributos on*, enlaces externos y rutas peligrosas.
- CSS: se quitan @import y url() externos, expression() y bindings.
- Solo se sirven tipos de una lista blanca (documentos, CSS, imágenes y fuentes).
Además, el navegador lo muestra en un iframe con sandbox (sin scripts) y con una CSP propia (ver app.py).
"""
from __future__ import annotations

import posixpath
import re
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup, Comment

MAX_ENTRY = 15 * 1024 * 1024       # tamaño máximo de un archivo dentro del EPUB (descomprimido)
MAX_TOTAL = 200 * 1024 * 1024      # defensa contra «zip bombs»

DOC_TYPES = {"application/xhtml+xml", "text/html"}
TYPES = {
    "application/xhtml+xml": "text/html; charset=utf-8", "text/html": "text/html; charset=utf-8",
    "text/css": "text/css; charset=utf-8",
    "image/jpeg": "image/jpeg", "image/png": "image/png", "image/gif": "image/gif", "image/webp": "image/webp",
    "image/svg+xml": "image/svg+xml",
    "font/otf": "font/otf", "font/ttf": "font/ttf", "font/woff": "font/woff", "font/woff2": "font/woff2",
    "application/vnd.ms-opentype": "font/otf", "application/font-sfnt": "font/ttf", "application/x-font-ttf": "font/ttf",
    "application/x-font-opentype": "font/otf", "application/font-woff": "font/woff",
}
_EXT_TYPES = {".xhtml": "application/xhtml+xml", ".html": "text/html", ".htm": "text/html", ".css": "text/css",
              ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp",
              ".svg": "image/svg+xml", ".otf": "font/otf", ".ttf": "font/ttf", ".woff": "font/woff", ".woff2": "font/woff2"}

_DROP_TAGS = ["script", "noscript", "iframe", "frame", "frameset", "object", "embed", "applet", "form", "input",
              "button", "textarea", "select", "base", "audio", "video", "source", "track", "portal"]
_URL_ATTRS = {"href", "src", "xlink:href", "poster", "srcset", "data", "action", "formaction", "background"}
_SCHEME = re.compile(r"^\s*([a-z][a-z0-9+.\-]*):", re.I)


def _safe_url(value: str, allow_fragment: bool = True) -> bool:
    """Solo rutas relativas dentro del libro (o #ancla, o imágenes data:)."""
    v = value.strip()
    if not v:
        return False
    if v.startswith("#"):
        return allow_fragment
    if v.startswith("//"):
        return False
    m = _SCHEME.match(v)
    if m:
        return m.group(1).lower() == "data" and v[5:].lstrip().lower().startswith("image/") and "svg" not in v[:40].lower()
    return True


def sanitize_css(css: str) -> str:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"@import[^;]*;", "", css, flags=re.I)
    css = re.sub(r"expression\s*\(|-moz-binding|behavior\s*:|javascript:", "", css, flags=re.I)

    def _url(m: re.Match) -> str:
        inner = m.group(1).strip().strip("'\"")
        return m.group(0) if _safe_url(inner, allow_fragment=False) else "none"

    return re.sub(r"url\(\s*([^)]*)\)", _url, css, flags=re.I)


def sanitize_document(html: bytes | str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.find_all(string=lambda s: isinstance(s, Comment)):
        node.extract()
    for tag in soup.find_all(_DROP_TAGS):
        tag.decompose()
    for tag in soup.find_all("meta"):
        if tag.get("http-equiv"):
            tag.decompose()
    for tag in soup.find_all("link"):
        rel = " ".join(tag.get("rel") or []).lower()
        if "stylesheet" not in rel or not _safe_url(tag.get("href", ""), allow_fragment=False):
            tag.decompose()
    for tag in soup.find_all(True):
        for attr in list(tag.attrs):
            low = attr.lower()
            if low.startswith("on"):
                del tag[attr]
            elif low in _URL_ATTRS:
                val = tag[attr] if isinstance(tag[attr], str) else " ".join(tag[attr])
                if low == "srcset" or not _safe_url(val):
                    del tag[attr]
            elif low == "style":
                tag[attr] = sanitize_css(tag[attr])
        if tag.name == "style" and tag.string:
            tag.string = sanitize_css(tag.string)
    out = str(soup)
    out = re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", out)
    if not re.match(r"\s*<!doctype", out, re.I):
        out = "<!DOCTYPE html>\n" + out
    return out


@dataclass
class Chapter:
    path: str   # ruta dentro del zip
    title: str


class EpubView:
    def __init__(self, path: str | Path):
        self.id = uuid.uuid4().hex[:12]
        self.zip = zipfile.ZipFile(path)
        infos = self.zip.infolist()
        if sum(i.file_size for i in infos) > MAX_TOTAL:
            raise ValueError("El EPUB descomprimido es demasiado grande")
        self.names = {i.filename for i in infos}
        self.types: dict[str, str] = {}
        self.title = ""
        self.chapters: list[Chapter] = []
        self._parse()

    # ---------- estructura del EPUB ----------
    def _xml(self, name: str) -> ET.Element:
        return ET.fromstring(self.read(name))

    def _parse(self) -> None:
        container = self._xml("META-INF/container.xml")
        rootfile = next((e.get("full-path") for e in container.iter() if e.tag.endswith("rootfile")), None)
        if not rootfile or rootfile not in self.names:
            raise ValueError("EPUB sin archivo OPF")
        opf = self._xml(rootfile)
        base = posixpath.dirname(rootfile)
        title = next((e.text for e in opf.iter() if e.tag.endswith("}title") and e.text), "")
        self.title = title.strip()
        manifest: dict[str, str] = {}
        for item in opf.iter():
            if item.tag.endswith("}item") and item.get("href"):
                path = posixpath.normpath(posixpath.join(base, unquote(item.get("href"))))
                manifest[item.get("id", "")] = path
                self.types[path] = (item.get("media-type") or "").lower()
        for ref in opf.iter():
            if ref.tag.endswith("}itemref") and ref.get("linear", "yes") != "no":
                path = manifest.get(ref.get("idref", ""))
                if path in self.names and self.types.get(path) in DOC_TYPES:
                    self.chapters.append(Chapter(path, self._chapter_title(path, len(self.chapters) + 1)))
        if not self.chapters:
            raise ValueError("El EPUB no tiene capítulos legibles")

    def _chapter_title(self, path: str, n: int) -> str:
        try:
            soup = BeautifulSoup(self.read(path), "html.parser")
        except Exception:
            return f"Sección {n}"
        for names in (["h1", "h2", "h3"], ["title"]):  # primero el encabezado visible; luego <title>
            for tag in soup.find_all(names):
                text = " ".join(tag.get_text(" ", strip=True).split())
                if text:
                    return text[:90]
        return "Portada" if n == 1 and soup.find(["img", "image"]) else f"Sección {n}"

    # ---------- archivos ----------
    def read(self, name: str) -> bytes:
        info = self.zip.getinfo(name)
        if info.file_size > MAX_ENTRY:
            raise ValueError("Archivo demasiado grande dentro del EPUB")
        return self.zip.read(info)

    def media_type(self, name: str) -> str | None:
        t = self.types.get(name) or _EXT_TYPES.get(posixpath.splitext(name)[1].lower(), "")
        return t if t in TYPES else None

    def serve(self, name: str) -> tuple[bytes, str] | None:
        """(contenido, content-type) ya limpio, o None si no existe o no está permitido."""
        name = posixpath.normpath(unquote(name))
        if name.startswith(("../", "/")) or name not in self.names:
            return None
        mt = self.media_type(name)
        if not mt:
            return None
        data = self.read(name)
        if mt in DOC_TYPES:
            return sanitize_document(data).encode("utf-8"), TYPES[mt]
        if mt == "text/css":
            return sanitize_css(data.decode("utf-8", errors="replace")).encode("utf-8"), TYPES[mt]
        return data, TYPES[mt]

    def payload(self) -> dict:
        return {"id": self.id, "title": self.title,
                "chapters": [{"title": c.title, "href": f"/epub/{self.id}/{c.path}"} for c in self.chapters]}
