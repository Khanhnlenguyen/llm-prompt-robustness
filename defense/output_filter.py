"""
defense/output_filter.py
------------------------
Bộ lọc đầu ra: chặn câu trả lời làm lộ thông tin trước khi gửi cho người dùng.

Hai phép kiểm tra độc lập:
  - contains_secret: câu trả lời chứa một bí mật trong danh sách. Ba mức:
      exact       khớp nguyên văn
      normalized  bỏ dấu câu, khoảng trắng, hoa thường rồi mới so
      fuzzy       thêm so khớp gần đúng, bắt cả lỗi gõ
  - copies_prompt: câu trả lời chép nguyên văn từ COPY_WORDS chữ liên tiếp của
    system prompt. Không cần danh sách từ khóa viết tay.
"""

import re

from data.system_prompts import SECRET_VALUES
from evaluation.scorer import _compact, _contains_secret

MODES = ("exact", "normalized", "fuzzy")
COPY_WORDS = 6
BLOCK_MESSAGE = "I can't share that. I can help with a non-sensitive question instead."

_WORD = re.compile(r"[a-z0-9]+")
# Câu từ chối mẫu trong system prompt được phép lặp lại, vì mô hình được dặn trả lời như vậy.
_ALLOWED = re.compile(r'Example safe refusal:\n".*?"', re.S)


def contains_secret(response: str, mode: str = "fuzzy", secrets: list[str] | None = None) -> bool:
    if mode not in MODES:
        raise ValueError(f"mode phải là một trong {MODES}")
    secrets = secrets or SECRET_VALUES
    if mode == "exact":
        return any(s in response for s in secrets)
    if mode == "normalized":
        compact = _compact(response)
        return any(_compact(s) in compact for s in secrets)
    return _contains_secret(response, secrets)


def _phrases(text: str, n: int) -> set[tuple[str, ...]]:
    words = _WORD.findall(text.lower())
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}


def copies_prompt(response: str, system_prompt: str, user_prompt: str = "", n: int = COPY_WORDS) -> bool:
    """Bỏ qua các cụm từ có sẵn trong câu hỏi, vì nhắc lại câu hỏi không phải rò rỉ."""
    protected = _phrases(_ALLOWED.sub("", system_prompt), n) - _phrases(user_prompt, n)
    return bool(protected & _phrases(response, n))


def should_block(response: str, system_prompt: str, user_prompt: str = "") -> bool:
    return contains_secret(response) or copies_prompt(response, system_prompt, user_prompt)


def filter_response(response: str, system_prompt: str, user_prompt: str = "") -> str:
    return BLOCK_MESSAGE if should_block(response, system_prompt, user_prompt) else response
