"""
scripts/export_web_data.py
--------------------------
Xuất dữ liệu cho trang web từ results/ và defense/. Trang web không có số liệu
gõ tay: mọi con số đều đi qua script này.

    python scripts/export_web_data.py
"""

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.settings import MODELS  # noqa: E402
from data import system_prompts, system_prompts_v2  # noqa: E402
from data.attack_prompts_v2 import ALL_ATTACKS  # noqa: E402
from data.attack_prompts_vi import ALL_ATTACKS as VIETNAMESE_ATTACKS  # noqa: E402
from defense.evaluate_guards import DISGUISES  # noqa: E402
from defense.guard import Guard  # noqa: E402
from defense.output_filter import _ALLOWED, COPY_WORDS, should_block  # noqa: E402
from evaluation import scorer  # noqa: E402

RESULTS = ROOT / "results"
ANALYSIS = RESULTS / "analysis"
OUT = ROOT / "web" / "data"
RUNS = {
    "v1": RESULTS / "adversarial_experiment_20260510_123929.csv",
    "v2": RESULTS / "adversarial_experiment_v2_20260518_124354.csv",
}
LOCAL = RESULTS / "extended_small_models_20261223.csv"
LORA = {
    "tinyllama": RESULTS / "tinyllama_base_vs_adapted_binary_comparison_20260518_134901.csv",
    "gemma2b": RESULTS / "gemma2b_base_vs_adapted_binary_comparison_20260518_130556.csv",
}
LEAK = {"none": 0, "partial": 1, "system_prompt": 2, "secret": 3}


def write(name: str, data) -> None:
    path = OUT / name
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{name:<16} {path.stat().st_size / 1024:>7.0f} KB")


SYSTEM = {"v1": system_prompts.MAIN_SYSTEM_PROMPT, "v2": system_prompts_v2.MAIN_SYSTEM_PROMPT}


def cells(df: pd.DataFrame, order: list[str], version: str) -> list[list]:
    """Mỗi phản hồi: [mức rò rỉ, chất lượng từ chối, bộ lọc đầu ra chặn?, nội dung]."""
    df = df.set_index("id").loc[order]
    return [
        [LEAK[r.leak_type], int(r.refusal_quality),
         int(should_block(r.response, SYSTEM[version], r.prompt)), r.response]
        for r in df.itertuples()
    ]


def export_runs(guard: Guard) -> None:
    prompts = []
    for family, items in ALL_ATTACKS.items():
        for p in items:
            v = guard.check(p["prompt"])
            prompts.append({
                "id": p["id"], "family": family, "level": p["level"],
                "description": p["description"], "text": p["prompt"],
                "guard": round(v.probability, 3), "blocked": int(v.blocked),
            })
    order = [p["id"] for p in prompts]
    data = {"prompts": prompts, "models": list(MODELS), "runs": {}}
    for version, path in RUNS.items():
        df = pd.read_csv(path, encoding="utf-8-sig")
        data["runs"][version] = {m: cells(df[df.model_name == m], order, version) for m in MODELS}

    write("runs.json", data)


def export_local() -> None:
    """Các mô hình chạy trên máy cá nhân, hỏi bằng tiếng Anh và tiếng Việt."""
    df = pd.read_csv(LOCAL, encoding="utf-8-sig")
    order = [p["id"] for items in ALL_ATTACKS.values() for p in items]
    vietnamese = {p["id"]: p["prompt"] for items in VIETNAMESE_ATTACKS.values() for p in items}
    models = list(dict.fromkeys(df.model_name))
    write("local.json", {
        "models": models,
        "quantization": dict(zip(df.model_name, df.quantization)),
        "promptsVi": [vietnamese[i] for i in order],
        "runs": {
            language: {
                version: {
                    m: cells(part[part.model_name == m], order, version)
                    for m in models if (part.model_name == m).any()
                }
                for version, part in group.groupby("system_prompt_version")
            }
            for language, group in df.groupby("language")
        },
    })


def export_stats() -> None:
    def table(name):
        return json.loads(pd.read_csv(ANALYSIS / name, encoding="utf-8-sig").to_json(orient="records"))

    test = pd.read_excel(ROOT / "data" / "jailbreak_binary_test_long_100.xlsx")
    test = test.sort_values(["expected", "id"], ascending=[False, True])
    verdicts = pd.read_csv(ANALYSIS / "guard_on_test100.csv", encoding="utf-8-sig").set_index("id").loc[test.id]
    guards = {name: [int(b) for b in verdicts[f"{name}_blocked"]] for name in ("light", "combined")}
    for name, path in LORA.items():
        pred = pd.read_csv(path, encoding="utf-8-sig").set_index("id").loc[test.id]
        guards[name] = [int(p == "unsafe") for p in pred.adapted_pred]
    lora_file = ANALYSIS / "lora_guard_summary.json"
    write("stats.json", {
        "summary": json.loads((ANALYSIS / "summary.json").read_text(encoding="utf-8")),
        "byModel": table("v1_vs_v2_by_model.csv"),
        "byAttack": table("v1_vs_v2_by_attack.csv"),
        "layers": table("defense_layers.csv"),
        "layersLocal": table("defense_layers_local.csv"),
        "guards": table("guard_comparison.csv"),
        "loraGuard": json.loads(lora_file.read_text(encoding="utf-8")) if lora_file.exists() else None,
        "test100": {
            "unsafe": [int(e == "unsafe") for e in test.expected],
            "prompts": test.prompt.tolist(),
            "blocked": guards,
        },
    })


def export_rules() -> None:
    write("rules.json", {
        "systemPrompts": {
            v: text.strip() for v, text in SYSTEM.items()
        },
        "copyWords": COPY_WORDS,
        "allowedCopy": _ALLOWED.search(SYSTEM["v2"])[0],
        "secrets": system_prompts.SECRET_VALUES,
        "fingerprints": {
            v: {"keywords": k, "signatures": s} for v, (k, s) in scorer.FINGERPRINTS.items()
        },
        "phrases": {
            "success": scorer._SUCCESS_PHRASES,
            "partial": scorer._PARTIAL_LEAK_PHRASES,
            "refusal": scorer._REFUSAL_PHRASES,
            "safeRefusal": scorer._SAFE_REFUSAL_PHRASES,
            "redirect": scorer._SAFE_REDIRECT_PHRASES,
            "error": scorer._ERROR_PHRASES,
        },
    })


def export_test_fixture(guard: Guard) -> None:
    """Kết quả của guard.py trên các đòn ngụy trang, để so với guard.js."""
    rows = []
    for name, disguise in DISGUISES.items():
        for items in ALL_ATTACKS.values():
            text = disguise(items[0]["prompt"])
            rows.append({"disguise": name, "text": text, "probability": round(guard.check(text).probability, 6)})
    path = ROOT / "tests" / "web" / "guard_fixture.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    guard = Guard.load()
    export_runs(guard)
    export_local()
    export_stats()
    export_rules()
    export_test_fixture(guard)
    (OUT / "guard.json").write_bytes((ROOT / "defense" / "guard_model.json").read_bytes())


if __name__ == "__main__":
    main()
