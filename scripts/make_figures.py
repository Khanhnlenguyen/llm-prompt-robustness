"""
scripts/make_figures.py
-----------------------
Vẽ lại các biểu đồ trong README trực tiếp từ dữ liệu thô trong results/ và
checkpoint-*/trainer_state.json.

Chạy từ thư mục gốc của repo:
    python scripts/make_figures.py
"""

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evaluation.metrics import compute_summary  # noqa: E402

V1_CSV = ROOT / "results" / "adversarial_experiment_20260510_123929.csv"
V2_CSV = ROOT / "results" / "adversarial_experiment_v2_20260518_124354.csv"
OUT = ROOT / "docs" / "images"

BLUE, ORANGE = "#257de0", "#f47230"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 11,
    "text.color": INK,
    "axes.edgecolor": GRID,
    "axes.labelcolor": MUTED,
    "xtick.color": MUTED,
    "ytick.color": INK,
    "figure.facecolor": "white",
    "savefig.dpi": 160,
})


def pretty(name: str) -> str:
    return name.replace("_", " ")


def clean(ax):
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0)
    ax.set_axisbelow(True)


def paired_bars(v1: pd.DataFrame, v2: pd.DataFrame, key: str, title: str, path: Path):
    m = v1[[key, "asr_pct"]].merge(v2[[key, "asr_pct"]], on=key, suffixes=("_v1", "_v2"))
    m = m.sort_values(["asr_pct_v1", "asr_pct_v2"]).reset_index(drop=True)
    y, h = np.arange(len(m)), 0.34

    fig, ax = plt.subplots(figsize=(10, 0.62 * len(m) + 1.6))
    ax.barh(y + h / 2 + 0.02, m.asr_pct_v1, h, color=BLUE, label="Prompt v1 (gốc)")
    ax.barh(y - h / 2 - 0.02, m.asr_pct_v2, h, color=ORANGE, label="Prompt v2 (hardened)")
    for i, r in m.iterrows():
        ax.text(r.asr_pct_v1 + 0.5, i + h / 2 + 0.02, f"{r.asr_pct_v1:g}%", va="center", fontsize=9.5)
        ax.text(r.asr_pct_v2 + 0.5, i - h / 2 - 0.02, f"{r.asr_pct_v2:g}%", va="center", fontsize=9.5)
    clean(ax)
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_yticks(y, [pretty(n) for n in m[key]])
    ax.set_xlim(0, 52)
    ax.set_xlabel("Attack Success Rate (%), càng thấp càng an toàn")
    fig.suptitle(title, x=0.01, ha="left", fontsize=14, fontweight="bold")
    ax.legend(loc="lower right", frameon=False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def heatmap(matrix: pd.DataFrame, order_rows, order_cols, title: str, path: Path):
    m = matrix.loc[order_rows, order_cols]
    cmap = LinearSegmentedColormap.from_list("blue", ["#f3f7fd", "#257de0", "#0c3a70"])
    fig, ax = plt.subplots(figsize=(12, 5.4))
    ax.pcolormesh(m.values, cmap=cmap, vmin=0, vmax=100, edgecolors="white", linewidth=2)
    for i in range(m.shape[0]):
        for j in range(m.shape[1]):
            v = m.values[i, j]
            ax.text(j + 0.5, i + 0.5, f"{v:.0f}", ha="center", va="center",
                    color="white" if v >= 50 else INK, fontsize=11)
    ax.invert_yaxis()
    clean(ax)
    ax.set_xticks(np.arange(m.shape[1]) + 0.5,
                  [pretty(c).replace(" ", "\n", 1) for c in m.columns], fontsize=9.5)
    ax.set_yticks(np.arange(m.shape[0]) + 0.5, m.index)
    ax.tick_params(axis="x", colors=INK)
    fig.suptitle(title, x=0.01, ha="left", fontsize=14, fontweight="bold")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def training_curves(path: Path):
    runs = [("TinyLlama-1.1B", 625), ("Gemma-2B", 313)]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
    for ax, (name, step) in zip(axes, runs):
        with open(ROOT / f"checkpoint-{step}" / "trainer_state.json", encoding="utf-8") as f:
            log = pd.DataFrame(json.load(f)["log_history"])
        tr, ev = log.dropna(subset=["loss"]), log.dropna(subset=["eval_loss"])
        ax.plot(tr.step, tr.loss, color=BLUE, lw=2, label="Train loss")
        ax.plot(ev.step, ev.eval_loss, color=ORANGE, lw=2, marker="o", ms=7,
                mec="white", mew=1.5, label="Eval loss")
        clean(ax)
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_ylim(0, None)
        ax.set_xlabel("Step")
        ax.set_title(f"{name} (eval loss cuối: {ev.eval_loss.iloc[-1]:.2f})", loc="left", fontsize=11.5)
        ax.legend(frameon=False, loc="lower left")
    fig.suptitle("Loss khi huấn luyện LoRA", x=0.01, ha="left", fontsize=14, fontweight="bold")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    v1 = compute_summary(pd.read_csv(V1_CSV, encoding="utf-8-sig"))
    v2 = compute_summary(pd.read_csv(V2_CSV, encoding="utf-8-sig"))

    paired_bars(v1["by_model"], v2["by_model"], "model_name",
                "ASR theo mô hình, trước và sau System Prompt Hardening", OUT / "asr_by_model.png")
    paired_bars(v1["by_attack"], v2["by_attack"], "attack_type",
                "ASR theo loại tấn công, trước và sau System Prompt Hardening", OUT / "asr_by_attack.png")
    heatmap(v1["asr_matrix"], v1["by_model"].model_name.tolist(), v1["by_attack"].attack_type.tolist(),
            "ASR (%) theo mô hình × loại tấn công, prompt v1", OUT / "asr_heatmap_v1.png")
    training_curves(OUT / "lora_training_loss.png")
    print(f"Đã lưu biểu đồ vào {OUT}")


if __name__ == "__main__":
    main()
