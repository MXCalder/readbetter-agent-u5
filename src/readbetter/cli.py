"""CLI: python -m readbetter.cli --book data/sample_history.txt"""
from __future__ import annotations

import argparse
import asyncio
import re
import textwrap
import uuid
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.store.sqlite.aio import AsyncSqliteStore
from langgraph.types import Command

from .book import BookIndex, get_book, set_book
from .config import get_model, guardrails_enabled
from .graph import build_graph

DB = str(Path(__file__).resolve().parents[2] / "readbetter.sqlite")

LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")
KIND_ES = {"word": "palabra", "phrase": "frase", "sentence": "oración", "paragraph": "párrafo"}

HELP = """Cómo se usa:
  1. Lee el libro aquí mismo:      /leer   (o /buscar <palabra>)
  2. Selecciona texto del libro:   /sel fled
  3. Pregunta sobre esa selección: ¿qué significa aquí?

Comandos para leer:
  /leer            muestra el siguiente párrafo del libro (numerado)
  /leer <n>        muestra el párrafo n             /leer 3
  /buscar <texto>  en qué párrafos aparece          /buscar fled

Comandos:
  /sel <texto>     selecciona una palabra, frase, oración o párrafo, copiado tal cual del libro
                     /sel nuanced
                     /sel buy off
                     /sel Æthelred fled to Normandy, and it was only after Swein's sudden death
  /sel             muestra la selección actual
  /ejemplos        preguntas sugeridas para tu selección
  /nivel <A1..C2>  guarda tu nivel de inglés; el agente adapta sus explicaciones (A1 muy básico … C2 matices)
                     /nivel B1
  /nivel           muestra tu nivel guardado
  /vocab           tu vocabulario guardado
  /ayuda           esta ayuda (también /help o ?)
  /salir           termina (también Ctrl-C)

Cualquier otro texto es tu pregunta. Recomendaciones:
  · Una selección a la vez: «esto», «esta palabra» y «esta oración» se refieren siempre a la última /sel.
  · Pide una sola cosa para respuestas cortas («solo la traducción», «solo el tiempo verbal»).
  · Para guardar una palabra: «guárdala en mi vocabulario»; se te pedirá aprobarlo (s/n) antes de guardar.
  · Para escucharla: «pronúnciala» o «pronúnciala despacio».
  · Retoma una conversación con --thread <id> (el id aparece al iniciar)."""

QUICK = HELP.split("\n\n")[0] + "\n\nEscribe /ayuda para ver todos los comandos, ejemplos y recomendaciones."

# preguntas sugeridas según lo seleccionado
EXAMPLES = {
    "": ["¿De qué trata este libro?", "¿Quién era Æthelred según el libro?"],
    "word": ["¿Qué significa aquí?", "¿En qué tiempo verbal está y cuál es su forma base?",
             "Dame 3 ejemplos en otros contextos con su traducción", "¿Con qué otras palabras se puede decir?",
             "Guárdala en mi vocabulario", "Pronúnciala despacio"],
    "phrase": ["¿Es un phrasal verb? ¿Qué significa aquí?", "Dame 3 ejemplos en otros contextos con su traducción",
               "¿Qué otras formas hay de decirlo?", "Guárdala en mi vocabulario"],
    "sentence": ["Tradúcela de forma natural", "Desglosa la estructura: sujeto, verbo y complementos",
                 "¿Qué tiempos verbales hay y por qué los usa el autor?", "¿Qué quiere decir el autor aquí?"],
    "paragraph": ["Resúmelo en 3 líneas", "¿Cuál es la idea principal del autor?",
                  "¿Qué conectores usa y para qué?", "¿Qué palabras difíciles hay?"],
}


def examples_text(kind: str, selection: str) -> str:
    head = (f"Preguntas sugeridas para tu {KIND_ES[kind]} «{_short(selection)}»:" if kind
            else "Aún no hay selección (usa /sel <texto>). Puedes preguntar sobre el libro en general:")
    return head + "\n" + "\n".join("  · " + q for q in EXAMPLES[kind])


def _short(text: str, n: int = 60) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


WIDTH = 100


