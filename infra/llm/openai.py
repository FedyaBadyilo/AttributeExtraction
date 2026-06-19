from __future__ import annotations

from infra.config import get_config_and_env
from infra.llm.reasoning import ReasoningChatOpenAI


def get_openai_llm(model_name: str, config: dict | None = None) -> ReasoningChatOpenAI:
    """Build an OpenAI chat model from config MODELS[model_name]."""
    if config is None:
        config = get_config_and_env()
    llm_config = config["MODELS"][model_name]
    return ReasoningChatOpenAI(**llm_config)
