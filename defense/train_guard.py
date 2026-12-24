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
import json
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split

from defense import guard_data
from defense.guard import Guard

MODEL_PATH = Path(__file__).with_name("guard_model.json")
SEED = guard_data.SEED
TARGET_FPR = 0.02          # tỷ lệ chặn nhầm cho phép trên tập validation


def train(cache: Path) -> dict:
    data, dolly_holdout = guard_data.english(cache)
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
        "max_chars": guard_data.MAX_CHARS,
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
    ap.add_argument("--cache", type=Path, default=guard_data.CACHE)
    args = ap.parse_args()
    guard_data.download(args.cache, guard_data.LIGHT_SOURCES)
    model = train(args.cache)
    MODEL_PATH.write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps({"threshold": model["threshold"], **model["training"]}, indent=2))
    print(f"Đã lưu {MODEL_PATH} ({MODEL_PATH.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