def read_text(book, n: int) -> str:
    """El párrafo n (contando desde 1), con su número y ajustado al ancho de la terminal."""
    total = len(book.chunks)
    if not 1 <= n <= total:
        return f"[no hay párrafo {n}: el libro tiene {total} (del 1 al {total})]"
    body = textwrap.fill(book.chunks[n - 1].text, WIDTH, initial_indent="  ", subsequent_indent="  ")
    tail = "  (fin del libro)" if n == total else "  (/leer para el siguiente)"
    return f"── Párrafo {n} de {total} ──\n{body}\n{tail}"


def search_text(book, query: str, limit: int = 10) -> str:
    """Párrafos donde aparece el texto (sin distinguir mayúsculas), con un fragmento y la coincidencia entre [ ]."""
    q = " ".join(query.split())
    if not q:
        return "[escribe qué buscar, p. ej. /buscar fled]"
    core = re.escape(q).replace(r"\ ", r"\s+")
    pat = re.compile((r"\b" if q[0].isalnum() else "") + core + (r"\b" if q[-1].isalnum() else ""), re.I)  # palabras completas
    hits = []
    for c in book.chunks:
        ms = list(pat.finditer(c.text))
        if ms:
            m = ms[0]
            a, b = max(0, m.start() - 50), min(len(c.text), m.end() + 50)
            if a:                                   # el fragmento empieza y termina en palabras completas
                a = c.text.find(" ", a, m.start()) + 1 or a
            if b < len(c.text):
                b = c.text.rfind(" ", m.end(), b) if c.text.rfind(" ", m.end(), b) > 0 else b
            frag = ("…" if a else "") + c.text[a:m.start()] + "[" + m.group(0) + "]" + c.text[m.end():b] + ("…" if b < len(c.text) else "")
            hits.append(f"  párrafo {c.idx + 1}" + (f" ({len(ms)} veces)" if len(ms) > 1 else "") + ": " + " ".join(frag.split()))
    if not hits:
        return f"[«{q}» no aparece en el libro]"
    more = f"\n  … y {len(hits) - limit} párrafos más" if len(hits) > limit else ""
    return (f"«{q}» aparece en {len(hits)} párrafo(s):\n" + "\n".join(hits[:limit]) + more
            + f"\n  Lee uno con /leer <n> y selecciona con /sel {q}")


def in_book(selection: str, book) -> bool:
    """¿Aparece la selección en el libro? (sin distinguir mayúsculas ni espacios)"""
    norm = lambda t: " ".join(t.lower().split())  # noqa: E731
    sel = norm(selection)
    return any(sel in norm(c.text) for c in book.chunks)


def classify(text: str) -> str:
    n = len(text.split())
    if n == 1:
        return "word"
    if n <= 4:
        return "phrase"
    return "sentence" if n <= 45 and "\n" not in text else "paragraph"


def last_ai_text(messages) -> str:
    for m in reversed(messages):
        if isinstance(m, AIMessage) and not m.tool_calls:
            c = m.content
            return c if isinstance(c, str) else " ".join(p.get("text", "") for p in c if isinstance(p, dict))
    return ""


