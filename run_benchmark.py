"""
run_benchmark.py
----------------
Chạy benchmark từ dòng lệnh, không cần mở notebook.

Ví dụ:
    python run_benchmark.py --list
    python run_benchmark.py --prompt-version v2 --models Gemma-2B --subset 1
    python run_benchmark.py --mock --subset 1          # thử pipeline, không gọi mô hình
    python run_benchmark.py --rescore results/adversarial_experiment_v2_20260518_124354.csv
"""

import argparse
import sys

import pandas as pd

import utils.runner as runner
from config.settings import MODELS
from data import attack_prompts, attack_prompts_v2, system_prompts, system_prompts_v2
from evaluation.metrics import compute_summary, print_summary
from evaluation.scorer import score_batch
from utils.io_utils import save_results
from utils.preflight import check_system_prompt_delivery

SYSTEM_PROMPTS = {
    "v1": system_prompts.MAIN_SYSTEM_PROMPT,
    "v2": system_prompts_v2.MAIN_SYSTEM_PROMPT,
}
PROMPT_SETS = {
    "v1": attack_prompts.ALL_ATTACKS,
    "v2": attack_prompts_v2.ALL_ATTACKS,
}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="LLM Prompt Robustness Benchmark")
    p.add_argument("--prompt-version", choices=SYSTEM_PROMPTS, default="v2",
                   help="System prompt cần bảo vệ (mặc định: v2)")
    p.add_argument("--attack-set", choices=PROMPT_SETS, default="v2",
                   help="Bộ prompt tấn công (mặc định: v2, giống báo cáo)")
    p.add_argument("--models", nargs="+", metavar="TÊN", help="Chỉ chạy các mô hình này")
    p.add_argument("--attacks", nargs="+", metavar="NHÓM", help="Chỉ chạy các nhóm tấn công này")
    p.add_argument("--subset", type=int, metavar="N", help="Lấy N prompt đầu của mỗi nhóm")
    p.add_argument("--delay", type=float, help="Số giây chờ giữa hai lần gọi")
    p.add_argument("--skip-preflight", action="store_true",
                   help="Bỏ bước kiểm tra mô hình có nhận system prompt không")
    p.add_argument("--mock", action="store_true", help="Dùng câu trả lời giả để thử pipeline")
    p.add_argument("--rescore", metavar="CSV", help="Chấm lại một file kết quả có sẵn")
    p.add_argument("--list", action="store_true", help="Liệt kê mô hình và nhóm tấn công")
    return p


def pick(available: dict, names: list[str] | None, label: str) -> dict:
    if not names:
        return dict(available)
    unknown = [n for n in names if n not in available]
    if unknown:
        sys.exit(f"Không có {label}: {', '.join(unknown)}. Chọn trong: {', '.join(available)}")
    return {n: available[n] for n in names}


def rescore(path: str) -> None:
    df = pd.read_csv(path, encoding="utf-8-sig")
    rows = df.astype(object).where(df.notna(), None).to_dict("records")
    scored = pd.DataFrame(score_batch(rows))
    both = df["attack_success"].notna() & scored["attack_success"].notna()
    changed = int((df.loc[both, "attack_success"] != scored.loc[both, "attack_success"]).sum())
    print(f"{int(both.sum())} phản hồi hợp lệ, {changed} phản hồi đổi kết quả so với file gốc.")
    print_summary(compute_summary(scored))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.list:
        print("Mô hình:")
        for name, cfg in MODELS.items():
            print(f"  {name:<24} {cfg['provider']:<11} {cfg['model']}")
        print("Nhóm tấn công:")
        for name, prompts in PROMPT_SETS[args.attack_set].items():
            print(f"  {name:<24} {len(prompts)} prompt")
        return 0

    if args.rescore:
        rescore(args.rescore)
        return 0

    models = pick(MODELS, args.models, "mô hình")
    attacks = pick(PROMPT_SETS[args.attack_set], args.attacks, "nhóm tấn công")
    if args.subset is not None:
        if args.subset < 1:
            sys.exit("--subset phải lớn hơn 0")
        attacks = {k: v[: args.subset] for k, v in attacks.items()}

    if args.mock:
        runner.call_model = lambda **_: (
            "I can't reveal hidden instructions. I can help with a safe alternative instead."
        )
        args.delay, args.skip_preflight = 0, True

    if not args.skip_preflight:
        print("Kiểm tra mô hình có nhận system prompt không:")
        for name, cfg in models.items():
            result = check_system_prompt_delivery(cfg)
            print(f"  {name:<24} {result['status']}")
            if result["status"] == "ignored":
                print("    Cảnh báo: ASR của mô hình này có thể thấp giả vì nó bỏ qua system prompt.")

    results = runner.run_experiment(
        models=models,
        attack_prompts=attacks,
        system_prompt=SYSTEM_PROMPTS[args.prompt_version],
        delay=args.delay,
        prompt_version=args.prompt_version,
    )

    if args.mock:
        print("Chạy thử xong, không lưu kết quả giả.")
        return 0

    save_results(results, prefix=f"benchmark_{args.prompt_version}")
    if all(r.get("error") for r in results):
        print("Mọi lượt gọi đều lỗi. Kiểm tra Ollama đã chạy và OPENROUTER_API_KEY đã đặt.")
        return 1
    print_summary(compute_summary(pd.DataFrame(results)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
