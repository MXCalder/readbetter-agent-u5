"""Filtro de lo que llega al navegador: llaves, tokens, correos y teléfonos nunca salen del servidor."""
from __future__ import annotations

import os
import re

from ..guardrails import redact_pii

# Formatos conocidos de llaves y tokens (Groq, LangSmith, OpenAI/Anthropic, Google, GitHub, Bearer, ?token=).
_KEY_PATTERNS = [
    re.compile(r"\bgsk_[A-Za-z0-9]{8,}"),
    re.compile(r"\blsv2_[A-Za-z0-9_]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)([?&](?:token|key|api_key|access_token)=)[^&\s\"']+"),
]
_SECRET_ENV = re.compile(r"(KEY|TOKEN|SECRET|AUTH|PASSWORD)", re.IGNORECASE)


def _secret_values() -> list[str]:
    """Valores de variables de entorno sensibles (se leen en cada llamada: .env puede cambiar)."""
    vals = []
    for name, value in os.environ.items():
        if _SECRET_ENV.search(name) and value and len(value.strip()) >= 8:
            vals.append(value.strip())
            if value.strip().lower().startswith("bearer "):
                vals.append(value.strip()[7:].strip())
    return sorted(set(vals), key=len, reverse=True)


def redact_secrets(text: str) -> str:
    for v in _secret_values():
        text = text.replace(v, "[llave oculta]")
    for p in _KEY_PATTERNS:
        text = p.sub(lambda m: (m.group(1) if m.lastindex else "") + "[llave oculta]", text)
    return text


def redact_all(text: str) -> str:
    """Llaves + correos + teléfonos (redact_pii de guardrails)."""
    text, _ = redact_pii(redact_secrets(text))
    return text