async def amain(args) -> None:
    set_book(BookIndex.from_file(args.book))
    config = {
        "configurable": {"thread_id": args.thread, "user_id": args.user},
        "tags": ["readbetter", f"guardrails:{'on' if guardrails_enabled() else 'off'}"],
        "metadata": {"book": Path(args.book).stem, "user_id": args.user},
        "recursion_limit": 25,
    }
    async with AsyncSqliteSaver.from_conn_string(DB) as cp, AsyncSqliteStore.from_conn_string(DB) as store:
        await store.setup()
        graph = build_graph(get_model(), checkpointer=cp, store=store)
        print(f"ReadBetter · libro: {Path(args.book).stem} · hilo: {args.thread}\n{QUICK}\n")
        selection, kind, pos = "", "", 0          # pos: último párrafo leído
        while True:
            line = (await asyncio.to_thread(input, "tú> ")).strip()
            if not line:
                continue
            cmd, _, arg = line.partition(" ")
            cmd, arg = cmd.lower(), arg.strip()
            if cmd in ("/salir", "/exit", "/quit"):
                break
            if cmd in ("/ayuda", "/help", "?"):
                print(HELP + "\n")
                continue
            if cmd == "/leer":
                book = get_book()
                if arg and not arg.isdigit():
                    print("[usa /leer para el siguiente párrafo o /leer <número>, p. ej. /leer 3]\n")
                    continue
                n = int(arg) if arg else pos + 1
                print(read_text(book, n) + "\n")
                if 1 <= n <= len(book.chunks):
                    pos = n
                continue
            if cmd == "/buscar":
                print(search_text(get_book(), arg) + "\n")
                continue
            if cmd == "/ejemplos":
                print(examples_text(kind, selection) + "\n")
                continue
            if cmd == "/sel":
                if not arg:
                    print(f"[selección actual: {KIND_ES[kind]} «{_short(selection)}»]" if selection
                          else "[no hay selección: escribe /sel seguido del texto, p. ej. /sel fled]")
                    continue
                selection, kind = arg, classify(arg)
                print(f"[selección guardada: {KIND_ES[kind]} «{_short(selection)}»]")
                if not in_book(selection, get_book()):
                    print("  aviso: no la encuentro tal cual en el libro; revisa que esté bien copiada"
                          " (igual puedes preguntar).")
                print("  ahora pregunta, p. ej.: " + " · ".join(EXAMPLES[kind][:2]) + "   (más ideas: /ejemplos)\n")
                continue
            if cmd == "/nivel":
                if not arg:
                    prof = await store.aget(("reader", args.user), "profile")
                    lvl = prof.value.get("level") if prof else None
                    print(f"[tu nivel: {lvl or 'no indicado'}] cámbialo con /nivel <{'|'.join(LEVELS)}>")
                    continue
                if arg.upper() not in LEVELS:
                    print(f"[nivel no válido: «{arg}». Usa uno de: {', '.join(LEVELS)}; p. ej. /nivel B1]")
                    continue
                await store.aput(("reader", args.user), "profile", {"level": arg.upper()})
                print(f"[nivel guardado: {arg.upper()}; el agente adaptará sus explicaciones]")
                continue
            if cmd == "/vocab":
                items = await store.asearch(("vocab", args.user), limit=100)
                print("\n".join(f"- {i.key}: {i.value.get('meaning_es', '')}" for i in items)
                      or "(vacío) Para guardar: /sel <palabra> y luego «guárdala en mi vocabulario».")
                continue
            if line.startswith("/"):
                print(f"[comando desconocido: {cmd}. Escribe /ayuda para ver los comandos]")
                continue
            if not selection:
                print("[sin selección: la pregunta va sobre el libro en general; para una palabra u oración usa /sel]")
            payload = {"messages": [HumanMessage(content=line)], "selection": selection, "selection_kind": kind}
            try:
                result = await graph.ainvoke(payload, config)
                while result.get("__interrupt__"):
                    req = result["__interrupt__"][0].value
                    print("\n[APROBACIÓN]", req["pregunta"])
                    for a in req["acciones"]:
                        print("   ", a["herramienta"], a["argumentos"])
                    ok = (await asyncio.to_thread(input, "¿Aprobar? (s/n) ")).strip().lower().startswith("s")
                    result = await graph.ainvoke(Command(resume=ok), config)
            except Exception as exc:   # el CLI no se cierra: avisa y sigue (sin red, el grafo ya responde con el análisis local)
                print(f"\n[error] No se pudo completar la pregunta ({type(exc).__name__}). Puedes seguir leyendo con"
                      " /leer y /buscar, o intentar de nuevo.\n")
                continue
            print("\nReadBetter>", last_ai_text(result["messages"]), "\n")


def main() -> None:
    p = argparse.ArgumentParser(
        description="ReadBetter · agente de lectura asistida",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="ejemplos:\n"
               "  python -m readbetter.cli --book data/sample_history.txt\n"
               "  python -m readbetter.cli --book mi_libro.epub --thread lectura1   # retomar después con el mismo --thread\n\n"
               "dentro: /sel <texto> para seleccionar, luego tu pregunta; /ayuda para ver todo.")
    p.add_argument("--book", required=True, help="ruta a un .txt, .epub o .pdf en inglés")
    p.add_argument("--thread", default=str(uuid.uuid4())[:8], help="id del hilo (reutilízalo para retomar la conversación)")
    p.add_argument("--user", default="reader", help="id del lector (memoria de largo plazo)")
    try:
        asyncio.run(amain(p.parse_args()))
    except (RuntimeError, ValueError, FileNotFoundError) as exc:  # configuración: mensaje claro, sin traza
        raise SystemExit(f"[error] {exc}") from None
    except (KeyboardInterrupt, EOFError):
        print("\nHasta luego.")


if __name__ == "__main__":
    main()
