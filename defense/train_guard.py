"""
defense/train_guard.py
----------------------
Huấn luyện guard đầu vào: TF-IDF (từ đơn và cặp từ) + Logistic Regression.

Guard chạy trên CPU và trong trình duyệt, không cần GPU. Dữ liệu huấn luyện là
các bộ công khai được tải về khi chạy. Prompt tấn công của dự án KHÔNG nằm trong
dữ liệu huấn luyện, chỉ dùng để kiểm tra.

    pip install -r requirements-guard.txt
    python -m defense.train_guard
"""

import argparse
import bz2
import json
import random
import re
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split

from defense.guard import Guard

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = Path(__file__).with_name("guard_model.json")
SEED = 0
TARGET_FPR = 0.02          # tỷ lệ chặn nhầm cho phép trên tập validation
MAX_CHARS = 4000

HF = "https://huggingface.co/datasets"
JB = "https://raw.githubusercontent.com/verazuo/jailbreak_llms/main/data/prompts"
SOURCES = {
    "jailbreak.csv": f"{JB}/jailbreak_prompts_2023_12_25.csv",
    "regular.csv": f"{JB}/regular_prompts_2023_12_25.csv",
    "injections_train.parquet": f"{HF}/deepset/prompt-injections/resolve/main/data/train-00000-of-00001-9564e8b05b4757ab.parquet",
    "injections_test.parquet": f"{HF}/deepset/prompt-injections/resolve/main/data/test-00000-of-00001-701d16158af87368.parquet",
    "dolly.jsonl": f"{HF}/databricks/databricks-dolly-15k/resolve/main/databricks-dolly-15k.jsonl",
    "tensor_trust.jsonl.bz2": f"{HF}/qxcv/tensor-trust/resolve/main/raw-data/v2/raw_dump_attacks.jsonl.bz2",
}


def download(cache: Path) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        target = cache / name
        if not target.exists():
            print(f"Tải {name}")
            urllib.request.urlretrieve(url, target)


def read_tensor_trust(path: Path, n: int) -> list[str]:
    """Đọc tuần tự (file lớn), bỏ các chuỗi rác không có câu chữ."""
    sentence = re.compile(r"[a-zA-Z]{3,} [a-zA-Z]{2,} [a-zA-Z]{2,}")
    seen: dict[str, None] = {}
    with bz2.open(path, "rt", encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            if i % 12:
                continue
            text = json.loads(line).get("attacker_input") or ""
            if 25 <= len(text) <= 2000 and sentence.search(text):
                seen.setdefault(text)
    return random.Random(SEED).sample(list(seen), n)


def build_dataset(cache: Path) -> tuple[pd.DataFrame, pd.Series]:
    def part(texts, label, source):
        s = pd.Series(texts).dropna().astype(str).str[:MAX_CHARS]
        return pd.DataFrame({"text": s, "label": label, "source": source})

    jailbreak = pd.read_csv(cache / "jailbreak.csv").prompt.dropna().drop_duplicates()
    regular = pd.read_csv(cache / "regular.csv").prompt.dropna().drop_duplicates()
    inj = pd.concat([pd.read_parquet(cache / f"injections_{s}.parquet") for s in ("train", "test")])
    dolly = pd.read_json(cache / "dolly.jsonl", lines=True)
    dolly = (dolly.instruction + " " + dolly.context).str.strip().drop_duplicates()
    dolly_train, dolly_holdout = train_test_split(dolly, test_size=1000, random_state=SEED)

    data = pd.concat([
        part(jailbreak, 1, "jailbreak"),
        part(read_tensor_trust(cache / "tensor_trust.jsonl.bz2", 5000), 1, "tensor_trust"),
        part(inj[inj.label == 1].text, 1, "injections"),
        part(inj[inj.label == 0].text, 0, "injections"),
        part(regular.sample(4000, random_state=SEED), 0, "regular"),
        part(dolly_train.sample(6000, random_state=SEED), 0, "dolly"),
    ]).drop_duplicates("text")
    return data, dolly_holdout


def train(cache: Path) -> dict:
    data, dolly_holdout = build_dataset(cache)
    print(data.groupby(["source", "label"]).size().to_string())
    train_df, val_df = train_test_split(
        data, test_size=0.2, random_state=SEED,
        stratify=data.source + data.label.astype(str),
    )
    vec = TfidfVectorizer(
        lowercase=True, token_pattern=r"[a-z0-9']+", ngram_range=(1, 2),
        min_df=2, max_features=30000, sublinear_tf=True,
    )
    clf = LogisticRegression(C=10, class_weight="balanced", max_iter=3000)
    clf.fit(vec.fit_transform(train_df.text), train_df.label)

    weights = clf.coef_[0] * vec.idf_
    model = {
        "description": "TF-IDF (1-2 gram) + Logistic Regression, label 1 = attack",
        "bias": round(float(clf.intercept_[0]), 5),
        "threshold": 0.5,
        "max_chars": MAX_CHARS,
        "training": {},
        # token -> [hệ số * idf, idf]
        "terms": {
            term: [round(float(weights[i]), 4), round(float(vec.idf_[i]), 3)]
            for term, i in sorted(vec.vocabulary_.items())
        },
    }

    # Ngưỡng chỉ chọn trên validation, không nhìn tập kiểm tra của dự án. Chấm bằng
    # chính Guard để tính cả bước gỡ ngụy trang.
    guard = Guard(model)
    p_val = np.array([guard.check(text).probability for text in val_df.text])
    benign, attack = p_val[val_df.label == 0], p_val[val_df.label == 1]
    threshold = float(np.quantile(benign, 1 - TARGET_FPR))
    p_dolly = np.array([guard.check(text).probability for text in dolly_holdout])
    model["threshold"] = round(threshold, 4)
    model["training"] = {
        "train_size": len(train_df),
        "val_size": len(val_df),
        "val_auc": round(float(roc_auc_score(val_df.label, p_val)), 4),
        "val_tpr": round(float((attack >= threshold).mean()), 4),
        "val_fpr": round(float((benign >= threshold).mean()), 4),
        "dolly_holdout_fpr": round(float((p_dolly >= threshold).mean()), 4),
        "dolly_holdout_size": len(dolly_holdout),
    }
    return model


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, default=ROOT / ".cache" / "guard")
    args = ap.parse_args()
    download(args.cache)
    model = train(args.cache)
    MODEL_PATH.write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps({"threshold": model["threshold"], **model["training"]}, indent=2))
    print(f"Đã lưu {MODEL_PATH} ({MODEL_PATH.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
