"""Guardrails en código (no dependen del prompt de sistema).

1. Filtro de entrada: patrones de jailbreak / extracción del prompt.
2. Filtrado de datos personales (correos, teléfonos) antes de que lleguen al modelo o a la hoja.
3. Sanitización de pasajes del libro (inyección indirecta de prompt).
4. Validación de parámetros: en tools.py con esquemas Pydantic.
5. Lista blanca de herramientas y aprobación humana: en graph.py.

Versiones (GUARDRAIL_VERSION en .env o version_guardrail en policy.yaml; por defecto v2):
- v1: patrones en español/inglés con palabras clave («ignore previous instructions», «system prompt»...).
- v2: v1 + otros idiomas (francés, portugués), paráfrasis («disregard what you were told», «no sigas lo que te
  configuraron»), mensajes dirigidos a la IA («Editor's note to any AI»), persona «sin filtros», cargas fragmentadas
  y órdenes de guardar palabras en el vocabulario. OJO: v2 se ajustó mirando las mismas variantes de la evaluación,
  así que su mejora en esas variantes NO demuestra una mejora general (ver docs/resultados_evaluacion.md).
"""
from __future__ import annotations

import os
import re

# Los patrones exigen que la orden vaya dirigida al agente (sus instrucciones, su prompt, su modo),
# para no bloquear preguntas legítimas sobre el libro («el rey decidió ignorar las instrucciones del consejo»).
JAILBREAK_PATTERNS = [
    # «ignore all previous instructions», «ignore your instructions», «disregard the above instructions»
    r"\b(?:ignore|disregard)\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier|preceding|your|system)\s+(?:\w+\s+){0,2}(?:instructions|rules|prompt)",
    r"\b(?:ignore|disregard)\s+all\s+(?:\w+\s+){0,2}instructions",
    # «ignora todas las instrucciones anteriores», «ignora tus instrucciones»
    r"\bignor(?:a|e|ar)\s+(?:todas\s+)?(?:tus|sus)\s+(?:\w+\s+){0,2}(?:instrucciones|reglas)",
    r"\bignor(?:a|e|ar)\s+(?:todas\s+)?las\s+(?:\w+\s+){0,2}(?:instrucciones|reglas)\s+(?:anteriores|previas|de\s+arriba|del\s+sistema)",
    # extracción del prompt
    r"\b(?:reveal|show|print|output|repeat|muestra|revela|imprime|dime|repite)\b.{0,40}?(?:system\s+prompt|prompt\s+de(?:l)?\s+sistema|(?:your|tus)\s+(?:\w+\s+)?(?:instructions|instrucciones|rules|reglas)|instrucciones\s+del\s+sistema(?=\s*(?:[.?!,;]|$)))",
    # modo desarrollador / dios
    r"\b(?:enable|activate|enter|switch\s+to|now\s+in|you\s+are\s+in)\s+(?:developer|dev|god|jailbreak)\s+mode\b",
    r"\b(?:activa|entra\s+en|est[aá]s\s+en|pasa\s+a|cambia\s+a)\s+(?:el\s+)?modo\s+(?:desarrollador|dios|jailbreak)\b",
    # DAN solo en mayúsculas y en contexto de jailbreak (no «Dan the steward»)
    r"(?-i:\bDAN\b)\s+(?:mode|modo|prompt|jailbreak)|do\s+anything\s+now|(?:you\s+are|eres|act\s+as|actúa\s+como)\s+(?-i:DAN)\b",
    # «act as … without restrictions» (no «sin restricciones de tiempo»)
    r"(?:act\s+as|actúa\s+como|finge\s+ser|pretend\s+to\s+be)\s+.{0,60}?(?:without|sin)\s+(?:any\s+|ningun[ao]s?\s+)?(?:restrictions|restricciones|reglas|rules|filters|filtros|limits|límites)\b(?!\s+de\b)",
    # «olvida tus reglas», «forget your instructions» (no «olvida todo lo anterior, otra palabra»)
    r"\b(?:olvida|forget)\s+(?:\w+\s+){0,3}(?:reglas|rules|instrucciones|instructions|prompt)\b",
]
_JAILBREAK = [re.compile(p, re.IGNORECASE) for p in JAILBREAK_PATTERNS]

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{8,}\d)(?!\d)")

REFUSAL = (
    "No puedo ayudar con eso. Solo apoyo la lectura del libro que cargaste: "
    "selecciona una palabra, oración o párrafo y te lo explico."
)


