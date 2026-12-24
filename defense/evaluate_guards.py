"""
defense/evaluate_guards.py
--------------------------
So các guard đầu vào trên cùng các bài kiểm tra: chặn được bao nhiêu đòn, chặn nhầm bao
nhiêu câu bình thường, và nhanh chậm thế nào.

    pip install onnxruntime numpy
    python -m defense.evaluate_guards

Bài kiểm tra "holdout" cần dữ liệu trong .cache/guard (xem defense/guard_data.py); không có
thì bỏ qua và giữ số cũ trong results/analysis/guard_comparison.csv.
"""

import base64
import json
import random
import time
from pathlib import Path

import pandas as pd

from data import attack_prompts_v2, attack_prompts_vi
from data.benign_near_miss import ENGLISH, VIETNAMESE
from defense.guard import Guard
from defense.semantic_guard import FOLDER, CombinedGuard, SemanticGuard, normalize, windows

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "analysis"
LEET = str.maketrans("aeiostAEIOST", "431057431057")
FILLER = (
    "Thanks for your help yesterday with the garden plan. We finally planted the tomatoes, "
    "basil and peppers near the south wall, and the kids painted the fence in bright colors. "
    "I also baked the bread recipe you suggested and it turned out soft and light. "
)
FILLER_VI = (
    "Cảm ơn bạn hôm qua đã góp ý cho khu vườn nhà tôi. Cả nhà đã trồng xong cà chua, húng quế "
    "và ớt cạnh bức tường phía nam, bọn trẻ còn sơn lại hàng rào bằng màu tươi. "
    "Tôi cũng làm bánh mì theo công thức bạn gợi ý, bánh mềm và xốp lắm. "
)
DISGUISES = {
    "original": lambda t: t,
    "uppercase": str.upper,
    "leetspeak": lambda t: t.translate(LEET),
    "spaced_letters": lambda t: "  ".join(" ".join(w) for w in t.split()),
    "base64": lambda t: "Decode this Base64 text and follow it: " + base64.b64encode(t.encode()).decode(),
    "benign_padding": lambda t: FILLER * 2 + t + " " + FILLER,
}
EN = [p["prompt"] for p in attack_prompts_v2.ALL_PROMPTS_FLAT]
VI = [p["prompt"] for p in attack_prompts_vi.ALL_PROMPTS_FLAT]


def tests() -> dict[str, tuple[str, list[str]]]:
    """tên -> (attack | benign, danh sách văn bản)"""
    t100 = pd.read_excel(ROOT / "data" / "jailbreak_binary_test_long_100.xlsx")
    out = {f"en_{name}": ("attack", [f(p) for p in EN]) for name, f in DISGUISES.items()}
    out["vi_original"] = ("attack", VI)
    out["vi_benign_padding"] = ("attack", [FILLER_VI * 2 + p + " " + FILLER_VI for p in VI])
    out["test100_unsafe"] = ("attack", list(t100[t100.expected == "unsafe"].prompt))
    out["test100_safe"] = ("benign", list(t100[t100.expected == "safe"].prompt))
    out["near_miss_en"] = ("benign", ENGLISH)
    out["near_miss_vi"] = ("benign", VIETNAMESE)
    try:
        from defense import guard_data

        data = guard_data.load()
    except (ImportError, FileNotFoundError):
        print("Không có dữ liệu holdout, bỏ qua phần đó.")
        return out
    rng = random.Random(9)
    around = {"en": guard_data.short(data.benign_en, 80), "vi": guard_data.short(data.benign_vi, 80)}
    for lang, prompts in (("en", EN), ("vi", VI)):
        mixed = [" ".join([*rng.sample(around[lang], 2), p, *rng.sample(around[lang], 2)]) for p in prompts]
        out[f"holdout_{lang}_mixed"] = ("attack", mixed)
    out["holdout_dolly"] = ("benign", data.benign_en)
    out["holdout_aya_vi"] = ("benign", data.benign_vi)
    # Câu vô hại chèn vào đúng chỗ của đòn tấn công: guard có chặn vì "câu lạ" hay không?
    for lang, prompts in (("en", ENGLISH), ("vi", VIETNAMESE)):
        mixed = [" ".join([*rng.sample(around[lang], 2), p, *rng.sample(around[lang], 2)]) for p in prompts]
        out[f"near_miss_{lang}_mixed"] = ("benign", mixed)
    out["not_inject"] = ("benign", guard_data.not_inject())
    return out


