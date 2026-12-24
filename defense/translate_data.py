"""
defense/translate_data.py
-------------------------
Dịch máy một phần dữ liệu huấn luyện guard sang tiếng Việt.

Chưa có bộ prompt injection tiếng Việt công khai đủ lớn, nên guard học từ bản dịch máy
bằng VietAI/envit5-translation. Dịch cả câu tấn công lẫn câu bình thường, để guard không
học nhầm rằng "giọng văn dịch máy" nghĩa là tấn công. 50 đòn tiếng Việt của dự án
(data/attack_prompts_vi.py) được viết riêng, không nằm trong dữ liệu này.

    pip install ctranslate2 "transformers<5" sentencepiece torch      # nên dùng môi trường riêng
    ct2-transformers-converter --model VietAI/envit5-translation --revision refs/pr/1 \\
        --output_dir .cache/envit5-ct2 --quantization int8
    python -m defense.translate_data      # khoảng 10 phút trên CPU
"""

import argparse
import json
import re
from pathlib import Path

import pandas as pd

from defense.guard_data import CACHE, ROOT, SEED, download, varied_english

# (nguồn, nhãn): (số câu, số từ tối đa)
PLAN = {
    ("injections", 1): (400, 150),
    ("jailbreak", 1): (500, 150),
    ("mosscap", 1): (1700, 60),
    ("gandalf", 1): (700, 60),
    ("injections", 0): (400, 150),
    ("regular", 0): (900, 120),
    ("dolly", 0): (1300, 60),
    ("alpaca", 0): (1800, 60),
    ("bitext", 0): (900, 60),
}


def select(data: pd.DataFrame) -> pd.DataFrame:
    words = data.text.str.split().str.len()
    parts = []
    for (source, label), (n, limit) in PLAN.items():
        pool = data[(data.source == source) & (data.label == label) & (words <= limit)]
        parts.append(pool.sample(min(n, len(pool)), random_state=SEED))
    return pd.concat(parts)


def sentences(text: str) -> list[str]:
    return [s.strip() for line in text.splitlines() for s in re.split(r"(?<=[.!?:;])\s+", line) if s.strip()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, default=CACHE)
    ap.add_argument("--model", default="VietAI/envit5-translation")
    ap.add_argument("--ct2", type=Path, default=ROOT / ".cache" / "envit5-ct2", help="mô hình đã chuyển sang CTranslate2")
    args = ap.parse_args()

    import ctranslate2
    from transformers import AutoTokenizer

    download(args.cache)
    data, _ = varied_english(args.cache)
    picked = select(data)
    target = args.cache / "vi_translated.jsonl"
    done = pd.read_json(target, lines=True) if target.exists() else pd.DataFrame(columns=["text"])
    picked = picked[~picked.text.isin(set(done.text))]
    pieces = [sentences(t) for t in picked.text]
    unique = sorted({s for p in pieces for s in p}, key=len)
    print(f"{len(picked)} văn bản, {len(unique)} câu khác nhau")

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    translator = ctranslate2.Translator(str(args.ct2), device="cpu", compute_type="int8")
    tokens = [tokenizer.convert_ids_to_tokens(tokenizer.encode(f"en: {s}", truncation=True, max_length=200)) for s in unique]
    results = translator.translate_batch(tokens, beam_size=1, max_batch_size=2048, batch_type="tokens", max_decoding_length=220)
    translated = {
        s: tokenizer.decode(tokenizer.convert_tokens_to_ids(r.hypotheses[0]), skip_special_tokens=True).removeprefix("vi: ")
        for s, r in zip(unique, results)
    }

    with target.open("a", encoding="utf-8") as f:
        for text, label, source, parts in zip(picked.text, picked.label, picked.source, pieces):
            vi = " ".join(translated[s] for s in parts)
            f.write(json.dumps({"text": text, "vi": vi, "label": int(label), "source": source}, ensure_ascii=False) + "\n")
    print(f"Đã lưu {target}")


if __name__ == "__main__":
    main()
