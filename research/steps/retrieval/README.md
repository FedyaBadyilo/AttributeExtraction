# Шаг: retrieval

## Назначение

Гибридный поиск по Qdrant-коллекции (dense + client-side BM25, RRF) для каждого атрибута класса, затем merge structure/table чанков в контекстные блоки для downstream extraction.

## Входные данные

- Qdrant-коллекция из шага `vectorizing` — `QDRANT_COLLECTION_TEMPLATE` с `{eos_id}`.
- `research/datasets/processed/class_attribute_sets.json` — атрибуты класса (`for_extraction=true`).
- `research/datasets/processed/examples_manifest.json` — список `eos_id` для debug-прогона.

Поисковый запрос строится из `attr_name`; при наличии `variant_execution_id` в manifest (берётся из записи с наибольшим `file_priority`) добавляется суффикс ` | код: <variant>`.

## Выходные данные

- `research/steps/retrieval/output/{eos_id}_retrieval.json` — список `RetrievalResult` (hits + `merged_chunks`).

## `domain/`

| Модуль | Назначение |
|---|---|
| `runner.py` | `run_retrieval` |
| `query.py` | `build_search_query` |
| `models.py` | `ChunkHit`, `RetrievalResult`, `MergedChunk` |
| `search/runner.py` | hybrid Qdrant search (`search_attributes`) |
| `merge/context_merge.py` | structure+table merge через Qdrant scroll |
| `merge/runner.py` | `merge_context_chunks` |

BM25-запрос — `embed_sparse_queries` из `vectorizing` (симметрично индексации). Point id — целочисленный глобальный индекс в коллекции `eos_id`; `document_chunk_index` в payload — индекс чанка внутри PDF (`metadata.file_name`).

## Конфигурация

Top-level: `QDRANT_URL`, `QDRANT_TIMEOUT`, `QDRANT_COLLECTION_TEMPLATE`.

Секция `RETRIEVAL`:

- `embedder_model_key` — ключ в `EMBEDDINGS`
- `prefetch_limit_dense`, `prefetch_limit_bm25` — prefetch для RRF
- `limit` — top-K чанков на атрибут

## Запуск

```bash
python -m research.steps.retrieval.run
```

Требует выполненный шаг `vectorizing`, доступный Qdrant / embedder API и `fastembed`.

## Тесты

```bash
pytest research/steps/retrieval/tests
```
