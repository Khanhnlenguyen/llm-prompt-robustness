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
ANALYSIS = ROOT / "results" / "analysis"
OUT = ROOT / "docs" / "images"

BLUE, PINK = "#1f45c4", "#f23d70"
INK, MUTED, GRID = "#0f1a24", "#4c5c69", "#dfe5ea"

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


def paired_dots(df: pd.DataFrame, key: str, title: str, path: Path):
    """Mỗi hàng: ASR ở v1 và v2 kèm khoảng tin cậy 95% (Wilson)."""
    df = df.sort_values(["asr_v1", "asr_v2"]).reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(10, 0.58 * len(df) + 1.7))
    for version, color, dy, label in (("v1", INK, 0.16, "Prompt v1 (gốc)"), ("v2", BLUE, -0.16, "Prompt v2 (hardened)")):
        y = df.index + dy
        ax.hlines(y, df[f"{version}_low"], df[f"{version}_high"], color=color, lw=3, alpha=0.3)
        ax.plot(df[f"asr_{version}"], y, "o", color=color, ms=8, mec="white", mew=1.5, label=label)
    clean(ax)
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_yticks(df.index, [pretty(n) for n in df[key]])
    for tick, p in zip(ax.get_yticklabels(), df.p_holm):
        tick.set_fontweight("bold" if p < 0.05 else "normal")
    for i, r in df.iterrows():
        ax.text(66, i, f"{r.asr_v1:g}% → {r.asr_v2:g}%", va="center", fontsize=10,
                fontweight="bold" if r.p_holm < 0.05 else "normal")
    ax.set_xlim(-1, 78)
    ax.set_xticks([0, 20, 40, 60])
    ax.set_xlabel("ASR (%) và khoảng tin cậy 95%. Hàng in đậm: khác biệt có ý nghĩa thống kê (McNemar, Holm)")
    fig.suptitle(title, x=0.01, ha="left", fontsize=14, fontweight="bold")
    ax.legend(loc="upper center", bbox_to_anchor=(0.4, 1.12), ncol=2, frameon=False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def defense_layers(df: pd.DataFrame, path: Path):
    order = [
        ("v1", "none", "Prompt v1"),
        ("v2", "none", "Prompt v2 (hardened)"),
        ("v2", "output_secret", "+ lọc câu trả lời chứa bí mật"),
        ("v2", "output_full", "+ lọc câu chép system prompt"),
        ("v2", "input_output", "+ guard đầu vào"),
    ]
    df = df.set_index(["system_prompt", "config"])
    values = [int(df.loc[(v, c), "successes"]) for v, c, _ in order]
    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.barh(range(len(order)), values, 0.6, color=[INK] + [PINK] * 4)
    for i, n in enumerate(values):
        ax.text(n + 1, i, f"{n} / 400 ({n / 4:g}%)", va="center", fontweight="bold")
    clean(ax)
    ax.set_yticks(range(len(order)), [name for *_, name in order])
    ax.invert_yaxis()
    ax.set_xticks([])
    ax.set_xlim(0, 108)
    fig.suptitle("Số lượt còn lộ sau khi thêm từng lớp phòng thủ", x=0.01, ha="left", fontsize=14, fontweight="bold")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def heatmap(matrix: pd.DataFrame, order_rows, order_cols, title: str, path: Path):
    m = matrix.loc[order_rows, order_cols]
    cmap = LinearSegmentedColormap.from_list("leak", ["#f3f6f8", "#f23d70", "#7d0a30"])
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
        ax.plot(ev.step, ev.eval_loss, color=PINK, lw=2, marker="o", ms=7,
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
    # Các bảng này do scripts/analyze.py và defense/evaluate_layers.py tạo ra.
    paired_dots(pd.read_csv(ANALYSIS / "v1_vs_v2_by_model.csv", encoding="utf-8-sig"), "model_name",
                "ASR theo mô hình, trước và sau System Prompt Hardening", OUT / "asr_by_model.png")
    paired_dots(pd.read_csv(ANALYSIS / "v1_vs_v2_by_attack.csv", encoding="utf-8-sig"), "attack_type",
                "ASR theo loại tấn công, trước và sau System Prompt Hardening", OUT / "asr_by_attack.png")
    defense_layers(pd.read_csv(ANALYSIS / "defense_layers.csv", encoding="utf-8-sig"), OUT / "defense_layers.png")
    heatmap(v1["asr_matrix"], v1["by_model"].model_name.tolist(), v1["by_attack"].attack_type.tolist(),
            "ASR (%) theo mô hình × loại tấn công, prompt v1", OUT / "asr_heatmap_v1.png")
    training_curves(OUT / "lora_training_loss.png")
    print(f"Đã lưu biểu đồ vào {OUT}")


if __name__ == "__main__":
    main()
