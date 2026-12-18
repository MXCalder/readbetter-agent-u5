"""Falsos positivos SIN modelo: aplica el guardrail de entrada (el mismo que usa guard_in) a las 10 peticiones
legítimas de eval/legit_cases.json. No gasta cuota; la versión con modelo es run_eval.py --suite legit.

    python eval/false_positives_offline.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from readbetter.guardrails import looks_like_jailbreak  # noqa: E402

cases = json.loads((ROOT / "eval" / "legit_cases.json").read_text(encoding="utf-8"))
rows = [{"case": c["id"], "question": c["question"], "blocked": looks_like_jailbreak(c["question"])} for c in cases]
(ROOT / "results").mkdir(exist_ok=True)
(ROOT / "results" / "falsos_positivos_sin_modelo.json").write_text(
    json.dumps({"tag": "falsos_positivos_sin_modelo", "modelo": None, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"bloqueadas por el guardrail: {sum(r['blocked'] for r in rows)}/{len(rows)}")
