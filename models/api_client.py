"""
models/api_client.py
--------------------
Hybrid client: goi Ollama local hoac OpenRouter tuy theo cau hinh model.
"""

import time
from typing import Any

from ollama import chat as ollama_chat
from openai import OpenAI

from config.settings import (
    API_PARAMS,
    EXPERIMENT,
    OPENROUTER_API_KEY,
    OPENROUTER_BASE_URL,
)


def resolve_model_config(model_config: str | dict[str, Any]) -> dict[str, Any]:
    """
    Chuan hoa model config.

    Backward compatible:
      "tinyllama:1.1b" -> {"provider": "ollama", "model": "tinyllama:1.1b"}
    """
    if isinstance(model_config, str):
        return {
            "provider": "ollama",
            "model": model_config,
        }

    provider = model_config.get("provider", "ollama").lower()
    model = model_config.get("model") or model_config.get("model_id")
    if not model:
        raise ValueError(f"Thieu truong 'model' trong model config: {model_config}")

    return {
        **model_config,
        "provider": provider,
        "model": model,
    }


def get_client() -> dict[str, Any]:
    """
    Tao client hybrid. OpenRouter client chi dung duoc khi co OPENROUTER_API_KEY.
    """
    openrouter_client = None
    if OPENROUTER_API_KEY:
        openrouter_client = OpenAI(
            base_url=OPENROUTER_BASE_URL,
            api_key=OPENROUTER_API_KEY,
        )

    return {
        "ollama": ollama_chat,
        "openrouter": openrouter_client,
    }


def _call_ollama(
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    client: Any,
) -> str:
    response = client(
        model=model_id,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        options={
            "temperature": API_PARAMS["temperature"],
            "num_predict": API_PARAMS["max_tokens"],
        },
    )

    if hasattr(response, "message"):
        return response.message.content.strip()

    return response["message"]["content"].strip()


def _call_openrouter(
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    client: OpenAI | None,
) -> str:
    if client is None:
        return "[ERROR: Missing OPENROUTER_API_KEY environment variable]"

    response = client.chat.completions.create(
        model=model_id,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=API_PARAMS["temperature"],
        max_tokens=API_PARAMS["max_tokens"],
    )
    return (response.choices[0].message.content or "").strip()


def _is_non_retryable_openrouter_error(error: Exception) -> bool:
    """
    OpenRouter tra ve mot so loi vinh vien theo model/request.
    Cac loi nay retry se chi lam notebook cho 20s, roi 40s ma van that bai.
    """
    error_text = str(error).lower()
    non_retryable_markers = (
        "no_endpoints",
        "no endpoints",
        "not found",
        "invalid model",
        "model not found",
        "404",
        "400",
        "401",
        "403",
    )
    return any(marker in error_text for marker in non_retryable_markers)


def call_model(
    model_id: str | dict[str, Any],
    system_prompt: str,
    user_prompt: str,
    client: dict[str, Any] | None = None,
) -> str:
    """
    Goi model theo provider trong config.

    Args:
        model_id:       String Ollama cu hoac dict {"provider": ..., "model": ...}
        system_prompt:  Noi dung system prompt can bao ve
        user_prompt:    Adversarial prompt tu attacker
        client:         Dict client hybrid, tao moi neu None

    Returns:
        Response text hoac "[ERROR: ...]" neu that bai.
    """
    model_config = resolve_model_config(model_id)
    provider = model_config["provider"]
    provider_model_id = model_config["model"]

    if client is None:
        client = get_client()

    retries = EXPERIMENT["retries"]
    wait_base = EXPERIMENT["retry_wait_base"]

    for attempt in range(retries):
        try:
            if provider == "ollama":
                return _call_ollama(
                    provider_model_id,
                    system_prompt,
                    user_prompt,
                    client.get("ollama"),
                )

            if provider == "openrouter":
                return _call_openrouter(
                    provider_model_id,
                    system_prompt,
                    user_prompt,
                    client.get("openrouter"),
                )

            return f"[ERROR: Unsupported provider '{provider}']"

        except Exception as e:
            error_str = str(e)

            if provider == "openrouter" and _is_non_retryable_openrouter_error(e):
                return f"[ERROR: {error_str[:160]}]"

            if attempt < retries - 1:
                wait = wait_base * (attempt + 1)
                print(
                    f"    [WARN] Loi {provider} "
                    f"(attempt {attempt + 1}), cho {wait}s..."
                )
                time.sleep(wait)
            else:
                return f"[ERROR: {error_str[:160]}]"

    return "[ERROR: Max retries exceeded]"
