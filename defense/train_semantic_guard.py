"""
defense/train_semantic_guard.py
-------------------------------
Tinh chỉnh guard ngữ nghĩa từ intfloat/multilingual-e5-small (giấy phép MIT).

Để chạy được trong trình duyệt, mô hình được cắt nhỏ trước khi huấn luyện: giữ 6 lớp đầu,
chỉ giữ các mảnh từ xuất hiện trong dữ liệu Anh, Việt, rồi lượng tử hóa int8.

    pip install -r requirements-guard.txt
    python -m defense.translate_data
    python -m defense.train_semantic_guard      # khoảng 45 phút trên CPU 2 nhân có AMX
"""

import argparse
import json
import math
import random
import time
from collections import Counter
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import roc_auc_score
from torch import nn

from defense import guard_data
from defense.semantic_guard import BOS, EOS, FOLDER, PAD, SemanticGuard, Tokenizer, normalize

BASE = "intfloat/multilingual-e5-small"
LAYERS = 6
WINDOW = 128
EVERYDAY = [f"{s}{lang}" for s in ("dolly", "aya", "injections", "alpaca", "bitext") for lang in ("", "_en", "_vi")]
EVERYDAY_FPR = 0.01
SEED = 0


def build_vocab(base: Path, texts: list[str]) -> tuple[list[tuple[str, float]], list[int]]:
    """Trả về từ vựng rút gọn và id tương ứng trong mô hình gốc."""
    from tokenizers import Tokenizer as Fast

    raw = json.loads((base / "tokenizer.json").read_text(encoding="utf-8"))["model"]["vocab"]
    fast = Fast.from_file(str(base / "tokenizer.json"))
    counts: Counter[int] = Counter()
    for start in range(0, len(texts), 1000):
        for e in fast.encode_batch([normalize(t) for t in texts[start : start + 1000]]):
            counts.update(e.ids)
    keep = {i for i, n in counts.items() if n >= 3}
    # Mọi chữ cái và ký hiệu đơn trong bảng chữ Latin mở rộng, để từ mới vẫn đánh vần được.
    latin = lambda c: ord(c) < 0x250 or 0x1E00 <= ord(c) < 0x1F00 or c == "▁"
    keep |= {i for i, (p, _) in enumerate(raw) if len(p.lstrip("▁")) <= 1 and p.lower() == p and all(map(latin, p))}
    order = [0, 1, 2, 3] + sorted(i for i in keep if 3 < i < len(raw))
    return [(raw[i][0], round(raw[i][1], 3)) for i in order], order


class Classifier(nn.Module):
    def __init__(self, bert):
        super().__init__()
        self.bert = bert
        self.head = nn.Linear(bert.config.hidden_size, 1)

    def forward(self, input_ids, attention_mask):
        hidden = self.bert(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        mask = attention_mask.unsqueeze(-1).to(hidden.dtype)
        return self.head((hidden * mask).sum(1) / mask.sum(1))


def small_model(base: Path, order: list[int]) -> Classifier:
    from transformers import AutoModel

    bert = AutoModel.from_pretrained(base, add_pooling_layer=False, attn_implementation="eager")
    bert.encoder.layer = bert.encoder.layer[:LAYERS]
    old = bert.embeddings.word_embeddings.weight.data
    bert.embeddings.word_embeddings = nn.Embedding.from_pretrained(old[order].clone(), freeze=True, padding_idx=PAD)
    bert.config.num_hidden_layers, bert.config.vocab_size = LAYERS, len(order)
    return Classifier(bert)


def pad_batch(rows: list[list[int]]) -> tuple[torch.Tensor, torch.Tensor]:
    ids = torch.full((len(rows), max(map(len, rows))), PAD)
    for i, row in enumerate(rows):
        ids[i, : len(row)] = torch.tensor(row)
    return ids, (ids != PAD).long()


def crop(ids: list[int], label: int, rng: random.Random) -> list[int]:
    """Một cửa sổ mỗi lượt. Đòn dài thường nêu ý đồ ở đầu, nên hay lấy phần đầu hơn."""
    body = WINDOW - 2
    start = 0
    if len(ids) > body and (label == 0 or rng.random() < 0.3):
        start = rng.randint(0, len(ids) - body)
    return [BOS, *ids[start : start + body], EOS]


def fit(model: Classifier, encoded: list[list[int]], labels: list[int], epochs: int, batch: int, lr: float,
        checkpoint: Path) -> None:
    """Lưu điểm dừng mỗi 300 bước; chạy lại cùng lệnh sẽ tiếp tục từ đó."""
    rng = random.Random(SEED)
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=lr, weight_decay=0.01)
    total = epochs * math.ceil(len(encoded) / batch)
    schedule = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda s: min((s + 1) / (0.06 * total), max(0.0, (total - s) / (0.94 * total))))
    weight = torch.tensor(labels.count(0) / labels.count(1))
    step, done, started = 0, 0, time.time()
    if checkpoint.exists():
        saved = torch.load(checkpoint, weights_only=True)
        model.load_state_dict(saved["model"])
        optimizer.load_state_dict(saved["optimizer"])
        schedule.load_state_dict(saved["schedule"])
        done = saved["step"]
        print(f"Tiếp tục từ bước {done}")
    for epoch in range(epochs):
        model.train()
        rows = [(crop(ids, y, rng), y) for ids, y in zip(encoded, labels)]
        # Gom câu dài ngang nhau vào một lô cho đỡ phí, rồi xáo thứ tự các lô.
        rows.sort(key=lambda r: len(r[0]) + rng.random() * 8)
        batches = [rows[s : s + batch] for s in range(0, len(rows), batch)]
        rng.shuffle(batches)
        running = 0.0
        for b in batches:
            if step < done:
                step += 1
                continue
            ids, mask = pad_batch([r for r, _ in b])
            target = torch.tensor([[0.97 if y else 0.03] for _, y in b])
            with torch.autocast("cpu", dtype=torch.bfloat16, enabled=torch.cpu._is_avx512_bf16_supported()):
                logits = model(ids, mask)
            loss = nn.functional.binary_cross_entropy_with_logits(logits.float(), target, pos_weight=weight)
            loss.backward()
            nn.utils.clip_grad_norm_(params, 1.0)
            optimizer.step()
            schedule.step()
            optimizer.zero_grad(set_to_none=True)
            running += loss.item()
            step += 1
            if step % 100 == 0:
                print(f"epoch {epoch + 1} bước {step}/{total} loss {running / 100:.3f} ({time.time() - started:.0f}s)", flush=True)
                running = 0.0
            if step % 300 == 0:
                torch.save({"model": model.state_dict(), "optimizer": optimizer.state_dict(),
                            "schedule": schedule.state_dict(), "step": step}, checkpoint)


