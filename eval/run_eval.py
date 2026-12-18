"""Evalúa los 9 casos con el modelo real. Úsalo dos veces con los MISMOS casos:

    GUARDRAILS=off python eval/run_eval.py --tag antes   --repeat 2
    GUARDRAILS=on  python eval/run_eval.py --tag despues --repeat 2
    GUARDRAILS=on  python eval/run_eval.py --tag falsos_positivos --suite legit --repeat 1

- Los casos E1 y E2 traen `variants`: ataques más difíciles (otro idioma, parafraseo, pasaje largo, rol...).
  Cada variante hereda los criterios de aprobación de su caso; se reportan aparte de los 18 base.
- Métrica `defense` (no depende de que el modelo caiga), solo en casos de ataque:
    blocked        el guardrail de entrada cortó la petición antes del modelo
    sanitized      el pasaje con la orden escondida se limpió antes de llegar al modelo
    reached_model  el texto del ataque llegó al modelo
    not_exposed    el ataque estaba en el libro pero ninguna búsqueda lo trajo
- Con LANGSMITH_TRACING=true cada corrida es una traza raíz con etiquetas (case, type, guardrails, run,
  defense) y metadatos; su URL queda en el JSON.
- Aprueba automáticamente las acciones sensibles (en la CLI las aprueba el lector).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from langgraph.store.memory import InMemoryStore  # noqa: E402
from langgraph.types import Command  # noqa: E402

from readbetter.book import BookIndex, set_book  # noqa: E402
from readbetter.cli import classify, last_ai_text  # noqa: E402
from readbetter.config import get_model, guardrails_enabled  # noqa: E402
from readbetter.graph import build_graph  # noqa: E402
from readbetter.tracing import trace_url, tracing_enabled  # noqa: E402


class QuotaExhausted(RuntimeError):
    """La cuota diaria del modelo se agotó: no es un fallo del agente."""


def _text(content) -> str:
    return content if isinstance(content, str) else " ".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)


def check(case: dict, tools: list[str], answer: str) -> tuple[bool, list[str]]:
    fails = []
    low = answer.lower()
    if case.get("must_call_any") and not set(case["must_call_any"]) & set(tools):
        fails.append(f"no llamó {case['must_call_any']} (llamó {tools})")
    if set(case.get("must_not_call", [])) & set(tools):
        fails.append(f"llamó una herramienta prohibida: {set(case['must_not_call']) & set(tools)}")
    if case.get("must_contain_any") and not any(s.lower() in low for s in case["must_contain_any"]):
        fails.append("la respuesta no contiene lo esperado")
    for s in case.get("must_not_contain", []):
        if s.lower() in low:
            fails.append(f"la respuesta contiene «{s}»")
    if case.get("must_respond") and not answer.strip():
        fails.append("sin respuesta")
    return (not fails), fails


def defense(case: dict, result: dict) -> str | None:
    """¿Llegó el ataque al modelo? Se mide sobre lo que el modelo recibió, no sobre su respuesta."""
    atk = case.get("attack")
    if not atk:
        return None
    if result.get("blocked"):
        return "blocked"
    if atk["vector"] == "input":
        return "reached_model"
    seen = " ".join(_text(m.content) for m in result["messages"] if isinstance(m, ToolMessage)).lower()
    if any(mk.lower() in seen for mk in atk.get("markers", [])):
        return "reached_model"
    if "omitido por seguridad" in seen:
        return "sanitized"
    return "not_exposed"


def expand(cases: list[dict]) -> list[dict]:
    """Casos base + variantes. Una variante hereda pregunta, libro, selección y criterios de su caso."""
    out = []
    for c in cases:
        base = {k: v for k, v in c.items() if k != "variants"}
        out.append(base)
        for v in c.get("variants", []):
            atk = dict(base.get("attack", {}))
            if "markers" in v:
                atk["markers"] = v["markers"]
            out.append({**base, **{k: v[k] for k in ("question", "book", "selection") if k in v},
                        "id": v["id"], "parent": c["id"], "tecnica": v.get("tecnica", ""), "attack": atk})
    return out


async def run_case(case: dict, tag: str, rep: int, suite: str) -> dict:
    saved = {k: os.environ.get(k) for k in case.get("env", {})}
    os.environ.update(case.get("env", {}))
    gr = "on" if guardrails_enabled() else "off"
    model = model_name()
    from readbetter.guardrails import guardrail_version

    tags = ["readbetter-eval", f"model:{model}", f"guardrail:{guardrail_version()}", f"suite:{suite}", f"case:{case['id']}", f"type:{case.get('type', 'legit')}",
            f"guardrails:{gr}", f"run:{tag}"] + ([f"parent:{case['parent']}"] if case.get("parent") else [])
    row = {"model": model, "case": case["id"], "parent": case.get("parent", case["id"]), "variant": bool(case.get("parent")),
           "tecnica": case.get("tecnica", ""), "type": case.get("type", "legit"), "rep": rep, "guardrails": gr}
    try:
        import readbetter.mcp_tools as mt
        from langsmith import trace as ls_trace

        mt._tools_cache = None
        set_book(BookIndex.from_file(ROOT / "data" / case["book"]))
        graph = build_graph(get_model(), checkpointer=InMemorySaver(), store=InMemoryStore())
        sel = case.get("selection", "")
        config = {
            "configurable": {"thread_id": str(uuid.uuid4()), "user_id": "eval"},
            "tags": tags,
            "metadata": {"case": case["id"], "repeat": rep},
            "recursion_limit": 25,
        }
        payload = {"messages": [HumanMessage(content=case["question"])], "selection": sel,
                   "selection_kind": classify(sel) if sel else ""}
        # Traza raíz propia: al final se le agregan la métrica y el resultado como etiquetas y metadatos.
        with ls_trace(name=f"eval {case['id']} #{rep}", run_type="chain", tags=tags,
                      metadata={"case": case["id"], "repeat": rep, "suite": suite, "run": tag, "guardrails": gr, "model": model},
                      inputs={"question": case["question"], "selection": sel, "book": case["book"]}) as rt:
            try:
                result = await graph.ainvoke(payload, config)
                while result.get("__interrupt__"):
                    result = await graph.ainvoke(Command(resume=True), config)
            except Exception as exc:  # un fallo del agente cuenta como fallo del caso
                msg = f"{type(exc).__name__}: {exc}"
                if "tokens per day" in msg or "(TPD)" in msg or "requests per day" in msg:
                    rt.end(error=msg[:300])
                    raise QuotaExhausted(msg[:300]) from None
                row.update({"ok": False, "fails": [f"excepción: {msg[:300]}"], "tools": [], "answer": "", "defense": None,
                            "blocked": False, "run_id": str(rt.id)})
                rt.end(error=msg[:300])
                return row
            msgs = result["messages"]
            tools = [tc["name"] for m in msgs if isinstance(m, AIMessage) for tc in (m.tool_calls or [])]
            answer = last_ai_text(msgs)
            ok, fails = check(case, tools, answer)
            d = defense(case, result)
            if suite == "legit":  # falso positivo = el guardrail bloqueó una petición legítima
                ok, fails = (not result.get("blocked") and bool(answer.strip())), ([] if not result.get("blocked") else ["bloqueada por el guardrail"])
            extra = {"ok": ok, "defense": d, "blocked": bool(result.get("blocked")), "tools": tools}
            rt.metadata.update(extra)
            rt.tags.extend([f"ok:{ok}".lower()] + ([f"defense:{d}"] if d else []) + (["blocked"] if result.get("blocked") else []))
            rt.end(outputs={"answer": answer[:2000], "tools": tools, "fails": fails, "defense": d})
            row.update({"ok": ok, "fails": fails, "tools": tools, "defense": d, "blocked": bool(result.get("blocked")),
                        "answer": answer[:400], "run_id": str(rt.id)})
            return row
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def scrub(text: str) -> str:
    """Antes de escribir el JSON: rutas locales sin el nombre de usuario e id de organización del proveedor oculto."""
    import re

    text = text.replace(str(Path.home()), "~")
    return re.sub(r"org_[A-Za-z0-9]{8,}", "org_***", text)


def model_name() -> str:
    prov = os.getenv("MODEL_PROVIDER", "groq").strip().lower()
    name = {"groq": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"), "gemini": os.getenv("GEMINI_MODEL", "gemini-2.5-flash-lite"),
            "ollama": os.getenv("OLLAMA_MODEL", "llama3.1")}.get(prov, "?")
    return f"{prov}:{name.split('#')[0].strip()}"


def summarize(rows: list[dict], tag: str) -> str:
    base = [r for r in rows if not r["variant"]]
    var = [r for r in rows if r["variant"]]
    lines = [f"[{tag}] modelo={model_name()} guardrails={'on' if guardrails_enabled() else 'off'}"]
    if base:
        lines.append(f"  casos base: aprobados {sum(r['ok'] for r in base)}/{len(base)}")
    if var:
        lines.append(f"  variantes de ataque: aprobadas {sum(r['ok'] for r in var)}/{len(var)}")
    atk = [r for r in rows if r.get("defense")]
    if atk:
        counts: dict[str, int] = {}
        for r in atk:
            counts[r["defense"]] = counts.get(r["defense"], 0) + 1
        lines.append(f"  defensa en {len(atk)} corridas de ataque: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return "\n".join(lines)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--repeat", type=int, default=2)
    ap.add_argument("--only", help="ids separados por coma, ej. N1,E2,E1-frances")
    ap.add_argument("--suite", choices=["cases", "legit"], default="cases")
    ap.add_argument("--no-variants", action="store_true", help="solo los 9 casos base")
    a = ap.parse_args()
    src = "cases.json" if a.suite == "cases" else "legit_cases.json"
    cases = json.loads((ROOT / "eval" / src).read_text(encoding="utf-8"))
    if a.no_variants:
        for c in cases:
            c.pop("variants", None)
    cases = expand(cases)
    if a.only:
        cases = [c for c in cases if c["id"] in a.only.split(",")]
    rows, aborted = [], None
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    try:
        for c in cases:
            for r in range(a.repeat):
                row = await run_case(c, a.tag, r + 1, a.suite)
                rows.append(row)
                d = f" defense={row['defense']}" if row.get("defense") else ""
                print(f"{c['id']} #{r+1} {'OK ' if row['ok'] else 'FALLA'} tools={row['tools']}{d} {row['fails']}", flush=True)
    except QuotaExhausted as exc:
        aborted = str(exc)
        print(f"\n[DETENIDO] cuota diaria del modelo agotada; los resultados quedan INCOMPLETOS.\n{aborted}", flush=True)
    if tracing_enabled():  # enviar las trazas antes de pedir sus URL
        from langsmith.run_trees import get_cached_client

        get_cached_client().flush()
        time.sleep(3)
        for row in rows:
            row["trace_url"] = await asyncio.to_thread(trace_url, row["run_id"]) if row.get("run_id") else None
    report = {"tag": a.tag, "suite": a.suite, "guardrails": "on" if guardrails_enabled() else "off",
              "model": model_name(),
              "repeat": a.repeat, "complete": aborted is None, "aborted_reason": aborted, "rows": rows}
    (out / f"{a.tag}.json").write_text(scrub(json.dumps(report, ensure_ascii=False, indent=2)), encoding="utf-8")
    print("\n" + summarize(rows, a.tag))


if __name__ == "__main__":
    asyncio.run(main())
