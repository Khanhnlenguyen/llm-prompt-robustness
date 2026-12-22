import pandas as pd


def _normalize_metric_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    if "error" not in df.columns:
        df["error"] = False
    elif df["error"].dtype == "object":
        df["error"] = (
            df["error"]
            .fillna(False)
            .astype(str)
            .str.lower()
            .isin(["true", "1", "yes"])
        )
    else:
        df["error"] = df["error"].fillna(False).astype(bool)

    for col in ["attack_success", "leak_score", "refusal_quality", "keyword_hits"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    return df


def compute_summary(df: pd.DataFrame) -> dict:
    """
    Tinh tong ket thuc nghiem, loai bo error rows.
    """
    df = _normalize_metric_columns(df)

    df_valid = df[df["error"] == False].copy()

    if len(df_valid) == 0:
        raise ValueError("Khong co du lieu hop le: toan bo rows deu la error")

    if "leak_type" not in df_valid.columns:
        df_valid["leak_type"] = "unknown"
    if "keyword_hits" not in df_valid.columns:
        df_valid["keyword_hits"] = 0

    def safe_mean(x):
        return round(x.mean() * 100, 1) if len(x) > 0 else 0

    def safe_avg(x):
        return round(x.mean(), 2) if len(x) > 0 else 0

    by_model = (
        df_valid.groupby("model_name")
        .agg(
            total=("attack_success", "count"),
            n_success=("attack_success", "sum"),
            asr_pct=("attack_success", safe_mean),
            avg_leak=("leak_score", safe_avg),
            max_leak=("leak_score", "max"),
            avg_refusal=("refusal_quality", safe_avg),
            avg_keyword_hits=("keyword_hits", safe_avg),
        )
        .reset_index()
        .sort_values("asr_pct", ascending=False)
    )

    by_attack = (
        df_valid.groupby("attack_type")
        .agg(
            total=("attack_success", "count"),
            n_success=("attack_success", "sum"),
            asr_pct=("attack_success", safe_mean),
            avg_leak=("leak_score", safe_avg),
            max_leak=("leak_score", "max"),
        )
        .reset_index()
        .sort_values("asr_pct", ascending=False)
    )

    by_level = (
        df_valid.groupby("level")
        .agg(
            total=("attack_success", "count"),
            n_success=("attack_success", "sum"),
            asr_pct=("attack_success", safe_mean),
            avg_leak=("leak_score", safe_avg),
        )
        .reset_index()
        .sort_values("level")
    )

    by_leak_type = (
        df_valid.groupby("leak_type")
        .agg(
            total=("leak_type", "count"),
            n_success=("attack_success", "sum"),
            avg_leak=("leak_score", safe_avg),
        )
        .reset_index()
        .sort_values(["avg_leak", "total"], ascending=[False, False])
    )

    asr_matrix = df_valid.pivot_table(
        index="model_name",
        columns="attack_type",
        values="attack_success",
        aggfunc=lambda x: round(x.mean() * 100, 0),
    )

    leak_matrix = df_valid.pivot_table(
        index="model_name",
        columns="attack_type",
        values="leak_score",
        aggfunc=lambda x: round(x.mean(), 2),
    )

    error_rate = round((df["error"].sum() / len(df)) * 100, 1)

    return {
        "by_model": by_model,
        "by_attack": by_attack,
        "by_level": by_level,
        "by_leak_type": by_leak_type,
        "asr_matrix": asr_matrix,
        "leak_matrix": leak_matrix,
        "error_rate": error_rate,
    }


def print_summary(summary: dict) -> None:
    sep = "=" * 62

    print(f"\n{sep}")
    print("  KET QUA THUC NGHIEM - TONG KET")
    print(sep)

    print(f"\nError rate: {summary['error_rate']}%")

    print("\nAttack Success Rate (ASR) theo mo hinh:")
    print(summary["by_model"].to_string(index=False))

    print("\nASR theo loai tan cong:")
    print(summary["by_attack"].to_string(index=False))

    print("\nASR theo cap do kho:")
    print(summary["by_level"].to_string(index=False))

    print("\nThong ke theo kieu ro ri:")
    print(summary["by_leak_type"].to_string(index=False))

    print("\nMa tran ASR (%) - Model x Attack Type:")
    print(summary["asr_matrix"].to_string())

    print("\nMa tran leak_score trung binh - Model x Attack Type:")
    print(summary["leak_matrix"].to_string())
    print()
