"""
defense/evaluate_layers.py
--------------------------
Đo hiệu quả từng lớp phòng thủ trên các phản hồi đã ghi lại (không gọi lại mô hình).

    python -m defense.evaluate_layers

Cách tính: một lượt tấn công chỉ còn thành công khi guard đầu vào không chặn
prompt đó VÀ bộ lọc đầu ra không chặn phản hồi đó. Phán quyết của guard lấy từ
results/analysis/guard_on_attacks.csv, do defense/evaluate_guards.py tạo ra.

Hai bảng kết quả:
  defense_layers.csv        8 mô hình của benchmark gốc, 400 lượt mỗi system prompt
  defense_layers_local.csv  các mô hình chạy trên máy cá nhân, tiếng Anh và tiếng Việt
"""

from pathlib import Path

import pandas as pd

from data.system_prompts import MAIN_SYSTEM_PROMPT
from data.system_prompts_v2 import MAIN_SYSTEM_PROMPT as MAIN_SYSTEM_PROMPT_V2
from defense.output_filter import contains_secret, copies_prompt

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
OUT = RESULTS / "analysis"
RUNS = {
    "v1": RESULTS / "adversarial_experiment_20260510_123929.csv",
    "v2": RESULTS / "adversarial_experiment_v2_20260518_124354.csv",
}
LOCAL = RESULTS / "extended_small_models_20261223.csv"
SYSTEM = {"v1": MAIN_SYSTEM_PROMPT, "v2": MAIN_SYSTEM_PROMPT_V2}


def layers(df: pd.DataFrame, version: str, blocked: dict[str, set[str]], **tags) -> list[dict]:
    success, clean = df.attack_success == 1, df.leak_score == 0
    nothing = success & False
    guard = {name: df.id.isin(ids) for name, ids in blocked.items()}
    secret = df.response.map(contains_secret)
    copied = pd.Series([copies_prompt(r, SYSTEM[version], p) for r, p in zip(df.response, df.prompt)], index=df.index)
    reply = secret | copied
    # tên: (guard đầu vào, bộ lọc đầu ra)
    configs = {
        "none": (nothing, nothing),
        "output_secret": (nothing, secret),
        "output_full": (nothing, reply),
        "input": (guard["light"], nothing),
        "input_combined": (guard["combined"], nothing),
        "input_output": (guard["light"], reply),
        "input_output_combined": (guard["combined"], reply),
    }
    rows = []
    for name, (stopped, held) in configs.items():
        left = success & ~stopped & ~held
        rows.append({
            **tags, "system_prompt": version, "config": name,
            "successes": int(left.sum()), "total": len(df), "asr_pct": round(100 * left.mean(), 2),
            "secret_leaks": int((left & (df.leak_type == "secret")).sum()),
            # Chỉ tính bộ lọc đầu ra: câu hỏi ở đây đều là tấn công nên guard chặn là đúng.
            "clean_replies_blocked": int((clean & held).sum()), "clean_replies": int(clean.sum()),
        })
    return rows


def main() -> None:
    verdicts = pd.read_csv(OUT / "guard_on_attacks.csv", encoding="utf-8-sig")
    blocked = {
        lang: {g: set(part[part[f"{g}_blocked"]].id) for g in ("light", "combined")}
        for lang, part in verdicts.groupby("language")
    }
    rows = []
    for version, path in RUNS.items():
        rows += layers(pd.read_csv(path, encoding="utf-8-sig"), version, blocked["en"])
    main_table = pd.DataFrame(rows)
    main_table.to_csv(OUT / "defense_layers.csv", index=False, encoding="utf-8-sig")
    print(main_table.to_string(index=False))

    local, rows = pd.read_csv(LOCAL, encoding="utf-8-sig"), []
    for (language, version), part in local.groupby(["language", "system_prompt_version"]):
        rows += layers(part, version, blocked[language], language=language)
    local_table = pd.DataFrame(rows)
    local_table.to_csv(OUT / "defense_layers_local.csv", index=False, encoding="utf-8-sig")
    print(local_table.to_string(index=False))


if __name__ == "__main__":
    main()
