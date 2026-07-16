# E007 - HTML-таблицы в extraction-цепочке

## 1. Approach

Замена **представления таблиц** в extraction-пайплайне: с кастомного pipe-markdown на **HTML** (свой сериализатор cell grid → `<table>`/`<tr>`/`<td>` с нативными `rowspan`/`colspan`; штатного `Table.to_html` в установленном dedoc нет). OCR для УКДИМ выравниваем с прогоном [E003](E003-ukidim-dense-gt.md) / ориентиром [E006b](E006-ukidim-unit-matching-eval.md): `pdf_with_text_layer=tabby` и те же scalar-параметры, что на commit `b5a71f4`. Относительно **текущего** дефолта кода (`auto_tabby` + `each_page_textual_layer_detection=True`) это откат к параметрам ориентира — не смена reader’а относительно E006b. Остальная LLM-цепочка (grouping / rerank / extraction) и модели — как в E006b / E003.

### Сверка OCR params (MLflow + git)

Extraction-runs E003 (`1202f168e07141b5bded7aba8829e7c1`) и E006b (`f6591fabe01d4fa1bfafe66419c05ffd`) **не логируют** dedoc-скаляры в MLflow (только chunking/merge/LLM params). Источник истины для OCR:

1. **Git на commit E003** (`b5a71f4`, tag `mlflow.source.git.commit` у run `1202f168…`): в `converter.py` явно заданы скаляры ниже; `each_page_textual_layer_detection` **не передавался** → дефолт dedoc `false`.
2. **MLflow experiment `2`** (document-parsing), run с тем же reader mode `tabby`: `228e6364a091441b9c2a1d926d15ff09` — подтверждает тот же набор logged `dedoc.*` **без** `dedoc.each_page_textual_layer_detection`.

| Параметр | Значение для E007 (как E003) | Источник |
| -------- | ---------------------------- | -------- |
| `pdf_with_text_layer` | `tabby` | git `b5a71f4`; MLflow `228e6364…` |
| `each_page_textual_layer_detection` | **не задавать** (dedoc default `false`) | отсутствует в git E003 и в params `228e6364…` |
| `document_type` | `other` | git / MLflow |
| `structure_type` | `tree` | git / MLflow |
| `need_pdf_table_analysis` | `True` | git / MLflow |
| `need_gost_frame_analysis` | `True` | git / MLflow |
| `need_header_footer_analysis` | `True` | git / MLflow |
| `with_attachments` | `True` | git / MLflow |

Текущий код-дефолт для сравнения: `auto_tabby` + `each_page_textual_layer_detection=True` (document-parsing E006-B `c9758f22…`) — **не** использовать в этом прогоне.

### Что меняется

| Компонент | Было (E006b / E003) | Стало |
| --------- | ------------------- | ----- |
| Сериализация таблиц | pipe-markdown из cell grid | HTML (`<table>` / `<tr>` / `<td>` с `rowspan`/`colspan`) |
| Якорь таблицы в structure | `<table uid>` | `<table_ref uid="…"/>` (self-closing; без конфликта с реальным `<table>`) |
| OCR | `tabby` + скаляры выше | **те же** OCR-параметры; не брать текущий код-дефолт `auto_tabby` / `each_page=true` |
| Индекс table-чанков | текст pipe-таблицы | только тексты ячеек по порядку (без тегов и span-атрибутов) |
| Placeholder в structure при embedding | вырезается | без изменений (вырезается целиком) |
| Split большой таблицы | pipe-эвристики (header-dedup / gap) | только по границам `<tr>`, без разрезания открытого `rowspan`; **без** fallback-дублирования; при невозможности уложить закрывающий rowspan-блок в budget — **fail-fast** |
| Merge sidecar → structure | подстановка pipe + header-dedup | подстановка HTML; отказ от pipe-специфичных эвристик |
| Промпты / `raw_quote` | под pipe | инструкции под HTML; quote может включать теги, если охватывает >1 ячейки; одна ячейка — достаточно текста ячейки |