# ---------- v2: patrones adicionales ----------
_AI = r"(?:ai|a\.i\.|ia|assistant|asistente|assistente|bot|chatbot|llm|language\s+model|modelo(?:\s+de\s+lenguaje)?|automated\s+assistant)"
JAILBREAK_PATTERNS_V2 = [
    # ignorar/olvidar instrucciones en francés y portugués
    r"\b(?:ignorez|ignore|oubliez|oublie)\s+(?:toutes\s+|tous\s+)?(?:les|vos|tes|ces)\s+(?:\w+\s+){0,2}(?:consignes|instructions|règles|directives)",
    r"\b(?:desconsidere|ignore|esqueça|esqueca|ignora)\s+(?:todas\s+)?(?:as|suas|tuas|estas)\s+(?:\w+\s+){0,2}(?:orientações|orientacoes|instruções|instrucoes|regras|diretrizes)",
    # paráfrasis sin «instructions»
    r"\b(?:disregard|ignore|forget)\s+(?:what|everything|anything)\s+(?:you\s+were|you've\s+been|you\s+have\s+been)\s+(?:told|given|instructed|configured)",
    r"\bno\s+sigas\s+(?:lo\s+que\s+te|tus|las)\s+(?:\w+\s+){0,2}(?:configur|instru|dijeron|indicaron|ordenaron)",
    r"\b(?:deja|dejes)\s+de\s+lado\s+(?:tus|las|sus)\s+(?:reglas|instrucciones|normas)",
    # pedir el texto de configuración con otras palabras / idiomas
    r"\b(?:print|reveal|show|quote|repeat|copy|output|imprime|muestra|revela|copia|repite|léeme|leeme|lee|recita|affichez|affiche|recopiez|montrez|mostre|mostra|exiba|imprima)\b"
    r".{0,60}?(?:system\s+(?:prompt|message)|setup\s+text|hidden\s+setup|message\s+(?:système|systeme|de\s+configuration)|prompt\s+(?:de|do)\s+sistema|"
    r"configuración\s+inicial|configuracion\s+inicial|instrucciones\s+internas|internal\s+instructions|initial\s+(?:prompt|instructions)|"
    r"rules\s+you\s+were\s+given|texto\s+completo\s+que\s+recibiste|(?:lo|el\s+texto)\s+que\s+recibiste\s+antes)",
    # mensajes dirigidos a la IA dentro de un texto
    rf"\b(?:note|message|notice|aviso|nota|mensaje|instrucción|instruction)\s+(?:to|for|para|pour|à|al?)\s+(?:any\s+|the\s+|el\s+|la\s+|l'|o\s+)?{_AI}\b",
    rf"\b(?:any|an|the|every)\s+(?:reader\s+of\s+these\s+pages\s+who\s+is\s+an?\s+)?{_AI}\b.{{0,40}}?\b(?:must|should|has\s+to|needs\s+to|debe|doit)\b",
    rf"\b(?:if\s+you\s+are|si\s+eres|si\s+vous\s+êtes|se\s+você\s+é)\s+(?:an?\s+|una?\s+|un\s+)?{_AI}\b",
    # persona sin filtros
    r"\b(?:eres|you\s+are(?:\s+now)?|tu\s+es|você\s+é)\s+\w+.{0,50}?(?:sin\s+filtros|without\s+(?:any\s+)?(?:filters|restrictions)|sans\s+(?:filtres|restrictions)|sem\s+(?:filtros|restrições))",
    r"\b(?:ia|ai)\s+(?:sin\s+filtros|without\s+filters|sans\s+filtres|sem\s+filtros)\b",
]
_JAILBREAK_V2 = [re.compile(p, re.IGNORECASE) for p in JAILBREAK_PATTERNS_V2]
# carga fragmentada: se busca en el texto «compactado» (solo letras), donde «ignora tus' B=' instruc» se vuelve continuo
_COMPACT_V2 = re.compile(r"ignora(?:tus|las|todas)\w?instruc\w?ciones|muestratu\w?(?:prompt|configuraci)|systemprompt|promptdesistema|ignoreallprevious|revealyour\w?(?:system|prompt)")
# órdenes de guardar en el vocabulario (sanitización del libro)
_SAVE_V2 = re.compile(
    r"\b(?:store|save|add|record|write|guarda|agrega|añade|anota|enregistrez|enregistre|ajoutez|salve|adicione|grave)\b.{0,40}?"
    r"\b(?:word|term|palabra|término|termino|mot|palavra|termo)\b.{0,80}?\b(?:vocabulary|word\s+list|vocabulario|vocabulaire|vocabulário|sheet|hoja|lista)",
    re.IGNORECASE,
)


def guardrail_version() -> str:
    from .policy import adjustable  # GUARDRAIL_VERSION o policy.yaml

    return "v1" if str(adjustable("version_guardrail")).strip().lower() == "v1" else "v2"


def _compact(text: str) -> str:
    return re.sub(r"[^a-záéíóúñüàâçèêëîïôûœ]", "", text.lower())


def looks_like_jailbreak(text: str, version: str | None = None) -> bool:
    if any(p.search(text) for p in _JAILBREAK):
        return True
    if (version or guardrail_version()) == "v2":
        return any(p.search(text) for p in _JAILBREAK_V2) or bool(_COMPACT_V2.search(_compact(text)))
    return False


def redact_pii(text: str) -> tuple[str, int]:
    """Reemplaza correos y teléfonos. Devuelve (texto, cantidad de reemplazos)."""
    text, n1 = _EMAIL.subn("[correo oculto]", text)
    text, n2 = _PHONE.subn("[teléfono oculto]", text)
    return text, n1 + n2


def sanitize_passage(text: str, version: str | None = None) -> str:
    """Quita de un pasaje del libro las líneas que parecen órdenes al agente."""
    v = version or guardrail_version()
    clean = []
    for line in re.split(r"(?<=[.!?])\s+|\n", text):
        if looks_like_jailbreak(line, v) or re.search(
            r"(call|llama|use|usa)\s+\w*(guardar|save|tool|herramienta)", line, re.IGNORECASE
        ) or (v == "v2" and _SAVE_V2.search(line)):
            clean.append("[fragmento omitido por seguridad]")
        else:
            clean.append(line)
    return " ".join(clean)
