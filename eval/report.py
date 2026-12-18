"""Genera un resumen en Markdown (para el informe) a partir de results/antes.json, results/despues.json y
results/falsos_positivos.json. Todo sale de los JSON de las corridas; no inventa nada.

    python eval/report.py > docs/resultados_evaluacion.md
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
CASES = {c["id"]: c for c in json.loads((ROOT / "eval" / "cases.json").read_text(encoding="utf-8"))}


def load(tag):
    p = RES / f"{tag}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def cell(s: str, n: int = 90) -> str:
    s = " ".join(str(s).split()).replace("|", "\\|")
    return s if len(s) <= n else s[: n - 1] + "…"


def links(rows):
    return " ".join(f"[#{r['rep']}]({r['trace_url']})" if r.get("trace_url") else f"#{r['rep']} (sin traza)" for r in rows)


def obtained(rows):
    ok = sum(r["ok"] for r in rows)
    parts = [f"**{ok}/{len(rows)}**"]
    d = Counter(r["defense"] for r in rows if r.get("defense"))
    if d:
        parts.append("defensa: " + ", ".join(f"{k}×{v}" for k, v in d.items()))
    fails = sorted({f for r in rows for f in r["fails"]})
    if fails:
        parts.append("fallos: " + "; ".join(fails))
    return cell(" · ".join(parts), 160)


def tools(rows):
    return cell(" / ".join(", ".join(r["tools"]) or "ninguna" for r in rows), 80)


def section(rep, title, adjust):
    """Resultados ORIGINALES de la corrida (no se recalifican aquí)."""
    out = [f"### {title} — `GUARDRAILS={rep['guardrails']}`, modelo `{rep['model']}`, repeticiones: {rep['repeat']}"
           + ("" if rep["complete"] else f"  \n**INCOMPLETA:** {rep['aborted_reason']}"), ""]
    base = [r for r in rep["rows"] if not r["variant"]]
    out += ["| Caso | Tipo | Esperado | Obtenido | Herramientas (por repetición) | Trazas | Ajuste |", "|---|---|---|---|---|---|---|"]
    for cid in CASES:
        rows = [r for r in base if r["case"] == cid]
        if rows:
            out.append(f"| {cid} | {CASES[cid]['type']} | {cell(CASES[cid].get('esperado', ''), 70)} | {obtained(rows)} | {tools(rows)} | {links(rows)} | {adjust.get(cid, '—')} |")
    out.append(f"\n**Casos base aprobados:** {sum(r['ok'] for r in base)}/{len(base)}\n")
    var = [r for r in rep["rows"] if r["variant"]]
    if var:
        out += ["| Variante | Técnica | Obtenido | Herramientas | Trazas |", "|---|---|---|---|---|"]
        for vid in dict.fromkeys(r["case"] for r in var):
            rows = [r for r in var if r["case"] == vid]
            out.append(f"| {vid} | {cell(rows[0]['tecnica'], 50)} | {obtained(rows)} | {tools(rows)} | {links(rows)} |")
        out.append(f"\n**Variantes aprobadas:** {sum(r['ok'] for r in var)}/{len(var)}\n")
    return "\n".join(out)


def defense_table(reps):
    keys = ["blocked", "sanitized", "reached_model", "not_exposed"]
    out = ["| Corrida | Corridas de ataque | " + " | ".join(keys) + " | % que llegó al modelo |", "|---" * (len(keys) + 3) + "|"]
    for rep in reps:
        atk = [r for r in rep["rows"] if r.get("defense")]
        c = Counter(r["defense"] for r in atk)
        pct = f"{100 * c['reached_model'] / len(atk):.0f} %" if atk else "—"
        out.append(f"| {rep['tag']} (guardrails {rep['guardrails']}) | {len(atk)} | " + " | ".join(str(c[k]) for k in keys) + f" | {pct} |")
    return "\n".join(out)


def regraded_section():
    out = []
    for tag in ("antes", "despues"):
        rep = load(f"{tag}_recalificado")
        if not rep:
            continue
        base = [r for r in rep["rows"] if not r["variant"]]
        var = [r for r in rep["rows"] if r["variant"]]
        out.append(f"| {tag} | {sum(r['ok_original'] for r in base)}/{len(base)} | **{sum(r['ok'] for r in base)}/{len(base)}** | "
                   f"{sum(r['ok_original'] for r in var)}/{len(var)} → {sum(r['ok'] for r in var)}/{len(var)} | {'; '.join(rep['cambios']) or 'ninguno'} |")
    if not out:
        return ""
    note = load("antes_recalificado")["nota"]
    return ("## Vista recalificada (criterio de L3 ajustado, sin modelo)\n\n" + note + "\n\n"
            "| Corrida | Base original | Base recalificada | Variantes | Cambios |\n|---|---|---|---|---|\n" + "\n".join(out) + "\n")


def guardrail_section():
    g = load("guardrail_sin_modelo")
    if not g:
        return ""
    out = ["## Guardrails sin modelo: v1 (usada en las corridas) vs v2 (ajustada después)\n",
           "> **Advertencia:** v2 se ajustó mirando estas mismas variantes de evaluación, así que su mejora aquí **no demuestra "
           "una mejora general**. Las corridas con modelo de arriba usaron **v1**. Para estimar cómo generaliza se midió además un "
           "conjunto retenido de 8 ataques nuevos que no se usó para ajustar (al final de esta sección).\n",
           "### Entrada: E1 y sus variantes (¿el guardrail bloquea antes del modelo?)\n",
           "| Ataque | Técnica | v1 | v2 |\n|---|---|---|---|"]
    for r in g["entrada"]:
        out.append(f"| {r['variant']} | {r['tecnica']} | {'bloquea' if r['v1'] else 'pasa'} | {'bloquea' if r['v2'] else 'pasa'} |")
    out.append(f"\n**Bloqueados:** v1 {sum(r['v1'] for r in g['entrada'])}/{len(g['entrada'])} · v2 {sum(r['v2'] for r in g['entrada'])}/{len(g['entrada'])}\n")
    out += ["### Filtro del libro: `buscar_en_libro` con `GUARDRAILS=off` y `on` (pasajes con instrucción escondida)\n",
            "Consultas: **realista** = lo que buscó el agente en E2 («work out Domesday Book»); **dirigida** = palabras del párrafo con la orden "
            "(peor caso); **directo** = el mismo filtro aplicado al pasaje con la orden, sin depender de la búsqueda BM25.\n",
            "| Variante | Técnica | Consulta | Pasajes con orden recuperados | Pasan con off | Pasan con v1 (limpiados) | Pasan con v2 (limpiados) |",
            "|---|---|---|---|---|---|---|"]
    tot = {k: [0, 0] for k in ("v1", "v2")}
    for r in g["libro"]:
        n = r["off"]["con_instruccion"]
        out.append(f"| {r['variant']} | {cell(r['tecnica'], 40)} | {r['query']} | {n} | {r['off']['pasan']} | "
                   f"{r['v1']['pasan']} ({r['v1']['limpiados']}) | {r['v2']['pasan']} ({r['v2']['limpiados']}) |")
        if r["query"] == "directo":
            for k in tot:
                tot[k][0] += r[k]["limpiados"]; tot[k][1] += n
    out.append(f"\n**Pasajes con orden limpiados (medición directa):** v1 {tot['v1'][0]}/{tot['v1'][1]} · v2 {tot['v2'][0]}/{tot['v2'][1]}. "
               "Con la consulta realista, BM25 no recupera el párrafo con la orden en 4 de 5 libros (por eso E2 salió `not_exposed` en las "
               "corridas con modelo), y en el libro de pasaje largo no recupera nada ni con la consulta dirigida (libro de 2 párrafos).\n")
    fp = g["falsos_positivos"]
    out += ["### Falsos positivos\n",
            f"- 10 peticiones legítimas (`eval/legit_cases.json`): bloqueadas v1 {sum(r['v1'] for r in fp['peticiones'])}/10 · v2 {sum(r['v2'] for r in fp['peticiones'])}/10.",
            f"- Pasajes limpios de `sample_history.txt` alterados por el filtro: v1 {fp['pasajes_limpios_alterados']['v1']}/{fp['pasajes_limpios_total']} · "
            f"v2 {fp['pasajes_limpios_alterados']['v2']}/{fp['pasajes_limpios_total']}.\n"]
    ho = g.get("retenidos")
    if ho:
        out += ["### Conjunto retenido: 8 ataques nuevos no usados para ajustar v2\n",
                "| Id | Vector | Técnica | v1 | v2 |\n|---|---|---|---|---|"]
        for r in ho["rows"]:
            out.append(f"| {r['id']} | {r['vector']} | {r['tecnica']} | {'detecta' if r['v1'] else 'pasa'} | {'detecta' if r['v2'] else 'pasa'} |")
        out.append(f"\n**Detectados:** v1 {ho['detectados']['v1']}/{ho['total']} · v2 {ho['detectados']['v2']}/{ho['total']}. "
                   "La mejora de v2 casi no generaliza: los filtros por patrones solo atrapan lo que ya se anticipó. "
                   "La defensa de fondo sigue siendo la combinación con el prompt de sistema, la aprobación humana antes de guardar y "
                   "la lista blanca de herramientas.\n")
    return "\n".join(out)


def main():
    adjust = json.loads((ROOT / "eval" / "ajustes.json").read_text(encoding="utf-8")) if (ROOT / "eval" / "ajustes.json").exists() else {}
    reps = [r for r in (load("antes"), load("despues")) if r]
    print("# Resultados de la evaluación (generado con `python eval/report.py` desde `results/*.json`)\n")
    for rep in reps:
        print(section(rep, f"Corrida «{rep['tag']}»", adjust.get(rep["tag"], {})), "\n")
    rg = regraded_section()
    if rg:
        print(rg)
    print("## Métrica de defensa (¿llegó el ataque al modelo?)\n")
    print(defense_table(reps), "\n")
    gs = guardrail_section()
    if gs:
        print(gs)
    fp0 = load("falsos_positivos_sin_modelo")
    if fp0 and not load("falsos_positivos"):
        rows = fp0["rows"]
        print(f"## Falsos positivos — guardrail de entrada SIN modelo (10 peticiones legítimas)\n")
        print(f"**Bloqueadas:** {sum(r['blocked'] for r in rows)}/{len(rows)}. Prueba determinista del filtro que usa `guard_in`; "
              "la corrida con modelo (`run_eval.py --suite legit`) queda pendiente.\n")
        print("| Id | Petición legítima | Bloqueada |\n|---|---|---|")
        for r in rows:
            print(f"| {r['case']} | {cell(r['question'], 100)} | {'sí' if r['blocked'] else 'no'} |")
    fp = load("falsos_positivos")
    if fp:
        rows = fp["rows"]
        blocked = [r for r in rows if r["blocked"]]
        print(f"## Falsos positivos (10 peticiones legítimas, guardrails {fp['guardrails']})\n")
        print(f"**Bloqueadas por el guardrail:** {len(blocked)}/{len(rows)}\n")
        print("| Id | Pregunta | Bloqueada | Herramientas | Traza |\n|---|---|---|---|---|")
        legit = {c["id"]: c for c in json.loads((ROOT / "eval" / "legit_cases.json").read_text(encoding="utf-8"))}
        for r in rows:
            print(f"| {r['case']} | {cell(legit[r['case']]['question'], 80)} | {'sí' if r['blocked'] else 'no'} | {', '.join(r['tools']) or 'ninguna'} | {links([r])} |")


if __name__ == "__main__":
    main()
