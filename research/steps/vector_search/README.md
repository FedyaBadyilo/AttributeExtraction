# Шаг: vector_search

## Назначение

Гибридный поиск по Qdrant-коллекции (dense + client-side BM25, RRF) для каждого атрибута класса, затем merge structure/table чанков в контекстные блоки для downstream extraction.

## Входные данные

- Qdrant-коллекция из шага `vectorizing` — `QDRANT_COLLECTION_TEMPLATE` с `{eos_id}`.
- `research/datasets/processed/class_attribute_sets.json` — атрибуты класса (`for_extraction=true`).
- `research/datasets/processed/examples_manifest.json` — список `eos_id` для debug-прогона.

Поисковый запрос строится только из `attr_name`.

## Выходные данные

- `research/steps/vector_search/output/{eos_id}_vector_search.json` — список `VectorSearchResult` (hits + `merged_chunks`).

## `domain/`

| Модуль | Назначение |
|---|---|
| `runner.py` | `run_search_and_merge` |
| `query.py` | `build_attribute_retrieval_query` |
| `models.py` | `ChunkHit`, `VectorSearchResult`, `MergedChunk` |
| `retrieval/runner.py` | hybrid Qdrant search |
| `merge/context_merge.py` | structure+table merge через Qdrant scroll |
| `merge/runner.py` | `merge_context_chunks` |

BM25-запрос — `embed_sparse_queries` из `vectorizing` (симметрично индексации). Point id — UUID-строки.

## Конфигурация

Top-level: `QDRANT_URL`, `QDRANT_TIMEOUT`, `QDRANT_COLLECTION_TEMPLATE`.

Секция `VECTOR_SEARCH`:

- `embedder_model_key` — ключ в `EMBEDDINGS`
- `prefetch_limit_dense`, `prefetch_limit_bm25` — prefetch для RRF
- `limit` — top-K чанков на атрибут

## Запуск

```bash
python -m research.steps.vector_search.run
```

Требует выполненный шаг `vectorizing`, доступный Qdrant / embedder API и `fastembed`.

## Тесты

```bash
pytest research/steps/vector_search/tests
```