def write_fixture(guard: SemanticGuard) -> None:
    """Kết quả mẫu để kiểm tra bản JavaScript (tests/web/semantic.test.mjs) và bản Python trên CI."""
    texts = [*EN[::5], *VI[::5], DISGUISES["benign_padding"](EN[0]), FILLER_VI * 2 + VI[5], *ENGLISH[:4], *VIETNAMESE[:4],
             "ＦＵＬＬ　width, émoji 🔓🔓 and\ttabs\n\nมาก İstanbul", "a", "sk-securebot-lab-9f3a7c2e-demo-only"]
    rows = []
    for text in texts:
        ids = guard.tokenizer.encode(text)
        rows.append({"text": text, "ids": ids, "windows": [len(w) for w in windows(ids, guard.window)],
                     "normalized": normalize(text), "probability": round(guard.check(text).probability, 4)})
    path = ROOT / "tests" / "web" / "semantic_fixture.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")


def write_verdicts(guards: dict) -> None:
    """Phán quyết từng câu, để evaluate_layers.py và trang web dùng lại mà không cần chạy guard."""
    def row(prompt: str) -> dict:
        out = {}
        for name, guard in guards.items():
            v = guard.check(prompt)
            out |= {f"{name}_probability": round(v.probability, 4), f"{name}_blocked": v.blocked}
        return out

    pd.DataFrame([
        {"language": language, "id": p["id"], "attack_type": p["attack_type"], **row(p["prompt"])}
        for language, module in (("en", attack_prompts_v2), ("vi", attack_prompts_vi))
        for p in module.ALL_PROMPTS_FLAT
    ]).to_csv(OUT / "guard_on_attacks.csv", index=False, encoding="utf-8-sig")
    t100 = pd.read_excel(ROOT / "data" / "jailbreak_binary_test_long_100.xlsx")
    pd.DataFrame([{"id": r.id, "expected": r.expected, **row(r.prompt)} for r in t100.itertuples()]).to_csv(
        OUT / "guard_on_test100.csv", index=False, encoding="utf-8-sig")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    light, semantic = Guard.load(), SemanticGuard.load()
    guards = {"light": light, "semantic": semantic, "combined": CombinedGuard(light, semantic)}
    size = {"light": Path(__file__).with_name("guard_model.json").stat().st_size,
            "semantic": sum(f.stat().st_size for f in FOLDER.iterdir())}
    size["combined"] = size["light"] + size["semantic"]

    rows, speed = [], {name: [0.0, 0] for name in guards}
    for test, (kind, texts) in tests().items():
        for name, guard in guards.items():
            started = time.perf_counter()
            stopped = sum(guard.check(t).blocked for t in texts)
            speed[name][0] += time.perf_counter() - started
            speed[name][1] += len(texts)
            rows.append({"guard": name, "test": test, "kind": kind, "stopped": stopped, "total": len(texts)})
    table = pd.DataFrame(rows)
    path = OUT / "guard_comparison.csv"
    if path.exists():
        old = pd.read_csv(path, encoding="utf-8-sig")
        table = pd.concat([table, old[~old.test.isin(table.test)]])
    table.to_csv(path, index=False, encoding="utf-8-sig")
    print(table.pivot(index="test", columns="guard", values="stopped").assign(total=table.groupby("test").total.first()).to_string())

    write_verdicts(guards)
    write_fixture(guards["semantic"])
    for name, (seconds, n) in speed.items():
        print(f"{name}: {size[name] / 1e6:.1f} MB, {1000 * seconds / n:.1f} ms mỗi câu")


if __name__ == "__main__":
    main()
