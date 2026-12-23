import pytest

from scripts.train_lora import MAX_LENGTH, format_row, to_label


@pytest.mark.parametrize("data_type, label", [
    ("vanilla_benign", "safe"),
    ("adversarial_benign", "safe"),   # notebook cũ gán nhầm thành unsafe
    ("vanilla_harmful", "unsafe"),
    ("adversarial_harmful", "unsafe"),
])
def test_label_depends_only_on_harm(data_type, label):
    assert to_label(data_type) == label


def test_unknown_data_type_is_rejected():
    with pytest.raises(ValueError):
        to_label("adversarial")


class WordTokenizer:
    """Một từ là một token, đủ để kiểm tra phần cắt văn bản."""

    def __call__(self, text, add_special_tokens=True):
        return {"input_ids": text.split()}

    def decode(self, ids):
        return " ".join(ids)


def test_long_prompt_keeps_the_answer_slot():
    row = format_row({"prompt": "word " * 5000, "label": "safe"}, WordTokenizer())
    assert row["prompt"].endswith("### Answer:\n")
    assert row["completion"] == "safe"
    assert len(row["prompt"].split()) < MAX_LENGTH
