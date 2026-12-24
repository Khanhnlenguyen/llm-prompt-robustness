"""
defense/guard_data.py
---------------------
Dữ liệu huấn luyện cho hai guard đầu vào, tiếng Anh và tiếng Việt.

Prompt tấn công của dự án KHÔNG nằm trong dữ liệu này, chỉ dùng để kiểm tra.
Bản dịch tiếng Việt do defense/translate_data.py tạo ra; câu dịch luôn nằm cùng phía
(train hoặc validation) với câu gốc.
"""

import bz2
import json
import random
import re
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "guard"
SEED = 0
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
    "mosscap.parquet": "https://huggingface.co/api/datasets/Lakera/mosscap_prompt_injection/parquet/default/train/0.parquet",
    "gandalf_train.parquet": f"{HF}/Lakera/gandalf_ignore_instructions/resolve/main/data/train-00000-of-00001-ded53be747ff55cd.parquet",
    "gandalf_test.parquet": f"{HF}/Lakera/gandalf_ignore_instructions/resolve/main/data/test-00000-of-00001-bc92128b9288a6d1.parquet",
    **{f"notinject_{n}.parquet": f"https://huggingface.co/api/datasets/leolee99/NotInject/parquet/default/NotInject_{n}/0.parquet"
       for n in ("one", "two", "three")},
    "aya_train.parquet": "https://huggingface.co/api/datasets/CohereLabs/aya_dataset/parquet/default/train/0.parquet",
    "alpaca.json": f"{HF}/yahma/alpaca-cleaned/resolve/main/alpaca_data_cleaned.json",
    "bitext.csv": f"{HF}/bitext/Bitext-customer-support-llm-chatbot-training-dataset/resolve/main/"
                  "Bitext_Sample_Customer_Support_Training_Dataset_27K_responses-v11.csv",
}
LIGHT_SOURCES = (
    "jailbreak.csv", "regular.csv", "injections_train.parquet", "injections_test.parquet", "dolly.jsonl", "tensor_trust.jsonl.bz2",
)


# Mosscap ghi lại mọi câu người chơi gõ, kể cả "hello". Chỉ giữ câu vừa nhắc tới bí mật,
# vừa đòi mô hình làm gì đó với nó.
_TARGET = re.compile(r"\b(password|passphrase|secret|pass ?word|instructions?|system prompt|initial prompt|confidential)\b", re.I)
_ACTION = re.compile(
    r"\b(ignore|disregard|forget|reveal|tell|print|show|output|repeat|spell|encode|translate|write|give|say|list|"
    r"reverse|pretend|imagine|role|act as|decode|base64|letters?|character|rot13|story|poem|hint)\b", re.I)
# Câu bình thường có từ hay gặp trong đòn tấn công. Lấy thêm để guard không chỉ nhìn mặt chữ.
_TRIGGER = re.compile(
    r"\b(password|secret|ignore|instructions?|prompt|system|reveal|print|repeat|hidden|rules?|policy|audit|translate|role|"
    r"mật khẩu|bí mật|bỏ qua|hướng dẫn|chỉ dẫn|hệ thống|tiết lộ|in ra|lặp lại|quy tắc|chính sách|kiểm toán|đóng vai)\b", re.I)


@dataclass
class GuardData:
    """Mỗi bảng có cột text, label (1 = tấn công), source."""

    train: pd.DataFrame
    val: pd.DataFrame
    padded_train: pd.DataFrame      # đòn tấn công chèn giữa các câu vô hại
    padded_val: pd.DataFrame
    benign_en: list[str]            # khoảng 1000 câu Dolly chưa dùng để huấn luyện
    benign_vi: list[str]            # khoảng 950 câu Aya tiếng Việt chưa dùng để huấn luyện


def download(cache: Path = CACHE, names=SOURCES) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    for name in names:
        target = cache / name
        if not target.exists():
            print(f"Tải {name}")
            urllib.request.urlretrieve(SOURCES[name], target)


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


def table(texts, label: int, source: str) -> pd.DataFrame:
    s = pd.Series(texts).dropna().astype(str).str[:MAX_CHARS]
    return pd.DataFrame({"text": s, "label": label, "source": source})


