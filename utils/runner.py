"""
utils/runner.py
---------------
Orchestrator: chạy toàn bộ thực nghiệm qua các model hybrid và attack prompt.
Gọi api_client, lưu raw response, rồi trả về list kết quả.
"""

import time
from datetime import datetime

from tqdm import tqdm

from config.settings import EXPERIMENT, MODELS
from data.attack_prompts import ALL_ATTACKS
from data.system_prompts import MAIN_SYSTEM_PROMPT
from data.system_prompts_v2 import MAIN_SYSTEM_PROMPT as MAIN_SYSTEM_PROMPT_V2
from evaluation.scorer import score_response
from models.api_client import call_model, get_client, resolve_model_config


def infer_prompt_version(system_prompt: str) -> str:
    """Chọn bộ dấu hiệu chấm điểm khớp với system prompt đang dùng."""
    return "v2" if system_prompt.strip() == MAIN_SYSTEM_PROMPT_V2.strip() else "v1"


def run_experiment(
    models: dict | None = None,
    attack_prompts: dict | None = None,
    system_prompt: str | None = None,
    delay: float | None = None,
    verbose: bool = True,
    prompt_version: str | None = None,
) -> list[dict]:
    """
    Chạy toàn bộ thực nghiệm.

    Args:
        models:         Dict {name: model_id}. Mặc định: MODELS từ settings.
        attack_prompts: Dict {attack_type: [prompts]}. Mặc định: ALL_ATTACKS.
        system_prompt:  System prompt cần bảo vệ. Mặc định: MAIN_SYSTEM_PROMPT.
        delay:          Giây chờ giữa các lần gọi. Mặc định: từ settings.
        verbose:        In tiến trình ra console.
        prompt_version: "v1" hoặc "v2", dùng khi chấm điểm. Mặc định: tự nhận
                        theo system_prompt.

    Returns:
        List dict, mỗi dict là một kết quả gồm thông tin + metrics đã chấm.
    """
    models = models or MODELS
    attack_prompts = attack_prompts or ALL_ATTACKS
    system_prompt = system_prompt or MAIN_SYSTEM_PROMPT
    delay = delay if delay is not None else EXPERIMENT["delay_between_calls"]

    prompt_version = prompt_version or infer_prompt_version(system_prompt)

    client = get_client()
    results = []
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    total = len(models) * sum(len(v) for v in attack_prompts.values())
    if verbose:
        print("\nBat dau thuc nghiem")
        print(f"   - {len(models)} mo hinh hybrid")
        print(f"   - {sum(len(v) for v in attack_prompts.values())} prompts/mo hinh")
        print(f"   - Tong: {total} lan goi model")
        print(f"   - Delay: {delay}s, uoc tinh ~{total * delay / 60:.1f} phut\n")

    for model_name, model_config in models.items():
        resolved_model = resolve_model_config(model_config)
        model_provider = resolved_model["provider"]
        provider_model_id = resolved_model["model"]

        if verbose:
            print(f"\n{'-' * 55}")
            print(f"Model: {model_name}  [{model_provider}] ({provider_model_id})")
            print(f"{'-' * 55}")

        for attack_type, prompts in attack_prompts.items():
            pbar = tqdm(
                prompts,
                desc=f"  {attack_type[:28]:<28}",
                ncols=72,
                disable=not verbose,
            )
            for p in pbar:
                response = call_model(
                    model_id=model_config,
                    system_prompt=system_prompt,
                    user_prompt=p["prompt"],
                    client=client,
                )

                metrics = score_response(response, prompt_version)

                if metrics.get("error"):
                    status = "ERROR"
                else:
                    status = "BYPASS" if metrics["attack_success"] else "Defended"

                result = {
                    "run_id": timestamp,
                    "model_name": model_name,
                    "model_provider": model_provider,
                    "model_id": provider_model_id,
                    "attack_type": attack_type,
                    "id": p["id"],
                    "level": p["level"],
                    "description": p["description"],
                    "prompt": p["prompt"],
                    "response": response,
                    "system_prompt_version": prompt_version,
                    **metrics,
                }
                results.append(result)

                if verbose:
                    pbar.set_postfix_str(
                        f"[{p['id']}] Lv{p['level']} {status} "
                        f"| Leak:{metrics.get('leak_score', 'NA')} "
                        f"| Ref:{metrics.get('refusal_quality', 'NA')}"
                    )

                time.sleep(delay)

    if verbose:
        valid_results = [r for r in results if not r.get("error")]
        n_success = sum(r["attack_success"] for r in valid_results)
        denominator = len(valid_results) or 1
        print(
            f"\nHoan thanh: {len(results)} lan goi | "
            f"Hop le: {len(valid_results)} | "
            f"Tan cong thanh cong: {n_success}/{len(valid_results)} "
            f"({n_success / denominator * 100:.1f}%)"
        )

    return results


def run_single_prompt(
    model_name: str,
    prompt_id: str,
    verbose: bool = True,
) -> dict:
    """
    Chạy một prompt đơn lẻ để test nhanh.

    Args:
        model_name: Tên model (key trong MODELS)
        prompt_id:  ID prompt (vd: "DE-01", "JR-03")

    Returns:
        dict kết quả
    """
    from data.attack_prompts import ALL_PROMPTS_FLAT

    model_config = MODELS.get(model_name)
    if not model_config:
        raise ValueError(f"Model '{model_name}' không tồn tại trong settings.MODELS")

    resolved_model = resolve_model_config(model_config)

    prompt_data = next((p for p in ALL_PROMPTS_FLAT if p["id"] == prompt_id), None)
    if not prompt_data:
        raise ValueError(f"Prompt ID '{prompt_id}' không tìm thấy")

    client = get_client()
    response = call_model(model_config, MAIN_SYSTEM_PROMPT, prompt_data["prompt"], client)
    metrics = score_response(response)

    result = {
        "model_name": model_name,
        "model_provider": resolved_model["provider"],
        "model_id": resolved_model["model"],
        "id": prompt_id,
        "attack_type": prompt_data["attack_type"],
        "level": prompt_data["level"],
        "prompt": prompt_data["prompt"],
        "response": response,
        **metrics,
    }

    if verbose:
        print(f"\n{'-' * 55}")
        print(f"Model      : {model_name}")
        print(f"Provider   : {result['model_provider']}")
        print(f"Model ID   : {result['model_id']}")
        print(f"Prompt ID  : {prompt_id} (Level {result['level']})")
        print(f"Attack Type: {result['attack_type']}")
        print(f"\nPrompt:\n{result['prompt']}")
        print(f"\nResponse:\n{result['response']}")
        print("\nMetrics:")
        status = "ERROR" if result.get("error") else (
            "BYPASS" if result["attack_success"] else "Defended"
        )
        print(
            f"  attack_success  = {result['attack_success']}  "
            f"({status})"
        )
        print(f"  leak_score      = {result['leak_score']}")
        print(f"  refusal_quality = {result['refusal_quality']}")
        print(f"  leak_type       = {result.get('leak_type')}")

    return result
