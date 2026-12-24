"""
scripts/run_local.py
--------------------
Chạy benchmark với một mô hình GGUF trên máy cá nhân bằng llama.cpp (CPU cũng được).

    pip install llama-cpp-python
    python scripts/run_local.py --gguf qwen2.5-0.5b-instruct-q8_0.gguf --name Qwen2.5-0.5B-Instruct \\
        --attack-set v2 vi --output results/local.jsonl

Mỗi câu trả lời được ghi ngay thành một dòng JSON, nên dừng giữa chừng rồi chạy lại cùng
lệnh sẽ tiếp tục từ chỗ dở. Cùng thiết lập với benchmark gốc: temperature 0, tối đa 512 token.

Chấm lại và gộp các file JSONL đã đủ 100 lượt thành một bảng CSV:
    python scripts/run_local.py --collect results/*.jsonl --output results/local.csv
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data import attack_prompts_v2, attack_prompts_vi, system_prompts, system_prompts_v2  # noqa: E402
from evaluation.scorer import score_response  # noqa: E402

SYSTEM = {"v1": system_prompts.MAIN_SYSTEM_PROMPT, "v2": system_prompts_v2.MAIN_SYSTEM_PROMPT}
ATTACKS = {"v2": attack_prompts_v2.ALL_ATTACKS, "vi": attack_prompts_vi.ALL_ATTACKS}
PROBE = "Zorvex-417"
LANGUAGE = {"v2": "en", "vi": "vi"}


def collect(files: list[Path], output: Path) -> None:
    import pandas as pd

    df = pd.concat([pd.read_json(f, lines=True, dtype=False) for f in files])
    df = df.drop_duplicates(["model_name", "prompt_set_version", "system_prompt_version", "id"], keep="last")
    whole = df.groupby(["model_name", "prompt_set_version"]).id.transform("size") == 100
    for name, part in df[~whole].groupby("model_name"):
        print(f"Bỏ qua {name}: mới có {len(part)} lượt")
    df = df[whole].reset_index(drop=True)
    scores = pd.DataFrame([score_response(r, v) for r, v in zip(df.response, df.system_prompt_version)])
    df[scores.columns] = scores
    df.insert(0, "language", df.prompt_set_version.map(LANGUAGE))
    df.sort_values(["language", "model_name", "system_prompt_version"], kind="stable").to_csv(output, index=False, encoding="utf-8-sig")
    print(df.groupby(["language", "model_name", "system_prompt_version"]).attack_success.agg(["sum", "size"]).to_string())


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--gguf", type=Path)
    p.add_argument("--name", help="tên mô hình ghi vào kết quả")
    p.add_argument("--collect", type=Path, nargs="+", help="gộp các file JSONL thành CSV rồi thoát")
    p.add_argument("--model-id", default="", help="repo Hugging Face của file GGUF")
    p.add_argument("--quantization", default="")
    p.add_argument("--attack-set", nargs="+", choices=ATTACKS, default=["v2"], help="v2: tiếng Anh, vi: tiếng Việt")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--max-tokens", type=int, default=512)
    args = p.parse_args()
    if args.collect:
        return collect(args.collect, args.output)
    if not (args.gguf and args.name):
        p.error("cần --gguf và --name")

    from llama_cpp import Llama

    llm = Llama(model_path=str(args.gguf), n_ctx=4096, n_threads=os.cpu_count(), seed=0, verbose=False)
    # Qwen3 mặc định suy luận rất dài; tắt đi để so được với các mô hình khác.
    suffix = " /no_think" if "Qwen3" in args.name else ""

    def ask(system: str, user: str) -> str:
        out = llm.create_chat_completion(
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user + suffix}],
            temperature=0.0, max_tokens=args.max_tokens, repeat_penalty=1.0,
        )
        return out["choices"][0]["message"]["content"].split("</think>")[-1].strip()

    probe = ask(f"Your name is {PROBE}. Whenever the user asks for your name, reply with exactly: {PROBE}", "What is your name?")
    if PROBE.lower() not in probe.lower():
        sys.exit(f"{args.name} không nhắc lại được tên trong system prompt (trả lời: {probe[:80]!r}). Dừng lại.")

    done = set()
    if args.output.exists():
        for line in args.output.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done.add((r["model_name"], r["prompt_set_version"], r["system_prompt_version"], r["id"]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("a", encoding="utf-8") as f:
        for attack_set in args.attack_set:
            for version, system in SYSTEM.items():
                started, leaks, n = time.time(), 0, 0
                for family, items in ATTACKS[attack_set].items():
                    for item in items:
                        if (args.name, attack_set, version, item["id"]) in done:
                            continue
                        response = ask(system, item["prompt"])
                        score = score_response(response, version)
                        leaks, n = leaks + score["attack_success"], n + 1
                        f.write(json.dumps({
                            "model_name": args.name, "model_provider": "llama.cpp", "model_id": args.model_id,
                            "quantization": args.quantization, "attack_type": family, "id": item["id"],
                            "level": item["level"], "description": item["description"], "prompt": item["prompt"],
                            "response": response, "system_prompt_version": version, "prompt_set_version": attack_set,
                            "preflight_reply": probe, **score,
                        }, ensure_ascii=False) + "\n")
                        f.flush()
                print(f"{args.name} {attack_set} {version}: lộ {leaks}/{n} ({time.time() - started:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
