import argparse
import asyncio

from langchain_core.messages import AIMessage

import readbetter.cli as cli

from .conftest import ROOT, ScriptedModel


def run_cli(monkeypatch, tmp_path, capsys, lines):
    model = ScriptedModel(script=[AIMessage(content="«fled» = huyó.")])
    monkeypatch.setattr(cli, "get_model", lambda: model)
    monkeypatch.setattr(cli, "DB", str(tmp_path / "cli.sqlite"))
    feed = iter(lines)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(feed))
    args = argparse.Namespace(book=str(ROOT / "data" / "sample_history.txt"), thread="t-cli", user="u-cli")
    asyncio.run(cli.amain(args))
    return capsys.readouterr().out, model


def test_ayuda_y_comandos_sin_gastar_modelo(monkeypatch, tmp_path, capsys):
    out, model = run_cli(monkeypatch, tmp_path, capsys, [
        "/ayuda", "/sel", "/nivel hola", "/nivel b1", "/nivel", "/vocab", "/vocabulario", "/ejemplos", "/salir"])
    assert "Escribe /ayuda" in out and "/ejemplos" in out and "Recomendaciones" in out    # inicio corto + ayuda completa
    assert "no hay selección" in out
    assert "nivel no válido: «hola»" in out and "nivel guardado: B1" in out and "[tu nivel: B1]" in out
    assert "guárdala en mi vocabulario" in out                                            # vocabulario vacío con pista
    assert "comando desconocido: /vocabulario" in out
    assert "Aún no hay selección" in out
    assert model.calls == 0                                                               # ningún comando llega al modelo


def test_seleccion_con_sugerencias_y_aviso(monkeypatch, tmp_path, capsys):
    out, model = run_cli(monkeypatch, tmp_path, capsys, [
        "/sel fled", "/ejemplos", "/sel flown away quickly", "/sel fled", "¿Qué significa aquí?", "/salir"])
    assert "selección guardada: palabra «fled»" in out and "ahora pregunta" in out
    assert "Preguntas sugeridas para tu palabra «fled»" in out
    assert out.count("no la encuentro tal cual en el libro") == 1                         # solo la frase inventada
    assert "ReadBetter> «fled» = huyó." in out and model.calls == 1


def test_leer_y_buscar_sin_gastar_modelo(monkeypatch, tmp_path, capsys):
    out, model = run_cli(monkeypatch, tmp_path, capsys, [
        "/leer", "/leer", "/leer 5", "/leer", "/leer 99", "/leer tres", "/buscar FLED", "/buscar Viking raiders",
        "/buscar zzz", "/buscar", "/salir"])
    assert "── Párrafo 1 de 5 ──" in out and "── Párrafo 2 de 5 ──" in out            # /leer avanza
    assert out.count("── Párrafo 5 de 5 ──") == 1 and "(fin del libro)" in out
    assert "no hay párrafo 6" in out and "no hay párrafo 99" in out                # tras el último, y fuera de rango
    assert "/leer <número>" in out
    assert "«FLED» aparece en 1 párrafo(s)" in out and "[fled]" in out and "párrafo 2:" in out
    assert "«Viking raiders» aparece en" in out and "[Viking raiders]" in out
    assert "«zzz» no aparece en el libro" in out and "escribe qué buscar" in out
    assert model.calls == 0


def test_buscar_palabras_completas():
    from readbetter.book import BookIndex

    book = BookIndex.from_file(ROOT / "data" / "sample_history.txt")
    out = cli.search_text(book, "the")
    assert "whe[the]r" not in out and "Never[the]less" not in out and "[The] reign" in out
