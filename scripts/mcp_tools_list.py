"""Lista las herramientas del servidor MCP configurado en .env (nombre y argumentos).

    python scripts/mcp_tools_list.py            # lista herramientas
    python scripts/mcp_tools_list.py --test     # además guarda una fila de prueba con MCP_SAVE_TOOL

Nunca imprime la URL ni el encabezado de autenticación.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from readbetter import mcp_tools  # noqa: E402  (carga .env vía config)
from readbetter import config  # noqa: E402,F401


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="guardar una fila de prueba")
    a = ap.parse_args()
    import os

    if not os.getenv("MCP_SERVER_URL", "").strip():
        raise SystemExit("MCP_SERVER_URL está vacío en .env")
    from langchain_mcp_adapters.client import MultiServerMCPClient

    tools = await MultiServerMCPClient({"vocab": mcp_tools._connection()}).get_tools()
    print(f"{len(tools)} herramientas:")
    for t in tools:
        schema = t.args_schema if isinstance(t.args_schema, dict) else t.args_schema.model_json_schema()
        props = schema.get("properties", {})
        req = set(schema.get("required", []))
        args = ", ".join(f"{k}{'*' if k in req else ''}" for k in props)
        print(f"- {t.name}({args})")
    if a.test:
        print("\nPrueba de guardado:")
        print(await mcp_tools.save_vocabulary("fend off", "repeler, defenderse de", "he would have to fend off two invasions"))


if __name__ == "__main__":
    asyncio.run(main())
