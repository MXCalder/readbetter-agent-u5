"""Cliente MCP (servidor en línea) para guardar vocabulario en una hoja de cálculo.

Las credenciales y la URL salen del .env. Si MCP_SERVER_URL está vacío no se usa MCP
(solo desarrollo): el vocabulario se guarda en data/vocabulario.csv.
"""
from __future__ import annotations

import asyncio
import csv
import json
import logging
import os
from pathlib import Path

LOCAL_CSV = Path(__file__).resolve().parents[2] / "data" / "vocabulario.csv"
_tools_cache: dict | None = None
log = logging.getLogger("readbetter.mcp")


def mcp_configured() -> bool:
    return bool(os.getenv("MCP_SERVER_URL", "").strip() and os.getenv("MCP_SAVE_TOOL", "").strip())


def _connection() -> dict:
    conn = {"transport": "streamable_http", "url": os.environ["MCP_SERVER_URL"].strip()}
    header = os.getenv("MCP_AUTH_HEADER", "").strip()
    if header:
        conn["headers"] = {"Authorization": header}
    return conn


async def _get_tools() -> dict:
    global _tools_cache
    if _tools_cache is None:
        from langchain_mcp_adapters.client import MultiServerMCPClient

        client = MultiServerMCPClient({"vocab": _connection()})
        _tools_cache = {t.name: t for t in await client.get_tools()}
    return _tools_cache


def _build_args(word: str, meaning_es: str, example: str) -> dict:
    template = os.getenv("MCP_SAVE_ARGS", '{"word":"{word}","meaning_es":"{meaning_es}","example":"{example}"}')
    data = json.loads(template)
    values = {"word": word, "meaning_es": meaning_es, "example": example}

    def fill(v):  # recursivo: servidores como Zapier anidan los argumentos (params → dynamic_properties)
        if isinstance(v, str):
            for k, val in values.items():
                v = v.replace("{" + k + "}", val)
            return v
        if isinstance(v, dict):
            return {k: fill(x) for k, x in v.items()}
        if isinstance(v, list):
            return [fill(x) for x in v]
        return v

    return fill(data)


async def save_vocabulary(word: str, meaning_es: str, example: str, retries: int = 2) -> str:
    """Guarda una fila. Devuelve un mensaje; lanza RuntimeError si el servicio falla tras los reintentos."""
    if not mcp_configured():
        LOCAL_CSV.parent.mkdir(parents=True, exist_ok=True)
        new = not LOCAL_CSV.exists()
        with LOCAL_CSV.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["word", "meaning_es", "example"])
            w.writerow([word, meaning_es, example])
        return f"Guardado localmente en {LOCAL_CSV.name} (MCP no configurado)."

    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            tools = await asyncio.wait_for(_get_tools(), timeout=20)
            name = os.environ["MCP_SAVE_TOOL"].strip()
            if name not in tools:
                raise RuntimeError(f"El servidor MCP no expone la herramienta {name!r}. Disponibles: {sorted(tools)}")
            result = await asyncio.wait_for(tools[name].ainvoke(_build_args(word, meaning_es, example)), timeout=30)
            text = str(result)
            # Algunos servidores devuelven el error como texto en vez de marcar isError: no lo damos por guardado.
            if '"error' in text.lower() or "error:" in text.lower():
                raise RuntimeError(f"El servidor MCP respondió con un error: {text[:200]}")
            return f"Guardado en la hoja vía MCP: {text[:200]}"
        except Exception as exc:  # servicio externo: no lo controlamos
            last = exc
            if attempt < retries:  # solo informa el reintento (la interfaz gráfica lo muestra en la actividad)
                log.info("MCP: intento %d de %d falló (%s); reintentando", attempt + 1, retries + 1, type(exc).__name__)
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"No se pudo guardar tras {retries + 1} intentos: {type(last).__name__}: {last}")
