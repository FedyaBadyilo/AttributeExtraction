# Lab

Exploratory notebooks and one-off research scripts.

Code here must not be imported by steps, apps, or eval. Promote reusable logic to
`research/steps/<step_name>/domain/`, `research/datasets/build/`, or `infra/`.

## Scripts

- `python -m research.lab.scripts.vlm_bench` — E007 page→Markdown VLM snapshot
  builder; writes under `research/lab/output/vlm_bench/<run_id>/` for
  `document_parsing` eval `--mode reuse`.
