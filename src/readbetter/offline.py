"""Sin red: cuando el modelo no responde (tras sus reintentos), ReadBetter sigue con lo que corre en el equipo.

La respuesta de respaldo lleva el aviso en español y el análisis local de la selección: estructura (analizar_estructura),
el pasaje del libro donde aparece (búsqueda BM25) y la conjugación por reglas. Nada de esto usa la red.
"""
from __future__ import annotations

OFFLINE_MSG = "Sin conexión con el modelo: puedes seguir leyendo y ver el análisis automático."


def is_connection_error(exc: BaseException) -> bool:
    """¿El fallo es de red (sin conexión, DNS, tiempo agotado) y no un error de la petición (413, 400…)?"""
    seen = 0
    e: BaseException | None = exc
    while e is not None and seen < 8:
        name = type(e).__name__
        if isinstance(e, (ConnectionError, TimeoutError)) or any(
            k in name for k in ("APIConnectionError", "APITimeoutError", "ConnectError", "ConnectTimeout",
                                "ReadTimeout", "TimeoutException", "NetworkError", "ServiceUnavailable")):
            return True
        if isinstance(e, OSError) and getattr(e, "errno", None) is not None:   # p. ej. DNS: nodename nor servname
            return True
        e, seen = e.__cause__ or e.__context__, seen + 1
    return False


def offline_answer(selection: str = "", kind: str = "") -> str:
    """Markdown en secciones (### …): la web las muestra como notas y la terminal como texto."""
    from .book import get_book
    from .conjugate import conjugation
    from .tools import analizar_estructura

    sel = (selection or "").strip()
    parts = [f"### Sin conexión con el modelo\n{OFFLINE_MSG} Vuelve a preguntar cuando regrese la conexión."]
    if not sel:
        parts.append("### Análisis automático\nSelecciona una palabra u oración para ver su análisis automático.")
        return "\n\n".join(parts)
    try:
        estructura = analizar_estructura.invoke({"text": sel[:1500]})
    except Exception:
        estructura = ""
    parts.append("### Análisis automático (estructura)\n" + (estructura or "Sin estructuras destacadas."))
    try:
        hits = get_book().search(sel, 1)
    except Exception:
        hits = []
    if hits:
        text = " ".join(hits[0].text.split())
        parts.append(f"### En el libro (párrafo {hits[0].idx + 1})\n" + (text[:420] + "…" if len(text) > 420 else text))
    try:
        v = conjugation(sel, hits[0].text if hits else "")
    except Exception:
        v = None
    if v:
        f, t = v["forms"], {x["es"]: x["lines"] for x in v["tenses"]}
        lines = [f"**{f['base']}** · {f['third']} · {f['past']} · {f['participle']} · {f['ing']} "
                 f"({'irregular' if f['irregular'] else 'regular'})"]
        for name in ("presente simple", "pasado simple", "presente perfecto"):
            lines.append(f"- {name}: " + "; ".join(f"{who} **{form}**" for who, form in t[name]))
        parts.append(f"### Conjugación ({f['base']})\n" + "\n".join(lines))
    return "\n\n".join(parts)