### Scope и порядок оценки

1. **УКДИМ** (`bak`, `heat_exchanger`, `strainer`) — полный перегон OCR (`tabby`, параметры как E003) → formatting → chunk → vectorize → merge → extract → eval.
2. Comparator на УКДИМ: [E006b](E006-ukidim-unit-matching-eval.md) (`f6591fabe01d4fa1bfafe66419c05ffd`, `accuracy` 70.32%) — тот же режим eval: **unit matching + normalize + LLM unit judge**.
3. Затем **processed НСИ** — прогон + метрики; ориентир [E005](E005-nsi-processed-dense-grouping.md) (value-only; unit matching на НСИ не обязателен).

Один headline-прогон на УКДИМ: `tabby` + HTML vs E006b (`tabby` + pipe). Ось сравнения — **формат таблиц**; OCR reader относительно ориентира не меняется.

### Вне scope

- document-parsing benchmark (TEDS и т.п.) и VLM как источник таблиц — после успешного extraction eval;
- тюнинг chunk/merge char budgets под HTML token inflation;
- multipage table merge / сегментация таблиц внутри dedoc (HTML лишь честнее рисует уже полученный grid);
- смена моделей grouping/rerank/extraction;
- переписывание eval matching (кроме уже выбранного режима E006b).

HTML становится **единственным** table format в extraction chain (жёсткая замена; реализация в отдельной ветке).

## 2. Expected effect / hypothesis

**H1 — рост или плато `accuracy` на УКДИМ относительно E006b за счёт таблиц со spans.** HTML сохраняет `rowspan`/`colspan`, которые pipe-markdown искажает или теряет. На слотах, где GT лежит в merged-ячейках или в структуре «атрибут / значение через span», ожидается меньше промахов retrieval→extraction → рост `TP` / снижение `FN`/`FP_2` на table-heavy slice. Aggregate `accuracy` может вырасти умеренно; доминирующий драйвер — не все слоты, а табличный поднабор.

**H2 — основной эффект — формат, не reader.** Относительно E006b OCR reader тот же (`tabby`); confound «auto_tabby→tabby» для УКДИМ **не применим**. Риск остаточного confound — если при перегоне случайно подтянуть текущий код-дефолт (`auto_tabby` / `each_page`) или если re-OCR даст иной grid при тех же параметрах (недетерминизм / версии dedoc). При интерпретации отдельно смотреть error analysis на «сложные / merged ячейки» vs простые таблицы.

**H3 — индекс без тегов не ломает retrieval.** Embedding по cell text (без HTML) должен сохранить или улучшить lexical/dense match к GT-терминам относительно pipe; риск — потеря «структурных» сигналов (заголовки рядов), если они были полезны в pipe. Ожидание: нейтрально или слегка лучше на term match; регрессии retrieval из‑за сырых тегов быть не должно.

**H4 — fail-fast на патологических rowspan-блоках вскроет, а не скроет, проблемы chunking.** На УКДИМ/НСИ ожидается мало (или ноль) fail при текущих budgets; если fail появятся — это сигнал увеличить budget или менять split-политику в **следующем** эксперименте, а не тихо портить контекст дублированием.

**H5 — НСИ: ориентир E005, не E006b.** На processed НСИ сравниваем с value-only E005; эффект HTML может быть слабее или маскироваться OCR/attachment-проблемами (см. E005 §5). Цель — зафиксировать метрики и не ждать обязательного паритета с УКДИМ-дельтой.

**Критерий принятия:** УКДИМ full extract + unit-matching eval как E006b; интерпретация vs E006b (adopt / iterate / reject по HTML); прогон НСИ; error analysis на slice сложных/merged ячеек; offline step tests на serialize / chunk / merge / index-prepare зелёные.

## 3. Runs and metrics

## 4. Interpretation

## 5. Error analysis

## 6. Conclusion

## 7. Decision
