"""Lee policy.yaml (raíz del proyecto; POLICY_FILE cambia la ruta).

Solo se leen los valores de `adjustable`. Prioridad: variable de entorno (o .env) > policy.yaml > valor por defecto.
La sección `blocked` no se lee: esas reglas están fijas en el código y tests/test_policy.py comprueba que coinciden.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

# clave en policy.yaml → (variable de entorno que gana, valor por defecto si no hay ninguna)
ADJUSTABLE = {
    "proveedor": ("MODEL_PROVIDER", "groq"),
    "modelo_groq": ("GROQ_MODEL", "openai/gpt-oss-120b"),
    "modelo_gemini": ("GEMINI_MODEL", "gemini-2.5-flash-lite"),
    "modelo_ollama": ("OLLAMA_MODEL", "llama3.1"),
    "nivel_lector": ("READER_LEVEL", None),
    "busqueda_k": ("SEARCH_K", 3),
    "version_guardrail": ("GUARDRAIL_VERSION", "v2"),
    "langsmith_tracing": ("LANGSMITH_TRACING", False),
}


def policy_path() -> Path:
    return Path(os.getenv("POLICY_FILE", "").strip() or ROOT / "policy.yaml")


@lru_cache(maxsize=4)
def _load(path: str) -> dict:
    p = Path(path)
    if not p.exists():          # sin archivo, los valores por defecto del código
        return {}
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def load_policy() -> dict:
    return _load(str(policy_path()))


def adjustable(key: str):
    env, default = ADJUSTABLE[key]
    v = os.getenv(env, "").strip()
    if v:
        return v
    value = (load_policy().get("adjustable") or {}).get(key)
    return default if value is None else value


def search_k() -> int:
    try:
        return min(5, max(1, int(adjustable("busqueda_k"))))
    except (TypeError, ValueError):
        return 3


def default_level() -> str | None:
    v = adjustable("nivel_lector")
    v = str(v).strip().upper() if v else ""
    return v if v in {"A1", "A2", "B1", "B2", "C1", "C2"} else None


def apply_env_defaults() -> None:
    """LANGSMITH_TRACING lo lee también la librería de LangSmith directamente del entorno: si no está en el entorno
    ni en .env, se pone el valor de policy.yaml para que la app y la librería vean lo mismo."""
    if not os.getenv("LANGSMITH_TRACING", "").strip():
        os.environ["LANGSMITH_TRACING"] = str(adjustable("langsmith_tracing")).lower()
