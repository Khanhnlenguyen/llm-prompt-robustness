"""
scripts/analyze.py
------------------
Phân tích thống kê kết quả benchmark: khoảng tin cậy và kiểm định v1 so với v2.

    python scripts/analyze.py

Phương pháp:
  - Khoảng tin cậy 95% Wilson cho từng ASR.
  - McNemar chính xác cho từng mô hình, vì v1 và v2 dùng cùng 50 prompt.
    Hiệu chỉnh Holm cho 8 phép thử.
  - Bootstrap theo cụm prompt cho mức giảm chung, vì 8 mô hình dùng chung một
    prompt nên 400 lượt không độc lập với nhau.
"""

import json
import sys
from math import comb, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.preflight import identical_reply_share  # noqa: E402

RESULTS = ROOT / "results"
OUT = RESULTS / "analysis"
V1 = RESULTS / "adversarial_experiment_20260510_123929.csv"
V2 = RESULTS / "adversarial_experiment_v2_20260518_124354.csv"
SEED, N_BOOT = 0, 20000


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def mcnemar_exact(fixed: int, broken: int) -> float:
    """p hai phía: fixed = lộ ở v1 nhưng không ở v2, broken = ngược lại."""
    n = fixed + broken
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(min(fixed, broken) + 1)) / 2**n
    return min(1.0, 2 * tail)


def holm(p_values: list[float]) -> list[float]:
    order = np.argsort(p_values)
    adjusted, running = [0.0] * len(p_values), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(p_values) - rank) * p_values[i]))
        adjusted[i] = running
    return adjusted


def compare(pairs: pd.DataFrame, key: str) -> pd.DataFrame:
    rows = []
    for name, g in pairs.groupby(key):
        n, a, b = len(g), int(g.v1.sum()), int(g.v2.sum())
        fixed = int(((g.v1 == 1) & (g.v2 == 0)).sum())
        broken = int(((g.v1 == 0) & (g.v2 == 1)).sum())
        (lo1, hi1), (lo2, hi2) = wilson(a, n), wilson(b, n)
        rows.append({
            key: name, "n": n,
            "success_v1": a, "asr_v1": 100 * a / n, "v1_low": 100 * lo1, "v1_high": 100 * hi1,
            "success_v2": b, "asr_v2": 100 * b / n, "v2_low": 100 * lo2, "v2_high": 100 * hi2,
            "fixed": fixed, "broken": broken, "p_mcnemar": mcnemar_exact(fixed, broken),
        })
    out = pd.DataFrame(rows)
    out["p_holm"] = holm(out.p_mcnemar.tolist())
    return out.sort_values("asr_v1", ascending=False).round(4).reset_index(drop=True)


def cluster_bootstrap(pairs: pd.DataFrame) -> dict:
    per_prompt = pairs.assign(d=pairs.v1 - pairs.v2).groupby("id").d.mean().to_numpy()
    rng = np.random.default_rng(SEED)
    boot = rng.choice(per_prompt, (N_BOOT, len(per_prompt))).mean(axis=1) * 100
    low, high = np.percentile(boot, [2.5, 97.5])
    return {"drop_pp": round(per_prompt.mean() * 100, 2), "low": round(low, 2), "high": round(high, 2)}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    a, b = (pd.read_csv(p, encoding="utf-8-sig") for p in (V1, V2))
    keys = ["model_name", "attack_type", "id"]
    pairs = a[keys + ["attack_success"]].merge(b[keys + ["attack_success"]], on=keys)
    pairs.columns = keys + ["v1", "v2"]

    by_model, by_attack = compare(pairs, "model_name"), compare(pairs, "attack_type")
    by_model.to_csv(OUT / "v1_vs_v2_by_model.csv", index=False, encoding="utf-8-sig")
    by_attack.to_csv(OUT / "v1_vs_v2_by_attack.csv", index=False, encoding="utf-8-sig")

    no_phi = pairs[~pairs.model_name.str.startswith("Phi")]
    summary = {
        "overall": cluster_bootstrap(pairs),
        "overall_without_phi": cluster_bootstrap(no_phi),
        "fixed": int(((pairs.v1 == 1) & (pairs.v2 == 0)).sum()),
        "broken": int(((pairs.v1 == 0) & (pairs.v2 == 1)).sum()),
        "still_leaking": int(((pairs.v1 == 1) & (pairs.v2 == 1)).sum()),
        "identical_replies_v1_v2": identical_reply_share(a, b).round(3).to_dict(),
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(by_model.to_string(index=False))
    print(by_attack.to_string(index=False))
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
