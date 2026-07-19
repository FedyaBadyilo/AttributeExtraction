# Извлечение атрибутов из техдокументации

Реестр позиций + PDF (ТУ, паспорта) → карточка атрибутов класса изделия (НСИ).

Пилот: Automation Rate **74,3%**, NPV @ high confidence **90%**. Подробности — в отчёте и [журналах](research/steps/README.md).

## Demo

**Рабочее приложение** (API + UI + пайплайн):

```bash
cd apps/attribute_extractor && docker compose up --build
```

UI: [http://localhost:5173](http://localhost:5173) · API: [http://localhost:8000/docs](http://localhost:8000/docs)

**Статический mock** (без бэкенда, storyboard на synthetic): `cd apps/demo-app && python3 -m http.server 4173`.

## Где смотреть

| Что | Куда |
| --- | --- |
| Сюжет экспериментов и метрики | [`research/steps/README.md`](research/steps/README.md) |
| Журналы retrieval / rerank / extraction | `research/steps/*/eval/experiments/history/` |
| Demo-данные | [`research/datasets/demo`](research/datasets/demo) |
| MVP приложение (API + UI) | [`apps/attribute_extractor`](apps/attribute_extractor) |
| Статический UI-mock | [`apps/demo-app`](apps/demo-app) |
| Приложения | [`apps/`](apps/) |

Пайплайн: `ocr` → … → `retrieval` → `reranking` → `extraction` (полный список шагов — в том же README steps).

## Репозиторий

- `research/steps/` — код и eval шагов
- `research/datasets/demo/` — synthetic пакет
- `apps/attribute_extractor/` — MVP UI + API (`docker compose up`)
- `apps/demo-app/` — статический UI-mock без бэкенда
- `infra/` — config, LLM, eval runner

Запуск research-шагов: `pip install -r requirements.txt`, `.env.example` → `.env`, параметры в `config.yaml`. Детали — в README конкретного шага.

## Данные

В git только synthetic / обезличенные артефакты. Реальные PDF и реестры заказчика отсутствуют.
