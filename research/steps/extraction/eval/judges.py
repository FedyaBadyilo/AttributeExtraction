from __future__ import annotations

import textwrap

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from infra.config import get_config_and_env
from infra.llm.openai import get_openai_llm
from research.steps.extraction.eval.models import StringJudgeCase

_SYSTEM_PROMPT = textwrap.dedent("""
    You are a value comparison judge for attribute extraction evaluation.

    Decide whether the predicted value and ground-truth value represent the same
    discrete attribute value. Treat formatting, case, minor spelling differences,
    abbreviations, and expanded forms as the same when they identify the same
    object or concept. Treat different concrete codes, grades, numbers, or
    concepts as different.

    Respond only via the structured output.
""").strip()


class StringValueJudgeResult(BaseModel):
    same_value: bool = Field(
        description="True when predicted and ground-truth values represent the same value.",
    )


class LLMStringJudge:
    def __init__(self, model_key: str | None = None) -> None:
        config = get_config_and_env()
        self._model_key = model_key or config["EXTRACTION"]["llm_model_key"]
        self._llm = get_openai_llm(self._model_key, config)
        self.call_count = 0

    def __call__(self, case: StringJudgeCase) -> bool:
        self.call_count += 1
        parts = [
            f"Attribute name: {case.attr_name}",
            f"GT value: {case.gt_value!r}",
            f"Predicted value: {case.pred_value!r}",
        ]
        if case.raw_quote:
            parts.append(f"Source document quote: {case.raw_quote!r}")

        structured = self._llm.with_structured_output(
            StringValueJudgeResult,
            method="function_calling",
        )
        result = structured.invoke([
            SystemMessage(content=_SYSTEM_PROMPT),
            HumanMessage(content="\n".join(parts)),
        ])
        if isinstance(result, dict) and "parsed" in result:
            parsed = result["parsed"]
        else:
            parsed = result
        if not isinstance(parsed, StringValueJudgeResult):
            return False
        return parsed.same_value
