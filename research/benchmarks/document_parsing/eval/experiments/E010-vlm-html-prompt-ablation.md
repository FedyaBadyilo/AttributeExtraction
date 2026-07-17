# E010 - VLM HTML prompt ablation

## 1. Approach

Абляция **отдельных правок HTML-промпта** VLM page→MD на том же контракте,
что E009 (hybrid Markdown + HTML `<table>`, spans, scoring `2.0`), против
фиксации E009-B (`enable_thinking: false`, `Qwen/Qwen3.6-35B-A3B-FP8`, dpi96,
полный `ocr_benchmark`, digest HTML-GT).

Базовый текст промпта — `e009-page-html-v1`. Каждый одиночный подход:
reset к baseline → **одно** изменение → **commit** `prompt.py` (чтобы
зафиксировать точный текст инструкции) → полный прогон → score. Затем комбо
только из правок, которые оправдали себя точечно (цель удара улучшилась и
нет заметного вреда в другом месте). Thinking / temperature / router вне
scope.

| ID | Изменение | Целевая точка удара (E009) |
| --- | --- | --- |
| A | явный запрет pipe-таблиц (`\|…\|`) | pipe → `teds=0` при живой сетке |
| B | инвариант прямоугольности (учёт rowspan/colspan) | ragged → demote / parse_error |
| C | анти-padding: не дописывать пустые/повторные ряды | pipe-runaway / filler |
| D | chrome/штамп ≠ `<table>` даже при сетке | лишние таблицы из рамки |
| E | переносы в ячейке → пробел, без `<br/>` | cell whitespace / br-шум |
| F | одна визуальная сетка → один `<table>` | fragmentation сетки |
| G | один generic HTML-skeleton (rowspan/colspan) | format-noise / контракт |
| H | baseline-промпт + `temperature=0.7` (Qwen non-thinking; не greedy) | pipe-runaway / endless `|` loops |
| Z | комбо успешных одиночных | сумма полезных правок |

H — не правка текста промпта: исходный `e009-page-html-v1`, меняется только
sampling (`vlm_bench_35b` держит `temperature=0.0`). Значение `0.7` — официальная
рекомендация Qwen3 для non-thinking; они же предупреждают, что greedy decoding
может давать endless repetitions. `top_p`/`presence_penalty` в H не трогаем
(одно изменение).

Сравнение Δ — к E009-B (без перезапуска baseline). Критерий успеха
одиночного подхода ситуативный: улучшение в целевой точке без существенной
регрессии текста / других table-метрик.

```mermaid
flowchart LR
  B0["E009-B prompt v1"] --> A["A anti-pipe"]
  B0 --> B["B rectangular"]
  B0 --> C["C anti-pad"]
  B0 --> D["D chrome"]
  B0 --> E["E no-br"]
  B0 --> F["F one-table"]
  B0 --> G["G skeleton"]
  B0 --> H["H temp 0.7"]
  A & B & C & D & E & F & G & H --> S["success filter"]
  S --> Z["Z combo"]
```

## 2. Expected effect / hypothesis

**Гипотеза:** format-noise E009 (pipe, ragged, runaway, chrome-as-table)
снижается классовыми правилами промпта по отдельности; каждое правило
должно бить в свой класс сбоя без overfit и без взаимного исключения.
Thinking не нужен как table-quality gate. Комбо Z имеет смысл только если
хотя бы часть одиночных даёт локальный плюс без широкой регрессии.

| Подход | Ожидаемый эффект | Сигнал «оправдал себя» |
| --- | --- | --- |
| A | меньше pipe-pred → меньше `teds=0` от формата | ↑ `teds`/`teds_s` и/или меньше pipe-кейсов; без ↓ `token_f1` |
| B | меньше ragged HTML | ↓ `table_parse_error_count` и/или ↑ `teds` на merge-кейсах; без массового лома текста |
| C | нет runaway / padding | нет pipe-loop; `token_f1` не проседает на prose-heavy |
| D | меньше ложных таблиц из штампа | лучше table-count / `teds` на chrome-кейсах; без потери реальных таблиц |
| E | стабильнее cell text vs GT | ↑ text/table на кейсах с multiline-ячейками; без вреда spans |
| F | меньше дробления одной сетки | ближе `pred/gt` table counts; ↑ `teds` где была fragmentation |
| G | стабильнее HTML-сериализация | ↓ format-fails vs E009-B; без overfit на примере |
| H | срыв greedy pipe-loop без смены промпта | нет runaway на completeness-like; `token_f1`/`teds` не хуже E009-B существенно |
| Z | сумма успешных | лучше лучшего одиночного или паритет с меньшим format-noise; иначе не adopt комбо |

**Adopt-сигнал (промпт):** хотя бы одно правило устойчиво бьёт свою цель без
широкой регрессии; комбо Z — default-кандидат, если не хуже лучших
одиночных. Если все нейтральны/вредны — reject prompt-tweaks, оставить
E009-B текст + искать postprocess/router.

## 3. Runs and metrics

## 4. Interpretation

## 5. Error analysis

## 6. Conclusion

## 7. Decision
