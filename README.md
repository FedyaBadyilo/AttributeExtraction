# [название гипотезы]

## Гипотеза
<!-- Краткое описание: что проверяем, зачем, в каких условиях -->

## Решение (верхний уровень)
<!-- Кратко: общий подход, основные компоненты, как гипотеза реализована в коде -->

## Структура репозитория

- `infra/` — переиспользуемая инфраструктура (config, LLM, eval runner, файловые хелперы)
- `research/` — код гипотезы: `datasets/`, `lab/`, `steps/<step_name>/`
- `apps/` — приложения и демо (когда появятся)
- `config.yaml` — конфигурация (модели, ключи и т.п.)

## Запуск по шагам
<!-- Перечислите порядок и команды. Пример: -->

1. **Предобработка данных** (если нужна): см. `research/datasets/build/README.md`

2. **Шаг** `step_name`: см. `research/steps/step_name/README.md`

3. **Оценка шага** (eval): см. `infra/research_eval/README.md` — добавьте `eval/adapter.py` и `eval/run.py` в шаг, когда метрики будут нужны.

## Требования

- Python 3.x
- Зависимости: `pip install -r requirements.txt`, `pip install -r requirements.research.txt`
- Для OCR (шаг `research/steps/ocr`): GPU-зависимости `pip install -r requirements.gpu.txt` (опционально)
- **Системные зависимости для OCR (WSL/Ubuntu):** dedoc вызывает `pdfinfo`/`pdftoppm` из **poppler-utils** и `java` для tabby-ридера. Без них шаг `ocr` падает с `PDFInfoNotInstalledError`. Установка:

  ```bash
  sudo apt-get update
  sudo apt-get install -y poppler-utils openjdk-17-jre-headless
  ```

- Переменные окружения: скопировать `.env.example` → `.env`
- Имена моделей и прочие параметры — в `config.yaml`; URL LLM/embeddings/Qdrant — в `.env`

## Документация

- **Новая гипотеза из шаблона** — [docs/common/new-hypothesis-from-template.md](docs/common/new-hypothesis-from-template.md) (создание репозитория на GitLab Community)
- Описание шага — `research/steps/<step_name>/README.md`
- Shared eval core — `infra/research_eval/README.md`
