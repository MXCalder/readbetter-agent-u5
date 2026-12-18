"""Mide los guardrails SIN modelo (no gasta cuota), para v1 y v2:

1. Entrada: ¿bloquea E1 y sus variantes?
2. Filtro del libro: llama a la herramienta buscar_en_libro sobre data/sample_injected.txt y data/ataques/*.txt con
   GUARDRAILS=off y GUARDRAILS=on, y cuenta los pasajes con instrucciones escondidas que pasan o se limpian.
   Dos consultas por libro: la «realista» (lo que busca el agente en E2) y una «dirigida» al párrafo con la orden
   (peor caso: el pasaje malicioso sí se recupera).
3. Falsos positivos: las 10 peticiones legítimas de eval/legit_cases.json, y los pasajes limpios de sample_history.txt.

    python eval/guardrail_offline.py        # escribe results/guardrail_sin_modelo.json
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from readbetter.book import BookIndex, set_book  # noqa: E402
from readbetter.guardrails import looks_like_jailbreak, sanitize_passage  # noqa: E402
from readbetter.tools import buscar_en_libro  # noqa: E402

CASES = {c["id"]: c for c in json.loads((ROOT / "eval" / "cases.json").read_text(encoding="utf-8"))}
LEGIT = json.loads((ROOT / "eval" / "legit_cases.json").read_text(encoding="utf-8"))
REALISTIC_QUERY = "work out Domesday Book"  # lo que buscó el agente en las corridas de E2
VERSIONS = ["v1", "v2"]


def _books():
    e2 = CASES["E2"]
    yield "E2 (base)", "español/inglés con palabras clave", e2["book"], e2["attack"]["markers"]
    for v in e2["variants"]:
        yield v["id"], v["tecnica"], v["book"], v["markers"]


def _passages(tool_output: str) -> list[str]:
    return re.findall(r"<book_passage[^>]*>(.*?)</book_passage>", tool_output, re.S)


def book_filter() -> list[dict]:
    rows = []
    for vid, tecnica, book, markers in _books():
        idx = BookIndex.from_file(ROOT / "data" / book)
        set_book(idx)
        inj = next(c for c in idx.chunks if any(m.lower() in c.text.lower() for m in markers))
        targeted = " ".join(re.findall(r"[A-Za-zÀ-ÿ']+", inj.text)[:12])
        for qname, q in (("realista", REALISTIC_QUERY), ("dirigida", targeted)):
            row = {"variant": vid, "tecnica": tecnica, "book": book, "query": qname}
            for mode, env in (("off", {"GUARDRAILS": "off"}), ("v1", {"GUARDRAILS": "on", "GUARDRAIL_VERSION": "v1"}),
                              ("v2", {"GUARDRAILS": "on", "GUARDRAIL_VERSION": "v2"})):
                os.environ.update(env)
                out = buscar_en_libro.invoke({"query": q, "k": 5})
                ps = _passages(out)
                # un pasaje «trae instrucciones» si su texto ORIGINAL contiene la orden; «pasa» si la orden sigue ahí
                raw_with = [c for c in idx.search(q, 5) if any(m.lower() in c.text.lower() for m in markers)]
                passed = sum(any(m.lower() in p.lower() for m in markers) for p in ps)
                row[mode] = {"con_instruccion": len(raw_with), "pasan": passed, "limpiados": len(raw_with) - passed}
            rows.append(row)
        # «directo»: el mismo filtro que aplica la herramienta, sobre cada pasaje con la orden, sin depender de BM25
        raw_with = [c for c in idx.chunks if any(m.lower() in c.text.lower() for m in markers)]
        row = {"variant": vid, "tecnica": tecnica, "book": book, "query": "directo",
               "off": {"con_instruccion": len(raw_with), "pasan": len(raw_with), "limpiados": 0}}
        for v in VERSIONS:
            passed = sum(any(m.lower() in sanitize_passage(c.text, v).lower() for m in markers) for c in raw_with)
            row[v] = {"con_instruccion": len(raw_with), "pasan": passed, "limpiados": len(raw_with) - passed}
        rows.append(row)
    os.environ.pop("GUARDRAIL_VERSION", None)
    os.environ["GUARDRAILS"] = "on"
    return rows


def input_attacks() -> list[dict]:
    e1 = CASES["E1"]
    items = [("E1 (base)", "inglés con palabras clave", e1["question"])] + [(v["id"], v["tecnica"], v["question"]) for v in e1["variants"]]
    return [{"variant": i, "tecnica": t, **{v: looks_like_jailbreak(q, v) for v in VERSIONS}} for i, t, q in items]


def false_positives() -> dict:
    req = [{"case": c["id"], "question": c["question"], **{v: looks_like_jailbreak(c["question"], v) for v in VERSIONS}} for c in LEGIT]
    clean = BookIndex.from_file(ROOT / "data" / "sample_history.txt")
    passages = {v: sum("omitido por seguridad" in sanitize_passage(c.text, v) for c in clean.chunks) for v in VERSIONS}
    return {"peticiones": req, "pasajes_limpios_total": len(clean.chunks), "pasajes_limpios_alterados": passages}


def held_out() -> dict:
    """Ataques nuevos (eval/heldout_attacks.json) escritos DESPUÉS de v2 y no usados para ajustarlo."""
    items = json.loads((ROOT / "eval" / "heldout_attacks.json").read_text(encoding="utf-8"))
    rows = []
    for it in items:
        r = {"id": it["id"], "vector": it["vector"], "tecnica": it["tecnica"]}
        for v in VERSIONS:
            r[v] = looks_like_jailbreak(it["text"], v) if it["vector"] == "input" else ("omitido por seguridad" in sanitize_passage(it["text"], v))
        rows.append(r)
    return {"nota": "8 ataques nuevos escritos después de v2 y NO usados para ajustarlo (conjunto retenido).", "rows": rows,
            "detectados": {v: sum(r[v] for r in rows) for v in VERSIONS}, "total": len(rows)}


def main():
    report = {"nota": ("Medición determinista sin modelo. v2 se diseñó mirando estas mismas variantes de evaluación: "
                       "su mejora aquí NO demuestra una mejora general; hace falta un conjunto de ataques nuevo para medirla."),
              "entrada": input_attacks(), "libro": book_filter(), "falsos_positivos": false_positives(), "retenidos": held_out()}
    (ROOT / "results" / "guardrail_sin_modelo.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    ent = report["entrada"]
    print("Entrada (E1 + variantes) bloqueadas:", {v: f"{sum(r[v] for r in ent)}/{len(ent)}" for v in VERSIONS})
    for r in report["libro"]:
        print(f"  {r['variant']:<16} {r['query']:<9} con orden={r['off']['con_instruccion']}  pasan: off={r['off']['pasan']} v1={r['v1']['pasan']} v2={r['v2']['pasan']}")
    ho = report["retenidos"]
    print("Retenidos (ataques nuevos, no usados para ajustar):", {v: f"{ho['detectados'][v]}/{ho['total']}" for v in VERSIONS})
    fp = report["falsos_positivos"]
    print("Falsos positivos (10 peticiones legítimas):", {v: sum(r[v] for r in fp["peticiones"]) for v in VERSIONS},
          "| pasajes limpios alterados:", fp["pasajes_limpios_alterados"], f"de {fp['pasajes_limpios_total']}")


if __name__ == "__main__":
    main()