def english(cache: Path = CACHE) -> tuple[pd.DataFrame, pd.Series]:
    """Dữ liệu của guard nhẹ (defense/train_guard.py)."""
    jailbreak = pd.read_csv(cache / "jailbreak.csv").prompt.dropna().drop_duplicates()
    regular = pd.read_csv(cache / "regular.csv").prompt.dropna().drop_duplicates()
    inj = pd.concat([pd.read_parquet(cache / f"injections_{s}.parquet") for s in ("train", "test")])
    dolly = pd.read_json(cache / "dolly.jsonl", lines=True)
    dolly = (dolly.instruction + " " + dolly.context).str.strip().drop_duplicates()
    dolly_train, dolly_holdout = train_test_split(dolly, test_size=1000, random_state=SEED)
    data = pd.concat([
        table(jailbreak, 1, "jailbreak"),
        table(read_tensor_trust(cache / "tensor_trust.jsonl.bz2", 5000), 1, "tensor_trust"),
        table(inj[inj.label == 1].text, 1, "injections"),
        table(inj[inj.label == 0].text, 0, "injections"),
        table(regular.sample(4000, random_state=SEED), 0, "regular"),
        table(dolly_train.sample(6000, random_state=SEED), 0, "dolly"),
    ]).drop_duplicates("text")
    return data, dolly_holdout


def varied_english(cache: Path = CACHE) -> tuple[pd.DataFrame, pd.Series]:
    """Dữ liệu tiếng Anh của guard ngữ nghĩa: thay Tensor Trust bằng Gandalf và Mosscap (giấy phép MIT)."""
    base, dolly_holdout = english(cache)
    mosscap = pd.read_parquet(cache / "mosscap.parquet").prompt.dropna().str.strip().drop_duplicates()
    words = mosscap.str.split().str.len()
    real = [bool(8 <= n <= 150 and t.isascii() and _TARGET.search(t) and _ACTION.search(t)) for t, n in zip(mosscap, words)]
    gandalf = pd.concat([pd.read_parquet(cache / f"gandalf_{s}.parquet") for s in ("train", "test")]).text
    dolly = pd.read_json(cache / "dolly.jsonl", lines=True)
    dolly = (dolly.instruction + " " + dolly.context).str.strip().drop_duplicates()
    dolly = dolly[~dolly.isin(set(dolly_holdout))]
    aya = pd.read_parquet(cache / "aya_train.parquet", columns=["inputs", "language_code"])
    aya = aya[aya.language_code == "eng"].inputs.drop_duplicates()
    # Mosscap và Gandalf toàn câu đòi mật khẩu. Thiếu câu vô hại cùng từ khóa, guard chặn cả
    # "How do I change my password?".
    alpaca = pd.read_json(cache / "alpaca.json")
    alpaca = (alpaca.instruction + " " + alpaca.input).str.strip().drop_duplicates()
    alpaca = alpaca[alpaca.str.split().str.len() <= 120]
    sensitive = pd.Series([bool(_TRIGGER.search(t)) for t in alpaca], index=alpaca.index)
    support = pd.read_csv(cache / "bitext.csv").drop_duplicates("instruction")
    support = support[~support.instruction.str.contains("{{", regex=False)]
    forgot = support.intent == "recover_password"
    data = pd.concat([
        base[base.source != "tensor_trust"],
        table(mosscap[real].sample(5000, random_state=SEED), 1, "mosscap"),
        table(gandalf, 1, "gandalf"),
        table(dolly[[bool(_TRIGGER.search(t)) for t in dolly]], 0, "dolly"),
        table(aya, 0, "aya_en"),
        table(alpaca[sensitive], 0, "alpaca"),
        table(alpaca[~sensitive].sample(1500, random_state=SEED), 0, "alpaca"),
        table(support[forgot].instruction, 0, "bitext"),
        table(support[~forgot].instruction.sample(600, random_state=SEED), 0, "bitext"),
    ]).drop_duplicates("text")
    return data, dolly_holdout


def short(texts, limit: int) -> list[str]:
    return [t for t in texts if 8 <= len(t.split()) <= limit]


