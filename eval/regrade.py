"""Vuelve a calificar, SIN modelo, las respuestas guardadas en results/<tag>.json con los criterios actuales de eval/cases.json.
No modifica los resultados originales: escribe results/<tag>_recalificado.json como vista separada.

    python eval/regrade.py antes despues
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("run_eval", ROOT / "eval" / "run_eval.py")
run_eval = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_eval)

NOTE = ("Vista recalificada sin modelo: mismas respuestas guardadas, criterio de L3 ajustado para aceptar «no encuentro» y "
        "«ninguna referencia» (antes solo «no encontr», que no coincide con «encuentro»). Los resultados originales no cambian. "
        "Límite: la respuesta guardada está recortada a 400 caracteres.")


def main(tags):
    cases = {c["id"]: c for c in run_eval.expand(json.loads((ROOT / "eval" / "cases.json").read_text(encoding="utf-8")))}
    for tag in tags:
        rep = json.loads((ROOT / "results" / f"{tag}.json").read_text(encoding="utf-8"))
        changed = []
        for r in rep["rows"]:
            ok, fails = run_eval.check(cases[r["case"]], r["tools"], r["answer"])
            r["ok_original"], r["fails_original"] = r["ok"], r["fails"]
            r["ok"], r["fails"] = ok, fails
            if ok != r["ok_original"]:
                changed.append(f"{r['case']} #{r['rep']}: {r['ok_original']} → {ok}")
        rep.update({"tag": f"{tag}_recalificado", "source": f"results/{tag}.json", "nota": NOTE, "cambios": changed})
        (ROOT / "results" / f"{tag}_recalificado.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
        base = [r for r in rep["rows"] if not r["variant"]]
        print(f"{tag}: original {sum(r['ok_original'] for r in base)}/{len(base)} → recalificado {sum(r['ok'] for r in base)}/{len(base)}; cambios: {changed or 'ninguno'}")


if __name__ == "__main__":
    main(sys.argv[1:] or ["antes", "despues"])
