"""EPUB con su formato original en el lector web: capítulos, estilos e imágenes, siempre limpios (sin red)."""
from __future__ import annotations

import io
import zipfile

import pytest
from langchain_core.messages import AIMessage

from .test_web import make_client  # noqa: F401  (fixture)

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")
OPF = """<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Libro de Prueba</dc:title></metadata>
  <manifest><item id="c1" href="Text/ch1.xhtml" media-type="application/xhtml+xml"/>
    <item id="c2" href="Text/ch2.xhtml" media-type="application/xhtml+xml"/>
    <item id="css" href="Styles/book.css" media-type="text/css"/>
    <item id="img" href="Images/pic.png" media-type="image/png"/>
    <item id="js" href="evil.js" media-type="application/javascript"/></manifest>
  <spine><itemref idref="c1"/><itemref idref="c2"/></spine></package>"""
CH1 = """<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>t</title>
  <link rel="stylesheet" href="../Styles/book.css"/><link rel="stylesheet" href="https://evil.example/x.css"/>
  <script>alert(1)</script></head><body><h1 class="ct">The Danish Kings</h1>
  <p class="first" onclick="steal()">The king had to <i>fend off</i> two invasions.</p>
  <ul><li><b>Leadership Loneliness.</b> Many CEOs feel alone in their roles.</li><li><p>Nested paragraph item.</p></li></ul>
  <img src="../Images/pic.png" alt="mapa"/><img src="http://evil.example/track.png"/>
  <a href="javascript:alert(1)">x</a><a href="ch2.xhtml">siguiente</a><iframe src="https://evil.example"></iframe></body></html>"""
CH2 = '<html><body><h2>Chapter Two</h2><p style="background:url(https://evil.example/a.png)">More text.</p></body></html>'
CSS = ("@import url(https://evil.example/a.css); .ct{color:#800;background:url('../Images/pic.png')} "
       "p{x:expression(alert(1))} .b{background:url(http://evil.example/b.png)}")


def epub_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf", OPF)
        z.writestr("OEBPS/Text/ch1.xhtml", CH1)
        z.writestr("OEBPS/Text/ch2.xhtml", CH2)
        z.writestr("OEBPS/Styles/book.css", CSS)
        z.writestr("OEBPS/Images/pic.png", PNG)
        z.writestr("OEBPS/evil.js", "alert(1)")
        z.writestr("OEBPS/secret.txt", "no")
    return buf.getvalue()


def upload(c):
    return c.post("/api/book/upload", files={"file": ("prueba.epub", epub_bytes(), "application/epub+zip")}).json()


def test_epub_se_muestra_con_su_formato_y_limpio(make_client):  # noqa: F811
    c = make_client([AIMessage(content="ok")])
    book = upload(c)
    ep = book["epub"]
    assert book["title"] == "Libro de Prueba"
    assert [ch["title"] for ch in ep["chapters"]] == ["The Danish Kings", "Chapter Two"]
    assert any("fend off" in p for p in book["paragraphs"])          # el índice que usa el agente sigue igual
    # el índice también lee listas (antes solo <p> y h1-h3: el agente no encontraba el texto de un <li>), sin duplicar
    assert "Leadership Loneliness. Many CEOs feel alone in their roles." in book["paragraphs"]
    assert book["paragraphs"].count("Nested paragraph item.") == 1

    r = c.get(ep["chapters"][0]["href"])
    html = r.text
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "script-src" not in csp and "frame-ancestors 'self'" in csp
    assert 'class="first"' in html and "<i>fend off</i>" in html and 'href="../Styles/book.css"' in html
    assert 'src="../Images/pic.png"' in html and 'href="ch2.xhtml"' in html
    for bad in ("<script", "onclick", "javascript:", "evil.example", "<iframe"):
        assert bad not in html, bad

    css = c.get(f"/epub/{ep['id']}/OEBPS/Styles/book.css").text
    assert "color:#800" in css and "url('../Images/pic.png')" in css
    assert "evil.example" not in css and "expression" not in css and "@import" not in css
    assert "evil.example" not in c.get(ep["chapters"][1]["href"]).text

    img = c.get(f"/epub/{ep['id']}/OEBPS/Images/pic.png")
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"


@pytest.mark.parametrize("path", ["OEBPS/evil.js", "OEBPS/secret.txt", "OEBPS/../../etc/passwd", "../x", "OEBPS/nope.xhtml"])
def test_epub_solo_sirve_archivos_permitidos(make_client, path):  # noqa: F811
    c = make_client([AIMessage(content="ok")])
    ep = upload(c)["epub"]
    assert c.get(f"/epub/{ep['id']}/{path}").status_code == 404
    other = ep["chapters"][0]["href"].replace(ep["id"], "000000000000")
    assert c.get(other).status_code == 404                            # otro id de libro: nada


def test_al_cargar_otro_libro_se_deja_de_servir_el_epub(make_client):  # noqa: F811
    c = make_client([AIMessage(content="ok")])
    ep = upload(c)["epub"]
    assert c.post("/api/book/sample").json()["epub"] is None
    assert c.get(ep["chapters"][0]["href"]).status_code == 404


def test_la_pagina_principal_permite_el_iframe_propio():  # la CSP de la página deja enmarcar solo lo propio
    from readbetter.web.app import CSP, EPUB_CSP

    assert "frame-src 'self'" in CSP and "frame-ancestors 'none'" in CSP and "script-src" not in EPUB_CSP
