(() => {
  const STATUS_LABEL = {
    draft: "Черновик",
    ready: "Готова к обработке",
    processing: "В обработке",
    done: "Готово",
    error: "С ошибкой",
  };

  const STEPS = [
    { id: "validate_input", title: "Проверка и подготовка файлов" },
    { id: "ocr", title: "Чтение PDF-файлов" },
    { id: "postprocess", title: "Подготовка текста" },
    { id: "chunking", title: "Разделение текста на фрагменты" },
    { id: "indexing", title: "Подготовка поиска" },
    { id: "search", title: "Поиск нужных фрагментов" },
    { id: "rerank_grouping", title: "Сбор и группировка фрагментов" },
    { id: "extraction", title: "Извлечение атрибутов" },
    { id: "export", title: "Формирование отчёта" },
  ];

  const ATTR_ORDER = [
    "attr_name",
    "attr_power",
    "attr_voltage",
    "attr_current",
    "attr_speed",
    "attr_efficiency",
    "attr_ip",
    "attr_mounting",
    "attr_insulation",
    "attr_weight",
  ];

  /** Seed from research/datasets/demo (JMLC-05). Predictions = GT for mock. */
  const SEED = {
    objectType: {
      code: "demo-motor",
      title: "Электродвигатели",
    },
    attributes: [
      { attr_id: "attr_name", attr_name: "Наименование", unit: null },
      { attr_id: "attr_power", attr_name: "Номинальная мощность", unit: "кВт" },
      { attr_id: "attr_voltage", attr_name: "Номинальное напряжение", unit: "В" },
      { attr_id: "attr_current", attr_name: "Номинальный ток", unit: "А" },
      { attr_id: "attr_speed", attr_name: "Частота вращения", unit: "об/мин" },
      { attr_id: "attr_efficiency", attr_name: "КПД", unit: "%" },
      { attr_id: "attr_ip", attr_name: "Степень защиты", unit: null },
      { attr_id: "attr_mounting", attr_name: "Способ монтажа", unit: null },
      { attr_id: "attr_insulation", attr_name: "Класс изоляции", unit: null },
      { attr_id: "attr_weight", attr_name: "Масса", unit: "кг" },
    ],
    tasks: [
      {
        id: "task-001",
        name: "ЭД 5.5 кВт — ТУ-001",
        eos_id: "demo-item-001",
        status: "done",
        created_at: "2026-07-10",
        scenario: "Один PDF",
        note: "Один PDF ТУ; частота вращения с алиасом об/мин / мин⁻¹.",
        documents: [{ file_name: "TU-DEMO-001.pdf", role: "ТУ" }],
        variant: null,
        ground_truth: {
          attr_name: "Электродвигатель асинхронный",
          attr_power: 5.5,
          attr_voltage: 380,
          attr_current: 11.2,
          attr_speed: 1450,
          attr_efficiency: 89.5,
          attr_ip: "IP55",
          attr_mounting: "на лапах",
          attr_insulation: "F",
          attr_weight: 48,
        },
      },
      {
        id: "task-002",
        name: "ЭД 11 кВт — исполнение B",
        eos_id: "demo-item-002",
        status: "done",
        created_at: "2026-07-11",
        scenario: "Варианты A/B/C/D",
        note: "В таблице вариантов A/B/C/D эталон — колонка «Исп. B».",
        documents: [{ file_name: "TU-DEMO-002.pdf", role: "ТУ" }],
        variant: "Исп. B",
        ground_truth: {
          attr_name: "Электродвигатель асинхронный",
          attr_power: 11.0,
          attr_voltage: 380,
          attr_current: 21.5,
          attr_speed: 2900,
          attr_efficiency: 91.2,
          attr_ip: "IP65",
          attr_mounting: "комбинированный",
          attr_insulation: "F",
          attr_weight: 72,
        },
      },
      {
        id: "task-003",
        name: "ЭД 7.5 кВт — ТУ и паспорт",
        eos_id: "demo-item-003",
        status: "ready",
        created_at: "2026-07-12",
        scenario: "Два документа",
        note: "Два файла: в ТУ КПД 90.0 %, в паспорте/сноске — 89.8 % (= GT).",
        documents: [
          { file_name: "TU-DEMO-003.pdf", role: "ТУ" },
          { file_name: "PASSPORT-DEMO-003.pdf", role: "Паспорт" },
        ],
        variant: null,
        ground_truth: {
          attr_name: "Электродвигатель асинхронный однофазный",
          attr_power: 7.5,
          attr_voltage: 220,
          attr_current: 14.8,
          attr_speed: 1450,
          attr_efficiency: 89.8,
          attr_ip: "IP54",
          attr_mounting: "на лапах",
          attr_insulation: "H",
          attr_weight: 56,
        },
      },
      {
        id: "task-004",
        name: "ЭД 3.0 кВт — скан документа",
        eos_id: "demo-item-004",
        status: "draft",
        created_at: "2026-07-13",
        scenario: "Скан / OCR",
        note: "Image-only PDF — в полном пайплайне нужен OCR.",
        documents: [{ file_name: "SCAN-DEMO-004.pdf", role: "Скан" }],
        variant: null,
        ground_truth: {
          attr_name: "Электродвигатель асинхронный",
          attr_power: 3.0,
          attr_voltage: 380,
          attr_current: 6.5,
          attr_speed: 950,
          attr_efficiency: 87.0,
          attr_ip: "IP54",
          attr_mounting: "на лапах",
          attr_insulation: "B",
          attr_weight: 32,
        },
      },
    ],
  };

  const state = {
    view: "tasks",
    taskId: null,
    tab: "main",
    statusFilter: "all",
    processing: {
      active: false,
      stepIndex: -1,
      timer: null,
    },
  };

  const main = document.getElementById("app-main");
  const toastEl = document.getElementById("toast");

  function displayEosId(eosId) {
    return eosId.replace(/^demo-/, "");
  }

  function displayFileName(fileName) {
    return fileName.replace(/-DEMO-/g, "-").replace(/^DEMO-/, "");
  }

  function formatDate(iso) {
    const [y, m, d] = iso.split("-");
    return `${d}.${m}.${y}`;
  }

  function formatValue(value, unit) {
    if (value === null || value === undefined) return "—";
    const text = typeof value === "number" ? String(value) : String(value);
    return unit ? `${text} ${unit}` : text;
  }

  function attrMeta(attrId) {
    return SEED.attributes.find((a) => a.attr_id === attrId);
  }

  function getTask(id) {
    return SEED.tasks.find((t) => t.id === id);
  }

  function showToast(message) {
    toastEl.textContent = message;
    toastEl.hidden = false;
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => {
      toastEl.hidden = true;
    }, 2800);
  }

  function noopUpload(event) {
    event.preventDefault();
    showToast("Загрузка сейчас недоступна. Используйте уже прикреплённые файлы.");
  }

  function pdfHref(fileName) {
    return `./pdf/${encodeURIComponent(fileName)}`;
  }

  function stopProcessingTimer() {
    if (state.processing.timer) {
      clearInterval(state.processing.timer);
      state.processing.timer = null;
    }
    state.processing.active = false;
  }

  function startProcessing(task) {
    if (task.status === "processing" || state.processing.active) return;
    stopProcessingTimer();
    task.status = "processing";
    state.processing.active = true;
    state.processing.stepIndex = 0;
    state.tab = "processing";
    render();

    state.processing.timer = setInterval(() => {
      state.processing.stepIndex += 1;
      if (state.processing.stepIndex >= STEPS.length) {
        stopProcessingTimer();
        task.status = "done";
        state.tab = "results";
        showToast("Обработка завершена.");
      }
      render();
    }, 700);
  }

  function downloadResultsJson(task) {
    const rows = ATTR_ORDER.map((attrId) => {
      const meta = attrMeta(attrId);
      const value = task.ground_truth[attrId];
      return {
        eos_id: displayEosId(task.eos_id),
        attr_id: attrId,
        attr_name: meta.attr_name,
        value,
        unit: meta.unit,
      };
    });
    const blob = new Blob([JSON.stringify(rows, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${displayEosId(task.eos_id)}-attributes.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  function nextAction(task) {
    if (task.status === "done") {
      return { tab: "results", label: "Смотреть результат", start: false };
    }
    if (task.status === "processing") {
      return { tab: "processing", label: "К обработке", start: false };
    }
    return { tab: "processing", label: "Запустить обработку", start: true };
  }

  function countByStatus() {
    const counts = { all: SEED.tasks.length, draft: 0, ready: 0, processing: 0, done: 0, error: 0 };
    SEED.tasks.forEach((t) => {
      counts[t.status] += 1;
    });
    return counts;
  }

  function renderTasks() {
    const filter = state.statusFilter;
    const tasks = SEED.tasks.filter((t) => filter === "all" || t.status === filter);
    const counts = countByStatus();

    const filters = ["all", "draft", "ready", "processing", "done"]
      .filter((id) => id === "all" || counts[id] > 0 || filter === id)
      .map((id) => {
        const label = id === "all" ? "Все" : STATUS_LABEL[id];
        return `<button type="button" class="filter-chip ${filter === id ? "is-active" : ""}" data-filter="${id}">${label}<span class="filter-chip__count">${counts[id]}</span></button>`;
      })
      .join("");

    const rows = tasks
      .map(
        (t) => `
      <button type="button" class="task-row" data-open-task="${t.id}">
        <div>
          <h2 class="task-row__title">${escapeHtml(t.name)}</h2>
          <div class="task-row__meta">
            <span class="task-row__id">${escapeHtml(displayEosId(t.eos_id))}</span>
            <span class="scenario">${escapeHtml(t.scenario)}</span>
            <span>${t.documents.length} док. · ${formatDate(t.created_at)}</span>
          </div>
        </div>
        <div class="task-row__aside">
          <span class="badge badge--${t.status}">${STATUS_LABEL[t.status]}</span>
          <span class="task-row__cta">Открыть →</span>
        </div>
      </button>`,
      )
      .join("");

    main.innerHTML = `
      <section class="hero">
        <div class="hero__kicker">Рабочее пространство</div>
        <h1>Задачи на извлечение</h1>
        <p>Загрузите реестр и документы, запустите обработку и скачайте заполненную карточку атрибутов.</p>
      </section>
      <div class="stats">
        <div class="stat"><div class="stat__value">${SEED.tasks.length}</div><div class="stat__label">задачи</div></div>
        <div class="stat"><div class="stat__value">${counts.done}</div><div class="stat__label">готово</div></div>
        <div class="stat"><div class="stat__value">${SEED.attributes.length}</div><div class="stat__label">атрибутов</div></div>
      </div>
      <div class="toolbar">${filters}</div>
      <div class="task-list">
        ${rows || `<div class="empty">Нет задач с выбранным фильтром</div>`}
      </div>
    `;

    main.querySelectorAll("[data-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.statusFilter = btn.getAttribute("data-filter");
        render();
      });
    });

    main.querySelectorAll("[data-open-task]").forEach((row) => {
      row.addEventListener("click", () => {
        state.view = "detail";
        state.taskId = row.getAttribute("data-open-task");
        const task = getTask(state.taskId);
        state.tab = task?.status === "done" ? "results" : "main";
        render();
      });
    });
  }

  function renderDetail() {
    const task = getTask(state.taskId);
    if (!task) {
      state.view = "tasks";
      renderTasks();
      return;
    }

    const action = nextAction(task);
    const tabs = [
      { id: "main", label: "Комплект" },
      { id: "processing", label: "Обработка" },
      { id: "results", label: "Результат" },
    ]
      .map(
        (tab) =>
          `<button type="button" class="tab ${state.tab === tab.id ? "is-active" : ""}" data-tab="${tab.id}">${tab.label}</button>`,
      )
      .join("");

    let panel = "";
    if (state.tab === "main") panel = renderMainTab(task);
    if (state.tab === "processing") panel = renderProcessingTab(task);
    if (state.tab === "results") panel = renderResultsTab(task);

    main.innerHTML = `
      <button type="button" class="back-link" id="back-to-tasks">← К списку задач</button>
      <div class="detail-head">
        <div>
          <h1>${escapeHtml(task.name)}</h1>
          <div class="detail-head__meta">
            <span class="badge badge--${task.status}">${STATUS_LABEL[task.status]}</span>
            <span class="scenario">${escapeHtml(task.scenario)}</span>
            <span class="task-row__id">${escapeHtml(displayEosId(task.eos_id))}</span>
            ${task.variant ? `<span>${escapeHtml(task.variant)}</span>` : ""}
          </div>
        </div>
        <div class="detail-head__actions">
          <button type="button" class="btn btn--primary" id="btn-next-action">${escapeHtml(action.label)}</button>
        </div>
      </div>
      <div class="panel">
        <div class="tabs">${tabs}</div>
        <div class="tab-panel">${panel}</div>
      </div>
    `;

    document.getElementById("back-to-tasks").addEventListener("click", () => {
      stopProcessingTimer();
      if (task.status === "processing") task.status = "ready";
      state.view = "tasks";
      state.taskId = null;
      render();
    });

    document.getElementById("btn-next-action").addEventListener("click", () => {
      if (action.start) {
        state.tab = "processing";
        render();
        startProcessing(task);
        return;
      }
      state.tab = action.tab;
      render();
    });

    main.querySelectorAll("[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.tab = btn.getAttribute("data-tab");
        render();
      });
    });

    bindDetailActions(task);
  }

  function renderMainTab(task) {
    const files = task.documents
      .map(
        (doc) => `
      <li>
        <div>
          <div class="file-list__name">${escapeHtml(displayFileName(doc.file_name))}</div>
          <div class="muted">${escapeHtml(doc.role)}</div>
        </div>
        <a class="btn btn--secondary btn--sm" href="${pdfHref(doc.file_name)}" download>Скачать PDF</a>
      </li>`,
      )
      .join("");

    return `
      <div class="grid-2">
        <div class="field">
          <label>Название задачи</label>
          <div class="readonly">${escapeHtml(task.name)}</div>
        </div>
        <div class="field">
          <label>Тип объекта</label>
          <div class="readonly">${escapeHtml(SEED.objectType.title)}</div>
        </div>
        <div class="field">
          <label>Идентификатор позиции</label>
          <div class="readonly mono">${escapeHtml(displayEosId(task.eos_id))}</div>
        </div>
        <div class="field">
          <label>Вариант исполнения</label>
          <div class="readonly">${escapeHtml(task.variant || "—")}</div>
        </div>
      </div>

      <div class="section">
        <h3 class="section-title">Загрузка комплекта</h3>
        <p class="muted">Прикрепите реестр позиций и пакет PDF. Замена файлов в этой сборке недоступна.</p>

        <div class="upload-box is-seeded">
          <div class="upload-box__meta">
            <div class="upload-box__title">Реестр позиций</div>
            <div class="muted">registry.xlsx</div>
          </div>
          <span class="seed-chip">✓ загружен</span>
          <button type="button" class="btn btn--secondary is-disabled" data-upload disabled aria-disabled="true" title="Загрузка недоступна">Загрузить</button>
        </div>

        <div class="upload-box is-seeded">
          <div class="upload-box__meta">
            <div class="upload-box__title">Документы (PDF)</div>
            <div class="muted">${task.documents.map((d) => displayFileName(d.file_name)).join(", ")}</div>
          </div>
          <span class="seed-chip">✓ загружен</span>
          <button type="button" class="btn btn--secondary is-disabled" data-upload disabled aria-disabled="true" title="Загрузка недоступна">Загрузить</button>
        </div>

        <div class="upload-box">
          <div class="upload-box__meta">
            <div class="upload-box__title">Эталон (опционально)</div>
            <div class="muted">Для сравнения в отчёте</div>
          </div>
          <button type="button" class="btn btn--secondary is-disabled" data-upload disabled aria-disabled="true" title="Загрузка недоступна">Загрузить</button>
        </div>
      </div>

      <div class="section">
        <h3 class="section-title">Документы в задаче</h3>
        <ul class="file-list">${files}</ul>
      </div>

      <div class="note note--info">${escapeHtml(task.note)}</div>
    `;
  }

  function renderProcessingTab(task) {
    const canStart = task.status === "ready" || task.status === "draft" || task.status === "error";
    const isDone = task.status === "done";
    const activeIndex = task.status === "processing" ? state.processing.stepIndex : isDone ? STEPS.length : -1;
    const fill = isDone ? 100 : task.status === "processing" ? ((activeIndex + 1) / STEPS.length) * 100 : 0;

    const stepsHtml = STEPS.map((step, index) => {
      let cls = "step";
      if (isDone || index < activeIndex) cls += " is-done";
      else if (task.status === "processing" && index === activeIndex) cls += " is-active";
      const hint =
        task.status === "processing" && index === activeIndex
          ? `Пакет ${displayEosId(task.eos_id)}`
          : isDone || index < activeIndex
            ? "Готово"
            : "Ожидает";
      return `
        <div class="${cls}">
          <div class="step__dot" aria-hidden="true"></div>
          <div class="step__title">${escapeHtml(step.title)}</div>
          <div class="step__hint">${escapeHtml(hint)}</div>
        </div>`;
    }).join("");

    const statusLine = isDone
      ? "Обработка завершена"
      : task.status === "processing"
        ? `Шаг ${activeIndex + 1} из ${STEPS.length}`
        : "Запустите обработку, чтобы увидеть прогресс";

    return `
      <div class="pipeline-head">
        <div>
          <h3 class="section-title">Конвейер извлечения</h3>
          <p class="muted">OCR → поиск фрагментов → извлечение значений атрибутов.</p>
        </div>
        <div class="actions-row" style="margin-top:0">
          <button type="button" class="btn btn--primary" id="btn-process" ${canStart && !state.processing.active ? "" : "disabled"}>
            ${task.status === "done" ? "Уже обработано" : state.processing.active ? "Идёт обработка…" : "Запустить обработку"}
          </button>
          ${
            task.status === "done"
              ? `<button type="button" class="btn btn--secondary" id="btn-goto-results">К результату</button>`
              : ""
          }
        </div>
      </div>
      <div class="progress-bar" aria-hidden="true"><div class="progress-bar__fill" style="width:${fill}%"></div></div>
      <p class="muted">${statusLine}</p>
      <div class="steps">${stepsHtml}</div>
      ${task.status === "draft" ? `<div class="note note--info">Комплект файлов уже прикреплён — можно запускать обработку.</div>` : ""}
    `;
  }

  function renderResultsTab(task) {
    if (task.status !== "done") {
      return `
        <h3 class="section-title">Результат ещё не готов</h3>
        <p class="muted">Сначала запустите обработку на вкладке «Обработка».</p>
        <div class="actions-row">
          <button type="button" class="btn btn--primary" id="btn-goto-processing">Перейти к обработке</button>
        </div>
      `;
    }

    const rows = ATTR_ORDER.map((attrId) => {
      const meta = attrMeta(attrId);
      const gt = task.ground_truth[attrId];
      const pred = gt;
      return `
        <tr>
          <td>${escapeHtml(meta.attr_name)}</td>
          <td>${escapeHtml(formatValue(pred, meta.unit))}</td>
          <td>${escapeHtml(formatValue(gt, meta.unit))}</td>
          <td><span class="match">совпало</span></td>
        </tr>`;
    }).join("");

    const downloads = task.documents
      .map(
        (doc) =>
          `<a class="btn btn--secondary btn--sm" href="${pdfHref(doc.file_name)}" download="${escapeHtml(displayFileName(doc.file_name))}">${escapeHtml(displayFileName(doc.file_name))}</a>`,
      )
      .join("");

    return `
      <div class="summary">
        <div class="summary__item">${ATTR_ORDER.length}/${ATTR_ORDER.length} атрибутов совпало с эталоном</div>
        <div class="summary__item">${escapeHtml(SEED.objectType.title)}</div>
      </div>
      <h3 class="section-title">Извлечённые атрибуты</h3>
      <p class="muted">Сравнение предсказания с эталоном по задаче.</p>
      <div class="table-wrap" style="margin-top: 12px">
        <table class="attr-table">
          <thead>
            <tr>
              <th>Атрибут</th>
              <th>Предсказание</th>
              <th>Эталон</th>
              <th></th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>

      <div class="actions-row">
        <button type="button" class="btn btn--primary" id="btn-download-json">Скачать результат (JSON)</button>
      </div>

      <div class="section">
        <h3 class="section-title">Исходные PDF</h3>
        <div class="actions-row">${downloads}</div>
      </div>

      <div class="note note--info">${escapeHtml(task.note)}</div>
    `;
  }

  function bindDetailActions(task) {
    main.querySelectorAll("[data-upload]").forEach((btn) => {
      btn.addEventListener("click", noopUpload);
    });

    const processBtn = document.getElementById("btn-process");
    if (processBtn) {
      processBtn.addEventListener("click", () => startProcessing(task));
    }

    const gotoResults = document.getElementById("btn-goto-results");
    if (gotoResults) {
      gotoResults.addEventListener("click", () => {
        state.tab = "results";
        render();
      });
    }

    const gotoProcessing = document.getElementById("btn-goto-processing");
    if (gotoProcessing) {
      gotoProcessing.addEventListener("click", () => {
        state.tab = "processing";
        render();
      });
    }

    const downloadJson = document.getElementById("btn-download-json");
    if (downloadJson) {
      downloadJson.addEventListener("click", () => downloadResultsJson(task));
    }
  }

  function escapeHtml(value) {
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function render() {
    main.style.animation = "none";
    void main.offsetWidth;
    main.style.animation = "";
    if (state.view === "tasks") renderTasks();
    else renderDetail();
  }

  document.getElementById("nav-tasks").addEventListener("click", () => {
    stopProcessingTimer();
    const task = state.taskId ? getTask(state.taskId) : null;
    if (task && task.status === "processing") task.status = "ready";
    state.view = "tasks";
    state.taskId = null;
    render();
  });

  render();
})();
