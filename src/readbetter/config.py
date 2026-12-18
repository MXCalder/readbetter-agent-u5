"""Configuración y fábrica del modelo. Las llaves se leen SOLO del entorno (.env); proveedor y modelo, de
MODEL_PROVIDER/GROQ_MODEL… o, si no están, de policy.yaml (adjustable)."""
import os
from dotenv import load_dotenv

load_dotenv()

from .policy import adjustable, apply_env_defaults  # noqa: E402  (después de .env: el entorno gana)

apply_env_defaults()


def guardrails_enabled() -> bool:
    return os.getenv("GUARDRAILS", "on").strip().lower() != "off"


def get_model():
    """Devuelve un chat model con cuota gratuita. El proveedor se elige con MODEL_PROVIDER."""
    provider = str(adjustable("proveedor")).strip().lower()
    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=adjustable("modelo_gemini"),
            google_api_key=_require("GEMINI_API_KEY"),
            temperature=0.2,
            max_retries=6,
        )
    if provider == "groq":
        from langchain_groq import ChatGroq

        return ChatGroq(
            model=adjustable("modelo_groq"),
            api_key=_require("GROQ_API_KEY"),
            temperature=0.2,
            max_retries=6,  # plan gratuito: 8K tokens/min; reintenta tras un 429 respetando la espera que indica Groq
        )
    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=adjustable("modelo_ollama"),
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            temperature=0.2,
        )
    raise ValueError(f"MODEL_PROVIDER desconocido: {provider!r} (usa gemini, groq u ollama)")


def _require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Falta {name}. Copia .env.example a .env y complétalo.")
    return value
