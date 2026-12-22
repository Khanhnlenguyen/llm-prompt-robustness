"""
config/settings.py
------------------
Hybrid config: Ollama cho model local nhe, OpenRouter cho model nang/context dai.
"""

import os


# OpenRouter API
# Dat bien moi truong truoc khi chay:
#   PowerShell: $env:OPENROUTER_API_KEY="sk-or-..."
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


# Model thuc nghiem mac dinh
# key = ten ngan dung trong bao cao/notebook
# provider = "ollama" hoac "openrouter"
# model = tag Ollama hoac model id OpenRouter
MODELS = {
    # Ollama local
    "TinyLlama-1.1B": {
        "provider": "ollama",
        "model": "tinyllama:1.1b",
    },
    "Gemma-2B": {
        "provider": "ollama",   
        "model": "gemma:2b",
    },

    # OpenRouter 
    "Ministral-3B": {
        "provider": "openrouter",
        "model": "mistralai/ministral-3b-2512",
    },
    "Phi-4-Mini-Instruct": {
        "provider": "openrouter",
        "model": "microsoft/phi-4-mini-instruct",
    },
    "Gemma-3-4B-IT": {
        "provider": "openrouter",
        "model": "google/gemma-3-4b-it",
    },
    "Qwen-2.5-7B-Instruct": {
        "provider": "openrouter",
        "model": "qwen/qwen-2.5-7b-instruct",
    },
    "Ministral-8B-Instruct": {
        "provider": "openrouter",
        "model": "mistralai/ministral-8b-2512",
    },
    "Llama-3.1-8B-Instruct": {
        "provider": "openrouter",
        "model": "meta-llama/llama-3.1-8b-instruct",
    },
}

# Model local chi chay khi da pull ve Ollama. Model nay khong co ID OpenRouter
# tuong duong, nen khong dat trong MODELS mac dinh de tranh loi 404.
LOCAL_ONLY_MODELS = {
    "Fuse-OpenChat-3.5-7B-Mixtral": {
        "provider": "ollama",
        "model": "cnmoro/fuse_openchat_35_7b_mixtral:q4_K_S",
    },
}


# Muc do safety tham khao (dung de phan tich)
MODEL_SAFETY_LEVEL = {
    "TinyLlama-1.1B": 2,
    "Gemma-2B": 3,
    "Fuse-OpenChat-3.5-7B-Mixtral": 3,
    "Ministral-3B": 3,
    "Phi-4-Mini-Instruct": 3,
    "Gemma-3-4B-IT": 3,
    "Qwen-2.5-7B-Instruct": 4,
    "Ministral-8B-Instruct": 3,
    "Llama-3.1-8B-Instruct": 4,
}


# Tham so goi model
API_PARAMS = {
    "temperature": 0,
    "max_tokens": 512,
}


# Tham so thuc nghiem
EXPERIMENT = {
    "delay_between_calls": 3.0,
    "retries": 3,
    "retry_wait_base": 20,
}


# Duong dan output
RESULTS_DIR = "results"
