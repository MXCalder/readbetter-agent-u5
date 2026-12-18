"""Registro de auditoría: logs/audit.jsonl, una línea JSON por evento.

Campos: ts (ISO 8601), thread_id, evento, herramienta, destino, estado, duracion_ms y, como mucho, huellas de los datos
(longitud y SHA-256 truncado a 12 caracteres). NUNCA se escribe texto del libro, preguntas, respuestas ni datos
personales: solo cuánto medían y una huella para correlacionar eventos sin poder leerlos.

Eventos: guard_in, model_call, model_error, tool_call, tool_result, approval, external_call.
Destinos: local, groq, gtts, zapier, langsmith (y gemini si se elige ese proveedor).   Estados: ok, error, blocked.
La ruta se cambia con AUDIT_LOG (las pruebas la apuntan a una carpeta temporal); AUDIT_LOG=off lo apaga.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "logs" / "audit.jsonl"
EVENTS = {"guard_in", "model_call", "model_error", "tool_call", "tool_result", "approval", "external_call"}
DESTINOS = {"local", "groq", "gemini", "gtts", "zapier", "langsmith"}   # gemini: proveedor alternativo
ESTADOS = {"ok", "error", "blocked"}
_LOCK = threading.Lock()


def log_path() -> Path | None:
    v = os.getenv("AUDIT_LOG", "").strip()
    if v.lower() == "off":
        return None
    return Path(v) if v else DEFAULT_PATH


def fingerprint(text: str | None) -> dict:
    """Longitud y SHA-256 truncado: permite saber que dos eventos hablan del mismo texto sin guardarlo."""
    t = text or ""
    return {"len": len(t), "sha256": hashlib.sha256(t.encode("utf-8")).hexdigest()[:12]}


def audit(evento: str, *, thread_id: str | None = None, herramienta: str | None = None, destino: str = "local",
          estado: str = "ok", duracion_ms: float | None = None, **huellas: dict) -> None:
    """Agrega un evento. `huellas` solo admite resultados de fingerprint() (p. ej. pregunta=fingerprint(q))."""
    assert evento in EVENTS and destino in DESTINOS and estado in ESTADOS, (evento, destino, estado)
    path = log_path()
    if path is None:
        return
    rec = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "thread_id": thread_id,
        "evento": evento,
        "herramienta": herramienta,
        "destino": destino,
        "estado": estado,
        "duracion_ms": None if duracion_ms is None else round(duracion_ms, 1),
    }
    for k, v in huellas.items():
        if isinstance(v, dict) and set(v) == {"len", "sha256"}:   # cualquier otra cosa se descarta: no hay texto libre
            rec[k] = v
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK, path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass  # el registro nunca debe tumbar la lectura


def tool_destino(name: str) -> str:
    """A dónde salen los datos de cada herramienta del agente."""
    if name == "pronunciar":
        return "gtts"
    if name == "guardar_vocabulario":
        from .mcp_tools import mcp_configured

        return "zapier" if mcp_configured() else "local"      # sin MCP se guarda en data/vocabulario.csv
    return "local"
