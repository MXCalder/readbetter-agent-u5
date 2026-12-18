"""Interfaz gráfica local de ReadBetter (FastAPI + SSE).

No cambia el grafo ni las herramientas: usa build_graph() con el mismo checkpointer y store SQLite que la CLI.
Cada pregunta se transmite por Server-Sent Events con graph.astream(stream_mode=["updates", "messages"]).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.store.sqlite.aio import AsyncSqliteStore
from langgraph.types import Command
from pydantic import BaseModel, Field

from ..book import BookIndex, get_book, set_book
from ..cli import DB, classify, last_ai_text
from ..config import get_model, guardrails_enabled
from ..conjugate import conjugation
from ..graph import build_graph
from ..offline import OFFLINE_MSG
from ..tools import AUDIO_DIR, structure_spans
from ..tracing import trace_url as _trace_url
from .epub_view import EpubView
from .redact import redact_all, redact_secrets

ROOT = Path(__file__).resolve().parents[3]
SAMPLE = ROOT / "data" / "sample_history.txt"
STATIC = Path(__file__).resolve().parent / "static"
USER_ID = "reader"
MAX_UPLOAD = 10 * 1024 * 1024  # 10 MB
ALLOWED = {".txt": None, ".pdf": b"%PDF", ".epub": b"PK\x03\x04"}
LEVELS = {"A1", "A2", "B1", "B2", "C1", "C2"}
TRIM = 300
# Campos que no pasan por el filtro de teléfonos (son identificadores, no texto libre).
_ID_FIELDS = {"thread_id", "run_id", "trace_url", "audio_url", "type", "node", "ts"}
# Registros que se muestran como «reintentos» en la ventana de actividad.
_LOGGERS = ["groq._base_client", "google_genai", "readbetter"]

CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "media-src 'self'; img-src 'self' data:; connect-src 'self'; frame-src 'self'; frame-ancestors 'none'; base-uri 'none'"
)
# Archivos del EPUB (contenido no confiable): sin scripts, sin conexiones, solo dentro del iframe de esta página.
EPUB_CSP = (
    "default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
    "frame-ancestors 'self'; base-uri 'none'; form-action 'none'"
)
_CURRENT_EPUB: dict[str, EpubView | None] = {"view": None}


# ---------- modelos de entrada ----------
class AskIn(BaseModel):
    thread_id: str = Field(..., pattern=r"^[A-Za-z0-9_-]{1,64}$")
    selection: str = Field("", max_length=6000)
    question: str = Field(..., min_length=1, max_length=1600)


class ResumeIn(BaseModel):
    thread_id: str = Field(..., pattern=r"^[A-Za-z0-9_-]{1,64}$")
    approved: bool


class LevelIn(BaseModel):
    level: str


class ConjugateIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=200)
    context: str = Field("", max_length=20000)
    marked: bool = False


class AnnotateIn(BaseModel):
    texts: list[str] = Field(..., min_length=1, max_length=30)


# ---------- utilidades ----------
def _clean(value: Any, key: str = "") -> Any:
    """Aplica el filtro de llaves/PII a todo texto que va al navegador."""
    if isinstance(value, str):
        value = value.replace(str(Path.home()), "~")  # rutas locales sin el nombre de usuario
        return redact_secrets(value) if key in _ID_FIELDS else redact_all(value)
    if isinstance(value, dict):
        return {k: _clean(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v, key) for v in value]
    return value


def _sse(event: dict) -> str:
    return "data: " + json.dumps(_clean(event), ensure_ascii=False, default=str) + "\n\n"


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return " ".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content or [])


def _trim(s: str, n: int = TRIM) -> str:
    s = s.strip()
    return s if len(s) <= n else s[:n] + f"… (+{len(s) - n} caracteres)"


def _book_payload() -> dict:
    b = get_book()
    ev = _CURRENT_EPUB["view"]
    return {"title": (ev.title if ev and ev.title else b.title), "paragraphs": [c.text for c in b.chunks],
            "epub": ev.payload() if ev else None}


def _events_from_update(node: str, update: Any) -> list[dict]:
    """Traduce una actualización de nodo (stream_mode='updates') a eventos legibles."""
    evs: list[dict] = []
    upd = update if isinstance(update, dict) else {}
    msgs = upd.get("messages", []) or []
    if node == "guard_in":
        detail = "BLOQUEADO por guardrail de entrada" if upd.get("blocked") else "entrada permitida"
        if guardrails_enabled() and msgs and isinstance(msgs[0], HumanMessage):
            detail += " (datos personales ocultos)"
        evs.append({"type": "node", "node": node, "detail": detail})
    elif node == "agent":
        calls = [c for m in msgs if isinstance(m, AIMessage) for c in (m.tool_calls or [])]
        evs.append({"type": "node", "node": node, "detail": f"paso {upd.get('steps', '?')}: "
                    + (f"decide llamar {len(calls)} herramienta(s)" if calls else "responde al lector")})
        for c in calls:
            evs.append({"type": "tool_call", "node": node, "name": c["name"], "args": c.get("args", {})})
    elif node == "approval":
        ok = bool(upd.get("approved"))
        evs.append({"type": "approval", "node": node, "approved": ok,
                    "detail": "el lector APROBÓ la acción" if ok else "el lector RECHAZÓ la acción"})
    elif node in ("tools", "rejected", "stop"):
        evs.append({"type": "node", "node": node, "detail": {"tools": "ejecuta herramientas",
                    "rejected": "acción rechazada: no se ejecuta", "stop": "límite de pasos alcanzado"}[node]})
        for m in msgs:
            if isinstance(m, ToolMessage):
                content = _text(m.content)
                is_err = m.status == "error" or content.startswith(("ERROR", "Error"))
                evs.append({"type": "tool_error" if is_err else "tool_result", "node": node,
                            "name": m.name, "result": _trim(content)})
    elif node == "remember":
        evs.append({"type": "node", "node": node, "detail": "sin cambios en la memoria de largo plazo"})
    else:
        evs.append({"type": "node", "node": node, "detail": ""})
    return evs


def _turn_tool_messages(messages: list) -> list[ToolMessage]:
    """ToolMessages del turno actual (después del último mensaje del lector)."""
    last_h = max((i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), default=-1)
    return [m for m in messages[last_h + 1 :] if isinstance(m, ToolMessage)]


class _QueueHandler(logging.Handler):
    """Envía a la ventana de actividad los avisos de reintento (modelo y MCP)."""

    def __init__(self, loop: asyncio.AbstractEventLoop, queue: asyncio.Queue):
        super().__init__(logging.INFO)
        self.loop, self.queue = loop, queue

    def emit(self, record: logging.LogRecord) -> None:
        msg = record.getMessage()
        if record.name.startswith("groq") and "retry" not in msg.lower():
            return
        ev = {"type": "retry", "source": record.name, "detail": _trim(msg, 200)}
        self.loop.call_soon_threadsafe(self.queue.put_nowait, ("log", ev))


# ---------- aplicación ----------
def create_app(model=None, db_path: str | None = None) -> FastAPI:
    res: dict[str, Any] = {}
    _CURRENT_EPUB["view"] = None
    upload_dir = Path(tempfile.mkdtemp(prefix="readbetter-"))
    run_lock = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            get_book()
        except RuntimeError:
            set_book(BookIndex.from_file(SAMPLE))
        async with AsyncSqliteSaver.from_conn_string(db_path or DB) as cp, \
                AsyncSqliteStore.from_conn_string(db_path or DB) as store:
            await store.setup()
            res["store"] = store
            res["graph"] = build_graph(model or get_model(), checkpointer=cp, store=store)
            yield

    app = FastAPI(title="ReadBetter", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def security_headers(request, call_next):
        resp = await call_next(request)
        resp.headers["Content-Security-Policy"] = EPUB_CSP if request.url.path.startswith("/epub/") else CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        return resp

    async def stream_run(inp: Any, thread_id: str, kind: str = "") -> AsyncIterator[str]:
        graph = res["graph"]
        run_id = str(uuid.uuid4())
        config = {
            "configurable": {"thread_id": thread_id, "user_id": USER_ID},
            "tags": ["readbetter", "ui:web", f"guardrails:{'on' if guardrails_enabled() else 'off'}"],
            "metadata": {"book": get_book().title, "user_id": USER_ID, "ui": "web"},
            "recursion_limit": 25,
            "run_id": run_id,
        }
        yield _sse({"type": "start", "thread_id": thread_id, "run_id": run_id,
                    "detail": ("reanuda tras la aprobación" if isinstance(inp, Command) else
                               f"nueva pregunta · selección: {kind or 'ninguna'}"),
                    "guardrails": guardrails_enabled()})
        queue: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()
        handler = _QueueHandler(loop, queue)
        loggers = [logging.getLogger(n) for n in _LOGGERS]
        old_levels = [lg.level for lg in loggers]
        for lg in loggers:
            lg.addHandler(handler)
            lg.setLevel(logging.INFO)

        async def produce():
            try:
                async for mode, chunk in graph.astream(inp, config, stream_mode=["updates", "messages"]):
                    await queue.put((mode, chunk))
            except Exception as exc:  # el error se muestra en la ventana de actividad, no tumba el servidor
                await queue.put(("error", exc))
            finally:
                await queue.put(("end", None))

        saved = False
        failed = False
        async with run_lock:
            task = asyncio.create_task(produce())
            try:
                while True:
                    mode, chunk = await queue.get()
                    if mode == "end":
                        break
                    if mode == "log":
                        yield _sse(chunk)
                    elif mode == "error":
                        failed = True
                        yield _sse({"type": "error", "detail": f"{type(chunk).__name__}: {_trim(str(chunk), 400)}"})
                    elif mode == "messages":
                        msg, meta = chunk
                        if meta.get("langgraph_node") == "agent" and not getattr(msg, "tool_call_chunks", None):
                            t = _text(msg.content)
                            if t:
                                yield _sse({"type": "token", "text": t})
                    elif mode == "updates":
                        for node, upd in chunk.items():
                            if node == "__interrupt__":
                                value = upd[0].value if upd else {}
                                yield _sse({"type": "interrupt", "node": "approval", "value": value,
                                            "detail": "grafo en pausa: espera la aprobación del lector"})
                            else:
                                for ev in _events_from_update(node, upd):
                                    if ev["type"] == "tool_result" and ev["name"] == "guardar_vocabulario":
                                        saved = True
                                    if node == "remember" and saved:
                                        ev["detail"] = "guarda la palabra en la memoria de largo plazo (store)"
                                        saved = False
                                    yield _sse(ev)
                await task
                state = await graph.aget_state(config)
                pending = any(t.interrupts for t in state.tasks)  # solo una pausa real de aprobación, no un error
                if not pending:
                    msgs = state.values.get("messages", [])
                    for tm in _turn_tool_messages(msgs):
                        content = _text(tm.content)
                        if tm.name == "pronunciar" and content.startswith("Audio generado:"):
                            name = Path(content.split(":", 1)[1].strip()).name
                            yield _sse({"type": "audio", "audio_url": f"/audio/{name}"})
                        elif tm.name == "analizar_estructura":
                            yield _sse({"type": "analysis", "text": content})
                    # Solo la respuesta de ESTA pregunta: si el modelo falló, el último texto del hilo es de una
                    # pregunta anterior y mostrarlo confundiría al lector.
                    last_human = max((i for i, m in enumerate(msgs) if isinstance(m, HumanMessage)), default=-1)
                    turn = msgs[last_human + 1:]
                    if any(isinstance(m, AIMessage) and (m.response_metadata or {}).get("offline") for m in turn):
                        # sin red: el grafo respondió con el análisis local; se avisa aparte para la barra de estado
                        yield _sse({"type": "offline", "detail": OFFLINE_MSG})
                    if not failed:
                        yield _sse({"type": "answer", "text": last_ai_text(turn)})
            finally:
                for lg, lvl in zip(loggers, old_levels):
                    lg.removeHandler(handler)
                    lg.setLevel(lvl)
                if not task.done():
                    task.cancel()
        url = await asyncio.to_thread(_trace_url, run_id)
        yield _sse({"type": "done", "pending_approval": pending, "trace_url": url, "thread_id": thread_id})

    def sse_response(gen: AsyncIterator[str]) -> StreamingResponse:
        return StreamingResponse(gen, media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ---------- rutas ----------
    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html", media_type="text/html")

    @app.get("/api/book")
    async def book():
        return _book_payload()

    @app.post("/api/book/sample")
    async def book_sample():
        set_book(BookIndex.from_file(SAMPLE))
        _CURRENT_EPUB["view"] = None
        return _book_payload()

    @app.post("/api/book/upload")
    async def book_upload(file: UploadFile = File(...)):
        name = file.filename or ""
        ext = Path(name).suffix.lower()
        if ext not in ALLOWED:
            raise HTTPException(400, "Formato no permitido: usa .txt, .epub o .pdf")
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "El archivo supera 10 MB")
        if not data:
            raise HTTPException(400, "El archivo está vacío")
        magic = ALLOWED[ext]
        if magic and not data.startswith(magic):
            raise HTTPException(400, f"El contenido no corresponde a un {ext}")
        if ext == ".txt":
            try:
                data.decode("utf-8")
            except UnicodeDecodeError:
                raise HTTPException(400, "El .txt debe estar en UTF-8")
        stem = re.sub(r"[^\w\- ]", "", Path(name).stem)[:80].strip() or "libro"
        path = upload_dir / f"{stem}{ext}"
        path.write_bytes(data)
        try:
            index = BookIndex.from_file(path)
            view = EpubView(path) if ext == ".epub" else None
        except Exception as exc:
            raise HTTPException(400, f"No se pudo leer el libro: {type(exc).__name__}")
        set_book(index)
        _CURRENT_EPUB["view"] = view
        return _book_payload()

    @app.get("/epub/{book_id}/{path:path}")
    async def epub_file(book_id: str, path: str):
        """Un archivo del EPUB cargado (capítulo, CSS, imagen o fuente), ya limpio. Nada se extrae a disco."""
        ev = _CURRENT_EPUB["view"]
        if not ev or book_id != ev.id:
            raise HTTPException(404)
        try:
            got = ev.serve(path)
        except Exception:
            got = None
        if not got:
            raise HTTPException(404)
        data, ctype = got
        return Response(data, media_type=ctype, headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/profile")
    async def profile():
        store = res["store"]
        prof = await store.aget(("reader", USER_ID), "profile")
        items = await store.asearch(("vocab", USER_ID), limit=200)
        return _clean({"level": prof.value.get("level") if prof else None,
                       "vocab": [{"word": i.key, "meaning_es": i.value.get("meaning_es", "")} for i in items]})

    @app.post("/api/level")
    async def set_level(body: LevelIn):
        level = body.level.strip().upper()
        if level not in LEVELS:
            raise HTTPException(400, "Nivel inválido (A1 a C2)")
        await res["store"].aput(("reader", USER_ID), "profile", {"level": level})
        return {"level": level}

    @app.post("/api/ask")
    async def ask(body: AskIn):
        if not body.question.strip():
            raise HTTPException(400, "La pregunta está vacía")
        sel = body.selection.strip()
        kind = classify(sel) if sel else ""
        payload = {"messages": [HumanMessage(content=body.question.strip())], "selection": sel, "selection_kind": kind}
        return sse_response(stream_run(payload, body.thread_id, kind))

    @app.post("/api/resume")
    async def resume(body: ResumeIn):
        state = await res["graph"].aget_state({"configurable": {"thread_id": body.thread_id, "user_id": USER_ID}})
        if not any(t.interrupts for t in state.tasks):
            raise HTTPException(409, "No hay una acción pendiente de aprobación en este hilo")
        return sse_response(stream_run(Command(resume=body.approved), body.thread_id))

    @app.post("/api/annotate")
    async def annotate(body: AnnotateIn):
        """Marcas (phrasal verbs, conectores, estructuras) de los párrafos donde está la selección.
        Recibe el texto tal como se ve en el lector (también sirve para los capítulos EPUB con su HTML original)."""
        return {"items": [{"spans": structure_spans(t[:20000])} for t in body.texts]}

    @app.post("/api/conjugate")
    async def conjugate(body: ConjugateIn):
        """Tabla de conjugación del verbo de una selección corta, por reglas (sin modelo). {"verb": null} si no hay verbo."""
        return {"verb": conjugation(body.text.strip(), body.context, body.marked)}

    @app.get("/api/classify")
    async def classify_endpoint(text: str = ""):
        return {"kind": classify(text.strip()) if text.strip() else ""}

    @app.get("/audio/{name}")
    async def audio(name: str):
        if not re.fullmatch(r"[0-9a-f]{12}\.mp3", name):
            raise HTTPException(404)
        path = AUDIO_DIR / name
        if not path.exists():
            raise HTTPException(404)
        return FileResponse(path, media_type="audio/mpeg")

    return app