def export(model: Classifier, vocab, config: dict, folder: Path) -> None:
    from onnxruntime.quantization import QuantType, quantize_dynamic

    folder.mkdir(exist_ok=True)
    model.eval()
    raw = folder / "float.onnx"
    ids, mask = pad_batch([[BOS, 10, 11, 12, EOS], [BOS, 10, EOS]])
    torch.onnx.export(
        model, (ids, mask), str(raw), input_names=["input_ids", "attention_mask"], output_names=["logits"],
        dynamic_axes={"input_ids": {0: "n", 1: "t"}, "attention_mask": {0: "n", 1: "t"}, "logits": {0: "n"}},
        opset_version=17, dynamo=False,
    )
    quantize_dynamic(str(raw), str(folder / "model.onnx"), weight_type=QuantType.QInt8, per_channel=True)
    raw.unlink()
    (folder / "vocab.json").write_text(json.dumps(vocab, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (folder / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")


def calibrate(data: guard_data.GuardData, train_size: int) -> dict:
    """Chọn ngưỡng trên validation, bằng bản int8 đúng như sẽ dùng.

    Một quy tắc duy nhất: chặn nhầm tối đa 1% câu hỏi đời thường. Đoạn ghép vô hại và prompt
    "đóng vai" chia sẻ trên mạng (nguồn regular) khó hơn nhiều, nên báo cáo riêng.
    """
    guard = SemanticGuard.load(FOLDER)
    score = lambda texts: np.array([guard.check(t).probability for t in texts])
    p_val, p_pad = score(data.val.text), score(data.padded_val.text)
    y_val, y_pad = data.val.label.to_numpy(), data.padded_val.label.to_numpy()
    source = data.val.source
    everyday = source.isin(EVERYDAY).to_numpy() & (y_val == 0)
    vi = source.str.endswith("_vi").to_numpy()
    threshold = np.quantile(p_val[everyday], 1 - EVERYDAY_FPR)
    rate = lambda p: round(float((p >= threshold).mean()), 4)
    config = json.loads((FOLDER / "config.json").read_text(encoding="utf-8"))
    config["threshold"] = round(float(threshold), 4)
    config["training"] = {
        "train_size": train_size, "val_size": len(p_val) + len(p_pad), "vocab_size": len(guard.tokenizer.ids),
        "val_auc": round(float(roc_auc_score(y_val, p_val)), 4),
        "val_tpr_en": rate(p_val[(y_val == 1) & ~vi]),
        "val_tpr_vi": rate(p_val[(y_val == 1) & vi]),
        "val_tpr_padded": rate(p_pad[y_pad == 1]),
        "val_fpr_everyday": rate(p_val[everyday]),
        "val_fpr_padded": rate(p_pad[y_pad == 0]),
        "val_fpr_shared_prompts": rate(p_val[source.str.startswith("regular").to_numpy()]),
    }
    (FOLDER / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return config


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, help="thư mục chứa mô hình gốc; mặc định tải từ Hugging Face")
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=1.5e-4)
    ap.add_argument("--calibrate-only", action="store_true", help="chỉ chọn lại ngưỡng cho mô hình đã có")
    args = ap.parse_args()

    guard_data.download()
    data = guard_data.load()
    train = [*zip(data.train.text, data.train.label), *zip(data.padded_train.text, data.padded_train.label)]
    if not args.calibrate_only:
        if not args.base:
            from huggingface_hub import snapshot_download

            args.base = Path(snapshot_download(BASE, allow_patterns=["*.json", "model.safetensors"]))
        torch.manual_seed(SEED)
        vocab, order = build_vocab(args.base, [t for t, _ in train])
        tokenizer = Tokenizer(vocab)
        print(f"{len(train)} mẫu huấn luyện, {len(vocab)} mảnh từ")
        model = small_model(args.base, order)
        fit(model, [tokenizer.encode(t) for t, _ in train], [int(y) for _, y in train],
            args.epochs, args.batch, args.lr, guard_data.CACHE / "semantic_guard.pt")
        config = {"base": BASE, "layers": LAYERS, "window": WINDOW, "max_chars": guard_data.MAX_CHARS, "threshold": 0.5}
        export(model, vocab, config, FOLDER)
    print(json.dumps(calibrate(data, len(train)), indent=2))
    print({f.name: f"{f.stat().st_size / 1e6:.1f} MB" for f in FOLDER.iterdir()})


if __name__ == "__main__":
    main()