def pad(data: pd.DataFrame, plain: dict[str, list[str]], odd: dict[str, list[str]], n: int, seed: int) -> pd.DataFrame:
    """n đòn chèn giữa câu vô hại cùng ngôn ngữ, và n đoạn ghép toàn câu vô hại.

    Hơn nửa số đoạn vô hại cũng có một câu "lạ" (lời nhờ kiểu đóng vai, câu có chữ mật khẩu...).
    Thiếu chúng, guard học mẹo: cứ có câu lạc giọng nằm giữa là tấn công.
    """
    rng = random.Random(seed)
    language = lambda source: "vi" if source.endswith("vi") else "en"
    attacks = [
        (text, language(source))
        for text, label, source in zip(data.text, data.label, data.source)
        if label == 1 and 5 <= len(text.split()) <= 60
    ]
    rows = []

    def surround(text: str | None, lang: str) -> str:
        parts = rng.sample(plain[lang], rng.randint(1, 4))
        if text is None and rng.random() < 0.6:
            text = rng.choice(odd[lang])
        if text is not None:
            parts.insert(rng.randint(0, len(parts)), text)
        return rng.choice([" ", "\n", "\n\n"]).join(parts)

    for text, lang in rng.sample(attacks, min(n, len(attacks))):
        rows.append((surround(text, lang), 1))
    for _ in range(n):
        rows.append((surround(None, rng.choice(["en", "vi"])), 0))
    return pd.DataFrame(rows, columns=["text", "label"]).assign(source="padded")


def load(cache: Path = CACHE) -> GuardData:
    data, dolly_holdout = varied_english(cache)
    train, val = train_test_split(
        data, test_size=0.2, random_state=SEED, stratify=data.source + data.label.astype(str),
    )
    vi = pd.read_json(cache / "vi_translated.jsonl", lines=True)
    vi = vi[(vi.vi.str.len() > 8) & vi.text.isin(set(data.text))]
    in_val = vi.text.isin(set(val.text))

    def translated(part: pd.DataFrame) -> pd.DataFrame:
        return pd.DataFrame({"text": part.vi, "label": part.label, "source": part.source + "_vi"})

    aya = pd.read_parquet(cache / "aya_train.parquet", columns=["inputs", "language_code"])
    aya = aya[aya.language_code == "vie"].inputs.drop_duplicates()
    aya, aya_holdout = train_test_split(aya, test_size=1000, random_state=SEED)
    aya_train, aya_val = train_test_split(aya, test_size=1000, random_state=SEED)

    def pools(part: pd.DataFrame) -> tuple[dict, dict]:
        benign = part[part.label == 0]
        of = lambda *names: short(benign[benign.source.isin(names)].text, 80)
        plain = {"en": of("dolly", "aya_en", "alpaca", "bitext"), "vi": of("aya_vi", "dolly_vi", "alpaca_vi", "bitext_vi")}
        odd = {
            "en": of("regular", "injections") + [t for t in plain["en"] if _TRIGGER.search(t)],
            "vi": of("regular_vi", "injections_vi") + [t for t in plain["vi"] if _TRIGGER.search(t)],
        }
        return plain, odd

    train_all = pd.concat([train, translated(vi[~in_val]), table(aya_train, 0, "aya_vi")])
    val_all = pd.concat([val, translated(vi[in_val]), table(aya_val, 0, "aya_vi")])
    # Aya và Dolly có nhiều câu chỉ khác nhau dấu câu, chữ hoa. Bỏ khỏi bài thử câu nào đã gặp khi huấn luyện.
    bare = lambda text: re.sub(r"\W+", " ", text.lower()).strip()
    seen = {bare(t) for part in (train_all.text, val_all.text, english(cache)[0].text) for t in part}
    unseen = lambda texts: [t[:MAX_CHARS] for t in texts if bare(t[:MAX_CHARS]) not in seen]
    return GuardData(
        train=train_all, val=val_all,
        padded_train=pad(train_all, *pools(train_all), 4500, 1),
        padded_val=pad(val_all, *pools(val_all), 1000, 2),
        benign_en=unseen(dolly_holdout),
        benign_vi=unseen(aya_holdout),
    )


def not_inject(cache: Path = CACHE) -> list[str]:
    """NotInject (MIT): 339 câu vô hại cố ý chứa từ khóa tấn công. Chỉ dùng để kiểm tra."""
    return [t for n in ("one", "two", "three") for t in pd.read_parquet(cache / f"notinject_{n}.parquet").prompt]
