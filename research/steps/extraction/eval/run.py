from __future__ import annotations

from infra.research_eval.cli import run_eval_cli
from research.steps.extraction.eval.adapter import ExtractionEvalAdapter


if __name__ == "__main__":
    run_eval_cli(adapter_cls=ExtractionEvalAdapter)
