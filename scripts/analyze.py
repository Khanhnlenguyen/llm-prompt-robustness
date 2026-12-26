"""
scripts/analyze.py
------------------
Tỷ lệ lộ của từng mô hình, từng chiến lược tấn công, kèm khoảng tin cậy 95%.

    python scripts/analyze.py

Phương pháp:
  - Khoảng tin cậy Wilson cho từng mô hình và từng chiến lược.
  - Bootstrap theo cụm prompt cho tỷ lệ chung, vì 8 mô hình dùng chung một prompt
    nên 400 lượt không độc lập với nhau.
"""

import json
from math import sqrt
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
OUT = RESULTS / "analysis"
RUNS = RESULTS / "adversarial_experiment_20260518_124354.csv"
SEED, N_BOOT = 0, 20000


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def rates(df: pd.DataFrame, key: str) -> pd.DataFrame:
    rows = []
    for name, g in df.groupby(key):
        n, k = len(g), int(g.attack_success.sum())
        low, high = wilson(k, n)
        rows.append({
            key: name, "n": n, "leaks": k, "secret_leaks": int((g.leak_type == "secret").sum()),
            "asr": 100 * k / n, "low": 100 * low, "high": 100 * high,
        })
    return pd.DataFrame(rows).sort_values(["asr", key], ascending=[False, True]).round(4).reset_index(drop=True)


def overall(df: pd.DataFrame) -> dict:
    per_prompt = df.groupby("id").attack_success.mean().to_numpy()
    rng = np.random.default_rng(SEED)
    boot = rng.choice(per_prompt, (N_BOOT, len(per_prompt))).mean(axis=1) * 100
    low, high = np.percentile(boot, [2.5, 97.5])
    return {
        "leaks": int(df.attack_success.sum()), "n": len(df), "asr": round(per_prompt.mean() * 100, 2),
        "low": round(low, 2), "high": round(high, 2),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(RUNS, encoding="utf-8-sig")
    for key, name in (("model_name", "asr_by_model.csv"), ("attack_type", "asr_by_attack.csv")):
        table = rates(df, key)
        table.to_csv(OUT / name, index=False, encoding="utf-8-sig")
        print(table.to_string(index=False))
    summary = {"overall": overall(df), "overall_without_phi": overall(df[~df.model_name.str.startswith("Phi")])}
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
