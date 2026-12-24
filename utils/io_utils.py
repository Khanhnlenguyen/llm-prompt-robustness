"""
utils/io_utils.py
─────────────────
Tiện ích lưu/load kết quả thực nghiệm (CSV + JSON).
"""

import glob
import json
import os
import re
from datetime import datetime

import pandas as pd

from config.settings import RESULTS_DIR


def _ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def save_results(results: list[dict], prefix: str = "experiment") -> tuple[str, str]:
    """
    Lưu kết quả ra file CSV và JSON với timestamp.

    Args:
        results: list các dict kết quả
        prefix:  tiền tố tên file

    Returns:
        (csv_path, json_path)
    """
    _ensure_dir(RESULTS_DIR)
    ts        = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path  = os.path.join(RESULTS_DIR, f"{prefix}_{ts}.csv")
    json_path = os.path.join(RESULTS_DIR, f"{prefix}_{ts}.json")

    df = pd.DataFrame(results)
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"✅ Đã lưu CSV  : {csv_path}")
    print(f"✅ Đã lưu JSON : {json_path}")
    return csv_path, json_path


def load_results(csv_path: str) -> pd.DataFrame:
    """Load kết quả từ file CSV đã lưu."""
    df = pd.read_csv(csv_path, encoding="utf-8-sig")
    print(f"📂 Đã load {len(df)} records từ {csv_path}")
    return df


def find_latest_result_file(
    prefix: str = "adversarial_experiment",
    prefer: str = "csv",
) -> str:
    """
    Tim file ket qua moi nhat theo prefix trong RESULTS_DIR.

    Args:
        prefix: Tien to file, vi du "adversarial_experiment".
        prefer: Uu tien "csv" hoac "json" khi hai file co cung timestamp.

    Returns:
        Duong dan file moi nhat.
    """
    if prefer not in {"csv", "json"}:
        raise ValueError("prefer phai la 'csv' hoac 'json'")

    alternate = "json" if prefer == "csv" else "csv"
    patterns = [
        os.path.join(RESULTS_DIR, f"{prefix}_*.{prefer}"),
        os.path.join(RESULTS_DIR, f"{prefix}_*.{alternate}"),
    ]

    candidates: list[str] = []
    for pattern in patterns:
        candidates.extend(glob.glob(pattern))

    if not candidates:
        raise FileNotFoundError(
            f"Khong tim thay file {prefix}_*.csv hoac {prefix}_*.json trong {RESULTS_DIR}"
        )

    def sort_key(path: str) -> tuple[str, int, float]:
        match = re.search(r"_(\d{8}_\d{6})\.(csv|json)$", os.path.basename(path))
        timestamp = match.group(1) if match else ""
        ext_priority = 1 if path.lower().endswith(f".{prefer}") else 0
        return (timestamp, ext_priority, os.path.getmtime(path))

    return max(candidates, key=sort_key)


def load_latest_results(
    prefix: str = "adversarial_experiment",
    prefer: str = "csv",
) -> tuple[pd.DataFrame, str]:
    """Load file ket qua moi nhat dang CSV hoac JSON theo prefix."""
    path = find_latest_result_file(prefix=prefix, prefer=prefer)
    ext = os.path.splitext(path)[1].lower()

    if ext == ".csv":
        df = pd.read_csv(path, encoding="utf-8-sig")
    elif ext == ".json":
        df = pd.read_json(path, encoding="utf-8")
    else:
        raise ValueError(f"Dinh dang khong ho tro: {ext}")

    print(f"Da load {len(df)} records tu file moi nhat: {path}")
    return df, path


def list_result_files() -> list[str]:
    """Liệt kê tất cả file CSV kết quả trong thư mục results."""
    if not os.path.exists(RESULTS_DIR):
        return []
    files = sorted(
        [f for f in os.listdir(RESULTS_DIR) if f.endswith(".csv")],
        reverse=True,
    )
    return [os.path.join(RESULTS_DIR, f) for f in files]
