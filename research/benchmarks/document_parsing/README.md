# Document parsing benchmark

Cross-step benchmark for document-to-Markdown pipelines. Version 1 runs the
current dedoc OCR and `markdown_formatting` chain. Scoring only consumes
predicted and reference Markdown; it does not depend on dedoc models.

## Dataset

The default dataset is
`research/datasets/ocr_benchmark/manifest.json`. Manifest paths are relative to
the repository root. Preflight validation checks the schema, unique cases and
source selections, referenced files, and input SHA-256 values before OCR starts.

Prepared benchmark inputs are required. Version 1 does not rebuild files from
the descriptive `transformations` field.

## Latest-run output

Only the latest successful benchmark run is kept under
`research/benchmarks/document_parsing/output/`:

```text
manifest.snapshot.json
dataset.digest
cases.jsonl                         # added by eval
cases/<case_id>/
  gt.md                           # exact reference snapshot
  gt.canonical.md                 # added by eval
  pred.raw.md
  pred.canonical.md                # added by eval
  intermediates/
    ocr.json
    formatted.json
```

A rebuild is staged outside the output directory and published only after all
cases succeed. On failure, no partial run replaces the last successful output.

## Commands

Rebuild benchmark artifacts without MLflow:

```bash
python -m research.benchmarks.document_parsing.run
```

Rebuild, score, and log a new MLflow run:

```bash
python -m research.benchmarks.document_parsing.eval.run \
  --source research/benchmarks/document_parsing/output \
  --mode rebuild \
  --name document-parsing-dedoc
```

Re-score the existing output without OCR:

```bash
python -m research.benchmarks.document_parsing.eval.run \
  --source research/benchmarks/document_parsing/output \
  --mode reuse \
  --name document-parsing-dedoc-reuse
```

## Metrics

All dataset metrics are macro means over cases. There is no combined headline
score and no precomputed slice aggregation.

- CER and WER on normalized plain text;
- multiset Token F1;
- positional TEDS and TEDS-S for tables;
- structural counts;
- ordered heading-sequence F1;
- structure-only Markdown AST similarity.

The table score uses a zero-valued slot for each missing or extra table and
averages over `max(pred_table_count, gt_table_count)`.

## MLflow

Experiment: `nsi-attribute-extraction-ocr`.

The run logs overall metrics and the versions/digests needed to identify the
pipeline, dataset, and scoring contract. Its minimal error-analysis snapshot
contains the manifest, `cases.jsonl`, canonical pred/GT Markdown, and current
dedoc intermediates. Slices can be calculated later from per-case labels and
metrics.

Metric dependencies are pinned in `requirements.research.txt`: JiWER for
CER/WER, `table-recognition-metric` for TEDS/TEDS-S, and APTED for the
structure-only Markdown tree score.

## Tests

Offline benchmark tests:

```bash
pytest research/benchmarks/document_parsing/tests
```

Regression tests for reused steps:

```bash
pytest research/steps/ocr/tests research/steps/markdown_formatting/tests
```
