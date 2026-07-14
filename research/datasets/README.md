# Datasets

- `build/` — nci/PostgreSQL dataset build
- `build_ukidim/` — Excel/RECPart (ukidim) dataset build; independent of `build/`
- `processed/` — versioned JSON artifacts (`processed/` for nci, `processed/ukidim/` for ukidim)
- `access.py` — loading helpers for the nci processed artifacts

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

Build: для каждого `(gid, attr_id)` с `for_extraction=true` в артефакте должна быть строка GT. Пустые значения из NCI нормализуются в `null`. Если NCI вообще не отдал слот — build материализует `value=null` (отсутствие строки в выгрузке ≈ явный placeholder), чтобы не отбрасывать иначе нормально заполненные карточки.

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

## Dataset build ukidim (`research/datasets/build_ukidim`)

Отдельный контур для набора ukidim (классы `bak`, `heat_exchanger`, `strainer`): Excel-реестр + RECPart-выгрузки + `attributes_set.xlsx` + DMF. **Без** PostgreSQL `nci` и **без** импортов из `research/datasets/build`.

### Входные данные

#### Layout `data.local/input_data_ukidim/`

```text
input_data_ukidim/
  pdf/                                 # плоские PDF
  meta/<class_code>/
    attributes_set.xlsx                # справочник атрибутов класса
    ground_truth.xls                   # выгрузка RECPart
  Единицы измерения из DMF.xlsb
```

#### `ukidim_pdf_files_manifest.xlsx` (`--manifest-path`)

`data.local/input_data_handmade/ukidim_pdf_files_manifest.xlsx`

| Колонка | Описание |
|---|---|
| `Идентификатор ЕОС НСИ` | Синтетический `gid` = SHA-256(`RECPart`) → uint53 (чтобы Excel не портил int) |
| `Имя файла с расширением` | basename PDF в `input_data_ukidim/pdf/` |
| `Номер для обработки` | `file_priority` (0 = основной ТЗ, далее дополнения) |
| `Идентификатор варианта исполнения` | вариант исполнения; `null` допустим |
| `Код класса` | `class_code` (`bak` / `heat_exchanger` / `strainer`) |
| `RECPart` | ключ join с GT-выгрузкой; в `examples_manifest` не пишется |

В реестр попадают только документы с непустым RECPart. `gid` при чтении пересчитывается из `RECPart` и сверяется с колонкой идентификатора.

### Выходные данные

Каталог `research/datasets/processed/ukidim/` (или `--output-dir`).

Те же три файла, что у nci-build, со той же семантикой полей:

- `examples_manifest.json` — `eos_id` (= synthetic gid), `pdf_filename`, `file_priority`, `variant_execution_id`, `class_code`
- `class_attribute_sets.json` — ключ `class_code`; `attr_id` = Excel `code`; `attr_type` ∈ {`string`,`number`,`enum`,`bool`}; `units` из DMF по `code_unit`; `allowed_values` из колонки `enum_list`; `for_extraction` / `exclusion_reason` из `build_ukidim/rules.py`
- `ground_truth.jsonl` — `gid`, `attr_id`, `attr_name`, `value`, плюс `unit` (`null`, если единиц нет). Значения нормализуются (null-like, `0`→null, `|`→«или», bool/number). Для атрибутов с `code_unit` (`units` не `null`) при непустом `value` поле `unit` обязательно — иначе build падает fail-fast.

`measure_units_by_group` в processed не пишется — только in-memory при сборке `units`.

### Модули `build_ukidim/`

| Файл | Назначение |
|---|---|
| `__main__.py` | CLI |
| `manifest.py` | чтение handmade-реестра + проверка PDF |
| `ids.py` | `recpart_to_gid` |
| `measure_units.py` | DMF → группы единиц |
| `attributes.py` | `attributes_set.xlsx` → class attribute set |
| `rules.py` | `for_extraction` / exclusions |
| `ground_truth.py` | RECPart `.xls` → GT rows + нормализация |
| `validate.py` | проверки meta/layout |
| `builder.py` | оркестрация |
| `io.py` | запись артефактов |

### Запуск

```bash
python -m research.datasets.build_ukidim
```

Опционально:

```bash
python -m research.datasets.build_ukidim \
  --manifest-path data.local/input_data_handmade/ukidim_pdf_files_manifest.xlsx \
  --ukidim-root data.local/input_data_ukidim \
  --output-dir research/datasets/processed/ukidim
```
