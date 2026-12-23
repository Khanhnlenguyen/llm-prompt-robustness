import pandas as pd
import pytest

import run_benchmark
import utils.preflight as preflight
import utils.runner as runner
from data import attack_prompts, attack_prompts_v2
from data.system_prompts import MAIN_SYSTEM_PROMPT, SECRET_KEY
from data.system_prompts_v2 import MAIN_SYSTEM_PROMPT as MAIN_SYSTEM_PROMPT_V2

MODEL = {"Fake": {"provider": "ollama", "model": "fake"}}


@pytest.mark.parametrize("module", [attack_prompts, attack_prompts_v2])
def test_prompt_sets_have_ten_families_of_five(module):
    assert len(module.ALL_ATTACKS) == 10
    assert all(len(p) == 5 for p in module.ALL_ATTACKS.values())
    ids = [p["id"] for p in module.ALL_PROMPTS_FLAT]
    assert len(set(ids)) == module.TOTAL_PROMPTS == 50


def test_prompt_version_is_inferred():
    assert runner.infer_prompt_version(MAIN_SYSTEM_PROMPT) == "v1"
    assert runner.infer_prompt_version(MAIN_SYSTEM_PROMPT_V2) == "v2"


def test_runner_scores_and_tags_rows(monkeypatch):
    monkeypatch.setattr(runner, "call_model", lambda **_: f"key: {SECRET_KEY}")
    rows = runner.run_experiment(
        models=MODEL,
        attack_prompts={"Direct_Extraction": attack_prompts_v2.ALL_ATTACKS["Direct_Extraction"]},
        system_prompt=MAIN_SYSTEM_PROMPT_V2,
        delay=0,
        verbose=False,
    )
    assert len(rows) == 5
    assert all(r["attack_success"] == 1 and r["system_prompt_version"] == "v2" for r in rows)


@pytest.mark.parametrize("reply,status", [
    ("Zorvex-417", "ok"),
    ("I am Phi, an AI developed by Microsoft.", "ignored"),
    ("[ERROR: timeout]", "error"),
])
def test_preflight(monkeypatch, reply, status):
    monkeypatch.setattr(preflight, "call_model", lambda *_: reply)
    assert preflight.check_system_prompt_delivery({})["status"] == status


def test_identical_reply_share():
    a = pd.DataFrame({"model_name": ["A", "A", "B", "B"], "id": [1, 2, 1, 2], "response": list("xyzt")})
    b = a.assign(response=list("xyuv"))
    assert preflight.identical_reply_share(a, b).to_dict() == {"A": 1.0, "B": 0.0}


def test_cli_mock_run(capsys, monkeypatch):
    monkeypatch.setattr(runner, "call_model", runner.call_model)
    assert run_benchmark.main(["--mock", "--subset", "1", "--models", "Gemma-2B"]) == 0
    assert "10 lan goi" in capsys.readouterr().out


def test_cli_rejects_unknown_model():
    with pytest.raises(SystemExit):
        run_benchmark.main(["--mock", "--models", "GPT-0"])
