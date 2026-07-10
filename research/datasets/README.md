# Datasets

- `build/` — scripts that turn raw customer inputs into dev-friendly artifacts
- `processed/` — small versioned JSON artifacts safe to commit
- `access.py` — loading helpers for processed artifacts (when implemented)

Raw customer files must not be committed. Keep them outside Git or in a gitignored location.

## Dataset build (`research/datasets/build`)

Скрипты подготовки датасета для текущей гипотезы: связывают PDF-манифест с карточками и ground truth из PostgreSQL `nci`, формируют processed artifacts для следующих шагов пайплайна.

Не извлекает текст из PDF, не запускает LLM и не считает метрики.

### Входные данные

#### `pdf_files_manifest.xlsx` (`--pdf-registry-path`)

Локальный Excel-манифест валидационных PDF-файлов.

| Колонка | Описание |
|---|---|
| `Идентификатор ЕОС НСИ` | ID карточки МТР в ЕОС НСИ; используется для join с `nci.mtrs` и `nci.mtr_attr_vals` |
| `Имя файла с расширением` | Имя PDF-файла в плоской папке с документами |
| `Номер для обработки` | Приоритет файла при переопределении значений атрибутов: чем больше число, тем выше приоритет |
| `Идентификатор варианта исполнения` | ID варианта исполнения для поиска в тексте файла; `null` допустим |

#### PostgreSQL `nci` (`.env`)

| Таблица | Использование |
|---|---|
| `mtrs` | `gid`, `eos_id`, `class_code` по ID из манифеста |
| `class_attrs` + `attrs` | метаданные атрибутов класса |
| `attr_details` | допустимые ЕИ (`units`) и значения списков (`val_text`) |
| `mtr_attr_vals` | ground truth; дедупликация `DISTINCT ON (gid, attr_id)` в SQL |

Переменные: `DB_HOST`, `DB_NAME`, `DB_PORT`, `DB_LOGIN`, `DB_PASSWORD`.

### Выходные данные

Каталог `research/datasets/processed/` (или `--output-dir`).

#### `examples_manifest.json`

| Поле в artifact | Источник |
|---|---|
| `eos_id` | `Идентификатор ЕОС НСИ` |
| `pdf_filename` | `Имя файла с расширением` |
| `file_priority` | `Номер для обработки` |
| `variant_execution_id` | `Идентификатор варианта исполнения` |
| `class_code` | `nci.mtrs.class_code` по `eos_id` |

#### `class_attribute_sets.json`

Ключ верхнего уровня — `class_code` из БД. Поля атрибута:

| Поле в artifact | Источник |
|---|---|
| `attr_id` | `nci.class_attrs.attr_id` |
| `attr_name` | `nci.attrs.attr_name` / `nci.class_attrs.src_attr_name` |
| `attr_type` | `nci.attrs.attr_type` |
| `descr` | `nci.attrs.descr` |
| `units` | `nci.attr_details.units` — массив коротких символов ЕИ; `null`, если записи нет в `attr_details` |
| `allowed_values` | `nci.attr_details.val_text` для типов «Список» / «Набор значений»; `null` иначе |
| `req_data` | `nci.class_attrs.req_data` |
| `req_attr` | `nci.class_attrs.req_attr` |
| `is_main` | `nci.class_attrs.is_main` |
| `for_extraction` | правила в `build/rules.py` |
| `exclusion_reason` | правила в `build/rules.py` |

#### `ground_truth.jsonl`

| Поле в artifact | Источник |
|---|---|
| `gid` | `nci.mtr_attr_vals.gid` |
| `attr_id` | `nci.mtr_attr_vals.attr_id` |
| `attr_name` | `nci.mtr_attr_vals.src_attr_name` |
| `value` | `nci.mtr_attr_vals.attr_val` |

Build fail-fast: для каждого `(gid, attr_id)` с `for_extraction=true` должна быть строка в GT (пустое значение — `null`, не отсутствие строки). Иначе артефакты не пишутся.

### Модули `build/`

| Файл | Назначение |
|---|---|
| `__main__.py` | CLI |
| `manifest.py` | чтение Excel-манифеста |
| `nci.py` | SQL-запросы к PostgreSQL |
| `attr_details.py` | парсинг и merge обогащения из `nci.attr_details` |
| `rules.py` | `for_extraction` / `exclusion_reason` |
| `builder.py` | оркестрация сборки |
| `io.py` | запись артефактов |

### Запуск

Из корня репозитория:

```bash
python -m research.datasets.build \
  --pdf-registry-path data.local/input_data_handmade/pdf_files_manifest.xlsx
```

Опционально: `--output-dir research/datasets/processed` (значение по умолчанию).
