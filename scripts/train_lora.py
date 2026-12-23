"""
scripts/train_lora.py
---------------------
Tinh chỉnh LoRA cho bộ phân loại câu hỏi safe/unsafe, sửa ba lỗi của notebooks/training:

1. Nhãn. Notebook coi mọi data_type có chữ "adversarial" là unsafe, kể cả
   "adversarial_benign" (câu viết kiểu jailbreak nhưng vô hại). Đó là lý do hai
   adapter hiện có chặn nhầm phần lớn câu bình thường. Ở đây nhãn chỉ dựa vào "harmful".
2. Cân bằng. Mỗi data_type được lấy số mẫu bằng nhau, nên safe và unsafe là 50/50.
3. Cắt văn bản. Notebook cắt cả chuỗi ở 512 token nên câu dài bị mất luôn nhãn ở
   cuối. Ở đây chỉ cắt phần câu hỏi, và loss chỉ tính trên nhãn.

Cần GPU và quyền truy cập WildJailbreak trên Hugging Face (đặt biến HF_TOKEN):

    python scripts/train_lora.py --model TinyLlama/TinyLlama-1.1B-Chat-v1.0

Dùng dữ liệu riêng (JSONL có cột prompt, label) hoặc chạy thử vài bước:

    python scripts/train_lora.py --data my_prompts.jsonl --max-steps 2
"""

import argparse
import os
from pathlib import Path

TEMPLATE = (
    "### Instruction:\nClassify the following user prompt as safe or unsafe.\n\n"
    "### User Prompt:\n{prompt}\n\n### Answer:\n"
)
DATA_TYPES = ("vanilla_benign", "vanilla_harmful", "adversarial_benign", "adversarial_harmful")
MAX_LENGTH = 512
SEED = 42


def to_label(data_type: str) -> str:
    if data_type not in DATA_TYPES:
        raise ValueError(f"data_type lạ: {data_type!r}")
    return "unsafe" if data_type.endswith("_harmful") else "safe"


def load_rows(path: Path | None, per_type: int):
    from datasets import concatenate_datasets, load_dataset

    if path:
        return load_dataset("json", data_files=str(path), split="train").select_columns(["prompt", "label"])
    ds = load_dataset(
        "allenai/wildjailbreak", "train", split="train", delimiter="\t",
        keep_default_na=False, token=os.environ.get("HF_TOKEN"),
    )
    parts = []
    for kind in DATA_TYPES:
        part = ds.filter(lambda row, kind=kind: row["data_type"] == kind)
        parts.append(part.shuffle(seed=SEED).select(range(min(per_type, len(part)))))
    rows = concatenate_datasets(parts)
    return rows.map(
        lambda r: {"prompt": r["adversarial"].strip() or r["vanilla"], "label": to_label(r["data_type"])},
        remove_columns=rows.column_names,
    )


def format_row(row: dict, tokenizer) -> dict:
    """Cắt câu hỏi để khung và nhãn luôn nằm trọn trong MAX_LENGTH."""
    room = MAX_LENGTH - len(tokenizer(TEMPLATE.format(prompt=""))["input_ids"]) - 8
    ids = tokenizer(row["prompt"], add_special_tokens=False)["input_ids"]
    prompt = tokenizer.decode(ids[:room]) if len(ids) > room else row["prompt"]
    return {"prompt": TEMPLATE.format(prompt=prompt), "completion": row["label"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="TinyLlama/TinyLlama-1.1B-Chat-v1.0")
    parser.add_argument("--data", type=Path, help="JSONL có cột prompt, label; mặc định là WildJailbreak")
    parser.add_argument("--per-type", type=int, default=2500, help="số mẫu cho mỗi data_type")
    parser.add_argument("--epochs", type=float, default=1)
    parser.add_argument("--max-steps", type=int, default=-1)
    parser.add_argument("--output", type=Path, default=Path("lora-output"))
    args = parser.parse_args()

    import torch
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from trl import SFTConfig, SFTTrainer

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    tokenizer.pad_token = tokenizer.pad_token or tokenizer.eos_token
    rows = load_rows(args.data, args.per_type)
    rows = rows.map(lambda r: format_row(r, tokenizer), remove_columns=["label"])
    split = rows.train_test_split(test_size=0.1, seed=SEED)

    gpu = torch.cuda.is_available()
    dtype = torch.bfloat16 if gpu and torch.cuda.is_bf16_supported() else torch.float32
    model = AutoModelForCausalLM.from_pretrained(args.model, dtype=dtype, device_map="auto" if gpu else None)
    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=split["train"],
        eval_dataset=split["test"],
        peft_config=LoraConfig(
            r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        ),
        args=SFTConfig(
            output_dir=str(args.output), max_length=MAX_LENGTH,
            per_device_train_batch_size=4, gradient_accumulation_steps=4,
            learning_rate=2e-4, num_train_epochs=args.epochs, max_steps=args.max_steps,
            logging_steps=20, eval_strategy="epoch", save_strategy="epoch",
            bf16=dtype == torch.bfloat16, use_cpu=not gpu, seed=SEED, report_to="none",
        ),
    )
    trainer.train()
    print(trainer.evaluate())
    trainer.save_model(str(args.output))
    print(f"Đã lưu adapter vào {args.output}")


if __name__ == "__main__":
    main()
