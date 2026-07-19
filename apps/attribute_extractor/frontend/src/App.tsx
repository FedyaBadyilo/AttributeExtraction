import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { ApiError, api } from './api/client';
import type { DocumentFile, ObjectType, ProcessRestartMode, Task, TaskStatus, TzPackage, ValidationIssue, ValidationReport } from './types/api';

const STATUS_LABEL: Record<TaskStatus, string> = {
  draft: 'Черновик',
  ready: 'Готова к обработке',
  processing: 'В обработке',
  done: 'Готово',
  error: 'С ошибкой',
};

const STATUS_FILTERS: Array<{ id: TaskStatus | 'all'; label: string }> = [
  { id: 'all', label: 'Все' },
  { id: 'draft', label: 'Черновик' },
  { id: 'ready', label: 'Готовые к обработке' },
  { id: 'processing', label: 'В обработке' },
  { id: 'done', label: 'Готово' },
  { id: 'error', label: 'С ошибкой' },
];

const STEP_LABEL: Record<string, string> = {
  validate_input: 'Проверка и подготовка файлов',
  ocr: 'Чтение PDF-файлов',
  postprocess: 'Подготовка текста',
  chunking: 'Разделение текста на фрагменты',
  indexing: 'Подготовка поиска',
  search: 'Поиск нужных фрагментов',
  rerank_grouping: 'Сбор и группировка фрагментов',
  extraction: 'Извлечение атрибутов',
  export: 'Формирование отчета',
  done: 'Завершено',
};

const PROCESSING_STEPS = [
  'validate_input',
  'ocr',
  'postprocess',
  'chunking',
  'indexing',
  'search',
  'rerank_grouping',
  'extraction',
  'export',
  'done',
];

const API_ERROR_LABEL: Record<string, string> = {
  task_already_processing: 'Задача уже обрабатывается',
  task_not_ready_for_processing: 'Задача пока не готова к обработке',
  task_validation_missing: 'Перед обработкой нужно проверить комплект файлов',
  task_validation_not_valid: 'Сначала исправьте ошибки в комплекте файлов',
  task_validation_corrupted: 'Отчет проверки поврежден. Запустите проверку комплекта заново',
  task_result_not_ready: 'Результат еще не готов',
  task_result_export_failed: 'Не удалось сформировать отчет',
  task_result_checkpoints_missing: 'Не найдены промежуточные результаты обработки',
  restart_from_failed_tz_unavailable: 'Продолжить с места ошибки можно только для задач с ошибкой',
  restart_failed_tz_missing: 'Не удалось определить место остановки. Запустите обработку с начала',
  restart_failed_tz_out_of_range: 'Место остановки не совпадает с текущим комплектом файлов',
  restart_inputs_changed_after_failure: 'После ошибки исходные файлы изменились. Запустите обработку с начала',
  restart_checkpoints_missing: 'Не найдены промежуточные результаты. Запустите обработку с начала',
  restart_checkpoints_corrupted: 'Промежуточные результаты повреждены. Запустите обработку с начала',
};

const TECHNICAL_MESSAGE_LABELS: Array<[RegExp, string]> = [
  [/^Processing was interrupted by backend restart$/i, 'Обработка прервалась из-за перезапуска сервиса. Можно продолжить с места остановки или запустить заново.'],
  [/^Task validation report is not valid$/i, 'Сначала исправьте ошибки в комплекте файлов'],
  [/^Task validation report is corrupted$/i, 'Отчет проверки поврежден. Запустите проверку комплекта заново'],
  [/^Task must be validated before processing$/i, 'Перед обработкой нужно проверить комплект файлов'],
  [/^Task processing results are missing$/i, 'Не найдены промежуточные результаты обработки'],
  [/^Task result export failed$/i, 'Не удалось сформировать отчет'],
  [/^Task result is not ready$/i, 'Результат еще не готов'],
  [/^PDF files not found:/i, 'Не найдены PDF-файлы из комплекта. Проверьте загруженные документы'],
  [/^Failed to fetch$/i, 'Не удалось подключиться к сервису. Проверьте, что он запущен'],
  [/backend/i, 'Сервис обработки временно недоступен. Попробуйте еще раз чуть позже'],
];

function hasCyrillic(value: string): boolean {
  return /[А-Яа-яЁё]/.test(value);
}

function isTechnicalMessage(value: string): boolean {
  return /[A-Za-z]{3}/.test(value) && !hasCyrillic(value);
}

function userMessageFromText(message: string | null | undefined, fallback: string): string {
  const trimmed = message?.trim();
  if (!trimmed) return fallback;
  const translated = TECHNICAL_MESSAGE_LABELS.find(([pattern]) => pattern.test(trimmed));
  if (translated) return translated[1];
  return isTechnicalMessage(trimmed) ? fallback : trimmed;
}

function processingMessage(message: string | null | undefined, step: string | null | undefined): string {
  const trimmed = message?.trim();
  if (!trimmed) return step ? (STEP_LABEL[step] || 'Обработка идет в фоновом режиме') : 'Обработка идет в фоновом режиме';

  const preparingPackage = trimmed.match(/^Preparing\s+(.+)$/i);
  if (preparingPackage) return `Подготовка пакета ${preparingPackage[1]}`;

  const packageStep = trimmed.match(/^(.+?):\s*(OCR|postprocess|chunking|indexing chunks|search|rerank grouping|extraction)(?:\s+(.+))?$/i);
  if (packageStep) {
    const [, tzId, rawAction, fileName] = packageStep;
    const action = rawAction.toLowerCase();
    if (action === 'ocr') return fileName ? `Чтение PDF-файла ${fileName} для пакета ${tzId}` : `Чтение PDF-файлов для пакета ${tzId}`;
    if (action === 'postprocess') return fileName ? `Подготовка текста файла ${fileName} для пакета ${tzId}` : `Подготовка текста для пакета ${tzId}`;
    if (action === 'chunking') return fileName ? `Разделение файла ${fileName} на фрагменты для пакета ${tzId}` : `Разделение текста на фрагменты для пакета ${tzId}`;
    if (action === 'indexing chunks') return `Подготовка поиска для пакета ${tzId}`;
    if (action === 'search') return `Поиск нужных фрагментов для пакета ${tzId}`;
    if (action === 'rerank grouping') return `Сбор и группировка фрагментов для пакета ${tzId}`;
    if (action === 'extraction') return `Извлечение атрибутов для пакета ${tzId}`;
  }

  return userMessageFromText(trimmed, step ? (STEP_LABEL[step] || 'Обработка идет в фоновом режиме') : 'Обработка идет в фоновом режиме');
}

type View = 'tasks' | 'detail';
type Tab = 'main' | 'processing' | 'export';
type ToastState = { message: string; type: 'info' | 'success' | 'error' | 'warning' } | null;
type StartupErrorKind = 'backend_unavailable' | 'integration_error';
type StartupErrorState = {
  kind: StartupErrorKind;
  message: string;
  technical: string;
};

const INITIAL_LOAD_MAX_ATTEMPTS = 3;
const INITIAL_LOAD_RETRY_DELAY_MS = 1200;

function formatPackageLabel(tzId: string, executionVariant: string | null | undefined): string {
  const variant = executionVariant?.trim();
  return variant ? `${tzId} (${variant})` : tzId;
}

function formatDate(value: string): string {
  return new Date(value).toLocaleDateString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  });
}

function extractReport(task: Task | null): ValidationReport | null {
  if (!task?.last_validation) return null;
  try {
    return JSON.parse(task.last_validation) as ValidationReport;
  } catch {
    return null;
  }
}

function issueFromRecord(value: Record<string, unknown>): ValidationIssue {
  return {
    code: typeof value.code === 'string' ? value.code : 'validation_error',
    message: typeof value.message === 'string' ? value.message : 'Ошибка валидации',
    field: typeof value.field === 'string' ? value.field : null,
    tz_id: typeof value.tz_id === 'string' ? value.tz_id : null,
    file_name: typeof value.file_name === 'string' ? value.file_name : null,
    details: value.details && typeof value.details === 'object' && !Array.isArray(value.details)
      ? (value.details as Record<string, unknown>)
      : {},
  };
}

function validationReportFromApiError(error: unknown): ValidationReport | null {
  if (!(error instanceof ApiError)) return null;
  if (error.details.length === 0) {
    return {
      is_valid: false,
      issues: [{
        code: error.code || 'validation_error',
        message: userMessageFromText(error.message, 'Ошибка валидации'),
        field: 'Эталонные данные',
        tz_id: null,
        file_name: null,
        details: {},
      }],
      packages: [],
    };
  }
  return {
    is_valid: false,
    issues: error.details.map((raw) => {
      const issue = issueFromRecord(raw);
      return {
        ...issue,
        code: issue.code || error.code || 'validation_error',
        message: userMessageFromText(issue.message || error.message, 'Ошибка валидации'),
      };
    }),
    packages: [],
  };
}

export function App() {
  const [view, setView] = useState<View>('tasks');
  const [objectTypes, setObjectTypes] = useState<ObjectType[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [selectedTask, setSelectedTask] = useState<Task | null>(null);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<TaskStatus | 'all'>('all');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<ToastState>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [startupError, setStartupError] = useState<StartupErrorState | null>(null);
  const didInitialLoad = useRef(false);

  const showToast = useCallback((message: string, type: NonNullable<ToastState>['type'] = 'info') => {
    setToast({ message, type });
  }, []);

  const describeError = useCallback((error: unknown) => {
    if (error instanceof ApiError) {
      const message = API_ERROR_LABEL[error.code] || userMessageFromText(error.message, 'Не удалось выполнить действие');
      const first = error.details[0];
      const detailed = first && typeof first.value === 'string' ? first.value : null;
      return detailed && !isTechnicalMessage(detailed) ? `${message}: ${detailed}` : message;
    }
    if (error instanceof Error) return userMessageFromText(error.message, 'Не удалось выполнить действие');
    return 'Неизвестная ошибка';
  }, []);

  const classifyStartupError = useCallback((error: unknown): StartupErrorState => {
    if (error instanceof ApiError) {
      const kind: StartupErrorKind = error.status >= 500 ? 'backend_unavailable' : 'integration_error';
      return {
        kind,
        message: kind === 'backend_unavailable'
          ? 'Сервис временно недоступен.'
          : 'Не удалось загрузить данные при запуске.',
        technical: userMessageFromText(error.message, 'Попробуйте обновить страницу чуть позже.'),
      };
    }
    const technical = error instanceof Error
      ? userMessageFromText(error.message, 'Попробуйте обновить страницу чуть позже.')
      : userMessageFromText(String(error), 'Попробуйте обновить страницу чуть позже.');
    return {
      kind: 'backend_unavailable',
      message: 'Не удалось подключиться к сервису.',
      technical,
    };
  }, []);

  const refreshTasks = useCallback(async () => {
    const response = await api.listTasks({
      limit: 100,
      search: search.trim() || undefined,
      status: statusFilter,
    });
    setTasks(response.items);
  }, [search, statusFilter]);

  const refreshSelectedTask = useCallback(async (taskId: string) => {
    const task = await api.getTask(taskId);
    setSelectedTask(task);
    setTasks((current) => current.map((item) => (item.id === task.id ? task : item)));
  }, []);

  useEffect(() => {
    let ignore = false;
    const wait = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms));

    async function loadInitial() {
      setLoading(true);
      setStartupError(null);
      let lastError: unknown = null;

      for (let attempt = 1; attempt <= INITIAL_LOAD_MAX_ATTEMPTS; attempt += 1) {
        try {
          const [types, taskResponse] = await Promise.all([
            api.listObjectTypes(),
            api.listTasks({ limit: 100 }),
          ]);
          if (!ignore) {
            setObjectTypes(types);
            setTasks(taskResponse.items);
            didInitialLoad.current = true;
            setStartupError(null);
            setLoading(false);
          }
          return;
        } catch (error) {
          lastError = error;
          if (ignore) return;
          if (attempt < INITIAL_LOAD_MAX_ATTEMPTS) {
            await wait(INITIAL_LOAD_RETRY_DELAY_MS);
          }
        }
      }

      if (!ignore && lastError) {
        const startupState = classifyStartupError(lastError);
        setStartupError(startupState);
        showToast(startupState.message, 'error');
      }
      if (!ignore) setLoading(false);
    }
    void loadInitial();
    return () => {
      ignore = true;
    };
  }, [classifyStartupError, showToast]);

  useEffect(() => {
    if (!didInitialLoad.current) return undefined;
    const timeout = window.setTimeout(() => {
      void refreshTasks().catch((error) => showToast(describeError(error), 'error'));
    }, 250);
    return () => window.clearTimeout(timeout);
  }, [refreshTasks, describeError, showToast]);

  useEffect(() => {
    if (!selectedTaskId) return undefined;
    const selected = tasks.find((task) => task.id === selectedTaskId);
    if (selected) setSelectedTask(selected);
    return undefined;
  }, [tasks, selectedTaskId]);

  useEffect(() => {
    const hasProcessing = tasks.some((task) => task.status === 'processing') || selectedTask?.status === 'processing';
    if (!hasProcessing) return undefined;
    const interval = window.setInterval(() => {
      void refreshTasks().catch(() => undefined);
      if (selectedTaskId) {
        void refreshSelectedTask(selectedTaskId).catch(() => undefined);
      }
    }, 3000);
    return () => window.clearInterval(interval);
  }, [tasks, selectedTask, selectedTaskId, refreshTasks, refreshSelectedTask]);

  const statusCounts = useMemo(() => {
    const counts: Record<string, number> = { all: tasks.length };
    for (const task of tasks) {
      counts[task.status] = (counts[task.status] || 0) + 1;
    }
    return counts;
  }, [tasks]);

  const openTask = async (taskId: string) => {
    setSelectedTaskId(taskId);
    setView('detail');
    try {
      await refreshSelectedTask(taskId);
    } catch (error) {
      showToast(describeError(error), 'error');
    }
  };

  const handleCreateTask = async (payload: { name: string; object_type: string }) => {
    setBusy(true);
    try {
      const task = await api.createTask(payload);
      setTasks((current) => [task, ...current]);
      setCreateOpen(false);
      await openTask(task.id);
      showToast('Задача создана', 'success');
    } catch (error) {
      showToast(describeError(error), 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteTask = async (task: Task) => {
    if (!window.confirm(`Удалить задачу «${task.name}»?`)) return;
    setBusy(true);
    try {
      await api.deleteTask(task.id);
      setTasks((current) => current.filter((item) => item.id !== task.id));
      setSelectedTask(null);
      setSelectedTaskId(null);
      setView('tasks');
      showToast('Задача удалена', 'info');
    } catch (error) {
      showToast(describeError(error), 'error');
    } finally {
      setBusy(false);
    }
  };

  const updateSelectedTask = (task: Task) => {
    setSelectedTask(task);
    setTasks((current) => current.map((item) => (item.id === task.id ? task : item)));
  };

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="app-main">
        {loading && (
          <section className="page">
            <header className="page-header">
              <div>
                <h1>Загрузка</h1>
                <p>Загружаем список задач и типы объектов.</p>
              </div>
            </header>
          </section>
        )}
        {!loading && startupError && <StartupErrorScreen error={startupError} />}
        {!loading && !startupError && view === 'tasks' && (
          <TasksPage
            tasks={tasks}
            objectTypes={objectTypes}
            loading={loading}
            search={search}
            statusFilter={statusFilter}
            statusCounts={statusCounts}
            onSearch={setSearch}
            onStatusFilter={setStatusFilter}
            onOpenTask={openTask}
            onCreate={() => setCreateOpen(true)}
          />
        )}
        {!loading && !startupError && view === 'detail' && selectedTask && (
          <TaskDetailPage
            task={selectedTask}
            objectTypes={objectTypes}
            busy={busy}
            onBack={() => setView('tasks')}
            onTaskChange={updateSelectedTask}
            onDelete={handleDeleteTask}
            onRefresh={() => refreshSelectedTask(selectedTask.id)}
            onToast={showToast}
            describeError={describeError}
          />
        )}
      </main>

      {createOpen && (
        <CreateTaskModal
          objectTypes={objectTypes}
          busy={busy}
          onClose={() => setCreateOpen(false)}
          onCreate={handleCreateTask}
        />
      )}

      {toast && <Toast toast={toast} onClose={() => setToast(null)} />}
    </div>
  );
}

function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand__title">Ассистент ТЗ</div>
        <div className="brand__subtitle">Извлечение атрибутов</div>
      </div>
      <nav className="sidebar-nav">
        <button className="sidebar-nav__item sidebar-nav__item--active" type="button">
          <span className="nav-icon">◫</span>
          Задачи
        </button>
      </nav>
    </aside>
  );
}

function TasksPage({
  tasks,
  objectTypes,
  loading,
  search,
  statusFilter,
  statusCounts,
  onSearch,
  onStatusFilter,
  onOpenTask,
  onCreate,
}: {
  tasks: Task[];
  objectTypes: ObjectType[];
  loading: boolean;
  search: string;
  statusFilter: TaskStatus | 'all';
  statusCounts: Record<string, number>;
  onSearch: (value: string) => void;
  onStatusFilter: (value: TaskStatus | 'all') => void;
  onOpenTask: (taskId: string) => void;
  onCreate: () => void;
}) {
  const objectLabel = useCallback(
    (code: string) => objectTypes.find((item) => item.code === code)?.title || code,
    [objectTypes],
  );

  return (
    <section className="page page--tasks">
      <header className="page-header">
        <div>
          <h1>Задачи</h1>
          <p>Работа с задачами, загрузка файлов и запуск обработки.</p>
        </div>
        <Button onClick={onCreate}>Создать задачу</Button>
      </header>

      <div className="toolbar">
        <input className="search-input" value={search} onChange={(event) => onSearch(event.target.value)} placeholder="Поиск по названию" />
        <div className="segmented">
          {STATUS_FILTERS.map((filter) => (
            <button
              key={filter.id}
              type="button"
              className={statusFilter === filter.id ? 'active' : ''}
              onClick={() => onStatusFilter(filter.id)}
            >
              {filter.label}
              {statusCounts[filter.id] ? ` (${statusCounts[filter.id]})` : ''}
            </button>
          ))}
        </div>
      </div>

      <div className="table-wrap">
        <table className="tasks-table">
          <thead>
            <tr>
              <th>Название задачи</th>
              <th>Тип объекта</th>
              <th>Статус</th>
              <th>Файлы</th>
              <th>Дата создания</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {loading && (
              <tr>
                <td colSpan={6} className="empty-cell">Загрузка задач...</td>
              </tr>
            )}
            {!loading && tasks.length === 0 && (
              <tr>
                <td colSpan={6} className="empty-cell">Задачи не найдены</td>
              </tr>
            )}
            {!loading &&
              tasks.map((task) => (
                <tr key={task.id} onClick={() => onOpenTask(task.id)}>
                  <td>
                    <div className="task-name">{task.name}</div>
                {task.has_ground_truth && <div className="task-subline">Эталонные данные загружены</div>}
                  </td>
                  <td>{objectLabel(task.object_type)}</td>
                  <td><StatusBadge status={task.status} /></td>
                  <td>
                    <FileSummary task={task} />
                  </td>
                  <td>{formatDate(task.created_at)}</td>
                  <td className="cell-actions">
                    <Button variant="ghost" onClick={() => onOpenTask(task.id)}>Открыть</Button>
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function TaskDetailPage({
  task,
  objectTypes,
  busy,
  onBack,
  onTaskChange,
  onDelete,
  onRefresh,
  onToast,
  describeError,
}: {
  task: Task;
  objectTypes: ObjectType[];
  busy: boolean;
  onBack: () => void;
  onTaskChange: (task: Task) => void;
  onDelete: (task: Task) => void;
  onRefresh: () => Promise<void>;
  onToast: (message: string, type?: NonNullable<ToastState>['type']) => void;
  describeError: (error: unknown) => string;
}) {
  const [tab, setTab] = useState<Tab>('main');
  const [name, setName] = useState(task.name);
  const [objectType, setObjectType] = useState(task.object_type);
  const [saving, setSaving] = useState(false);
  const [uploadActivity, setUploadActivity] = useState<
    null | { kind: 'registry' | 'groundTruth' | 'validate'; fileName?: string }
  >(null);
  const [running, setRunning] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [resumeDisabledReason, setResumeDisabledReason] = useState<string | null>(null);
  const [validationReport, setValidationReport] = useState<ValidationReport | null>(() => extractReport(task));
  const [groundTruthReport, setGroundTruthReport] = useState<ValidationReport | null>(null);
  const [groundTruthModalOpen, setGroundTruthModalOpen] = useState(false);
  const [documents, setDocuments] = useState<DocumentFile[]>([]);

  useEffect(() => {
    setName(task.name);
    setObjectType(task.object_type);
  }, [task.id]);

  useEffect(() => {
    setValidationReport(extractReport(task));
    setResumeDisabledReason(null);
    setGroundTruthReport(null);
    setGroundTruthModalOpen(false);
    setUploadActivity(null);
  }, [task]);

  useEffect(() => {
    let cancelled = false;
    api.listDocuments(task.id)
      .then((items) => {
        if (!cancelled) setDocuments(items);
      })
      .catch(() => {
        if (!cancelled) setDocuments([]);
      });
    return () => {
      cancelled = true;
    };
  }, [task.id, task.updated_at]);

  const metadataLocked = task.status === 'processing';
  const sourceLocked = metadataLocked || task.status === 'done';
  const groundTruthLocked = task.status === 'processing';
  const canProcess = task.status === 'ready' || task.status === 'done' || task.status === 'error';
  const objectLabel = objectTypes.find((item) => item.code === task.object_type)?.title || task.object_type;
  const hasSyntheticRecparts = Boolean(validationReport?.packages.some((item) => item.recpart_source === 'synthetic'));

  const saveMetadata = async () => {
    setSaving(true);
    try {
      const updated = await api.updateTask(task.id, {
        name: name.trim(),
        object_type: objectType,
      });
      onTaskChange(updated);
      setName(updated.name);
      setObjectType(updated.object_type);
      onToast('Изменения сохранены', 'success');
    } catch (error) {
      onToast(describeError(error), 'error');
    } finally {
      setSaving(false);
    }
  };

  const upload = async (kind: 'registry' | 'groundTruth', file: File) => {
    setSaving(true);
    setUploadActivity({ kind, fileName: file.name });
    try {
      const hadGroundTruthBefore = task.has_ground_truth;
      let updated: Task;
      if (kind === 'registry') updated = await api.uploadRegistry(task.id, file);
      else updated = await api.uploadGroundTruth(task.id, file);
      if (kind === 'groundTruth') {
        setGroundTruthReport(null);
        setGroundTruthModalOpen(false);
      }
      onTaskChange(updated);
      if (kind === 'groundTruth') {
        onToast('Эталонные данные загружены и проверены', 'success');
      } else {
        onToast(kind === 'registry' ? 'Реестр загружен' : 'PDF-файлы загружены', 'success');
        if (hadGroundTruthBefore && !updated.has_ground_truth) {
          onToast('Исходный комплект изменен: эталонные данные сброшены, загрузите их заново', 'warning');
        }
      }
    } catch (error) {
      const report = kind === 'groundTruth' ? validationReportFromApiError(error) : null;
      if (report) {
        setGroundTruthReport(report);
        setGroundTruthModalOpen(true);
      }
      onToast(describeError(error), 'error');
    } finally {
      setSaving(false);
      setUploadActivity(null);
    }
  };

  const uploadDocuments = async (files: FileList) => {
    const fileList = Array.from(files);
    if (fileList.length === 0) return;
    setSaving(true);
    try {
      const byName = new Set(documents.map((item) => item.file_name));
      let lastTask = task;
      for (const file of fileList) {
        let overwrite = false;
        if (byName.has(file.name)) {
          overwrite = window.confirm(`Файл ${file.name} уже есть. Заменить его?`);
          if (!overwrite) continue;
        }
        try {
          lastTask = await api.uploadDocument(task.id, file, overwrite);
          byName.add(file.name);
        } catch (error) {
          if (error instanceof ApiError && error.code === 'document_already_exists') {
            const confirmOverwrite = window.confirm(`Файл ${file.name} уже есть. Заменить его?`);
            if (!confirmOverwrite) continue;
            lastTask = await api.uploadDocument(task.id, file, true);
            byName.add(file.name);
          } else {
            throw error;
          }
        }
      }
      onTaskChange(lastTask);
      setDocuments(await api.listDocuments(task.id));
      onToast('PDF-файлы обновлены', 'success');
    } catch (error) {
      onToast(describeError(error), 'error');
    } finally {
      setSaving(false);
    }
  };

  const deleteDocument = async (fileName: string) => {
    if (!window.confirm(`Удалить PDF-файл ${fileName}?`)) return;
    setSaving(true);
    try {
      const updated = await api.deleteDocument(task.id, fileName);
      onTaskChange(updated);
      setDocuments(await api.listDocuments(task.id));
      onToast('PDF-файл удален', 'info');
    } catch (error) {
      onToast(describeError(error), 'error');
    } finally {
      setSaving(false);
    }
  };

  const deleteGroundTruth = async () => {
    if (!window.confirm('Удалить эталонные данные?')) return;
    setSaving(true);
    try {
      const updated = await api.deleteGroundTruth(task.id);
      onTaskChange(updated);
      onToast('Эталонные данные удалены', 'info');
    } catch (error) {
      onToast(describeError(error), 'error');
    } finally {
      setSaving(false);
    }
  };

  const validate = async () => {
    setSaving(true);
    setUploadActivity({ kind: 'validate' });
    try {
      const report = await api.validateTask(task.id);
      setValidationReport(report);
      await onRefresh();
      onToast(report.is_valid ? 'Комплект проверен и готов к обработке' : 'В комплекте есть ошибки', report.is_valid ? 'success' : 'warning');
    } catch (error) {
      onToast(describeError(error), 'error');
    } finally {
      setSaving(false);
      setUploadActivity(null);
    }
  };

  const process = async (mode: ProcessRestartMode = 'from_start') => {
    if (task.status === 'done' && !window.confirm('Запустить обработку заново? Текущий результат будет заменен.')) return;
    if (task.status === 'error') {
      const message = mode === 'from_failed_tz'
        ? 'Продолжить обработку с места ошибки?'
        : 'Запустить обработку с начала?';
      if (!window.confirm(message)) return;
    }
    setRunning(true);
    try {
      const updated = await api.processTask(task.id, mode);
      onTaskChange(updated);
      setTab('processing');
      onToast('Обработка началась', 'success');
    } catch (error) {
      if (mode === 'from_failed_tz' && error instanceof ApiError) {
        setResumeDisabledReason(API_ERROR_LABEL[error.code] || userMessageFromText(error.message, 'Продолжить с места ошибки сейчас нельзя'));
      }
      const report = error instanceof ApiError && error.code.startsWith('ground_truth')
        ? validationReportFromApiError(error)
        : null;
      if (report) {
        setGroundTruthReport(report);
        setGroundTruthModalOpen(true);
      }
      onToast(describeError(error), 'error');
    } finally {
      setRunning(false);
    }
  };

  const downloadBlob = (blob: Blob, filename: string) => {
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  };

  const downloadSourceFile = async (
    kind: 'registry' | 'document' | 'groundTruth',
    fallbackName: string,
    fileName?: string,
  ) => {
    try {
      const { blob, filename } =
        kind === 'registry'
          ? await api.downloadRegistry(task.id)
          : kind === 'groundTruth'
            ? await api.downloadGroundTruth(task.id)
            : await api.downloadDocument(task.id, fileName || fallbackName);
      downloadBlob(blob, filename || fallbackName);
    } catch (error) {
      onToast(describeError(error), 'error');
    }
  };

  const downloadResult = async () => {
    setExporting(true);
    try {
      onToast(task.has_ground_truth
        ? 'Подготавливаем отчет и считаем метрики по эталонным данным'
        : 'Подготавливаем отчет с результатами обработки',
      'info');
      const { blob, filename } = await api.downloadResult(task.id);
      downloadBlob(blob, filename || task.result_file_name || 'result.xlsx');
      const mode = filename?.includes('_отчет_с_метриками') ? 'with_gt' : 'predictions';
      onToast(
        mode === 'with_gt'
          ? 'Отчет сформирован с эталонными данными'
          : 'Отчет сформирован без эталонных данных',
        mode === 'with_gt' ? 'success' : 'warning',
      );
    } catch (error) {
      onToast(describeError(error), 'error');
    } finally {
      setExporting(false);
    }
  };

  return (
    <section className="page page--detail">
      <header className="detail-header">
        <div className="breadcrumbs">
          <button type="button" onClick={onBack}>Задачи</button>
          <span>/</span>
          <span>{task.name}</span>
        </div>
        <div className="detail-heading">
          <div>
            <h1>{task.name}</h1>
            <div className="detail-meta">
              <StatusBadge status={task.status} />
              <span>{objectLabel}</span>
              <span>Создана: {formatDate(task.created_at)}</span>
            </div>
          </div>
          <div className="detail-actions">
            {canProcess && task.status === 'error' && (
              <div className="restart-actions">
                <Button onClick={() => process('from_start')} disabled={busy || running}>Запустить заново</Button>
                {!resumeDisabledReason && task.failed_tz_id && (
                  <Button variant="secondary" onClick={() => process('from_failed_tz')} disabled={busy || running}>
                    Продолжить с места ошибки
                  </Button>
                )}
              </div>
            )}
            {canProcess && task.status !== 'error' && (
              <Button onClick={() => process('from_start')} disabled={busy || running}>
                {task.status === 'done' ? 'Запустить заново' : 'Запустить обработку'}
              </Button>
            )}
            <Button variant="secondary" onClick={() => onRefresh()}>Обновить</Button>
            <Button variant="danger" onClick={() => onDelete(task)}>Удалить</Button>
          </div>
        </div>
      </header>

      <div className="tabs">
        {[
          ['main', 'Основное'],
          ['processing', 'Обработка'],
          ['export', 'Результаты'],
        ].map(([id, label]) => (
          <button key={id} type="button" className={tab === id ? 'active' : ''} onClick={() => setTab(id as Tab)}>
            {label}
          </button>
        ))}
      </div>

      <div className="detail-content">
        {tab === 'main' && (
          <div className="content-grid">
            <Panel title="Параметры задачи">
              <FormRow label="Название задачи">
                <input className="text-input" value={name} disabled={metadataLocked} onChange={(event) => setName(event.target.value)} />
              </FormRow>
              <FormRow label="Тип объекта">
                <select className="select-input" value={objectType} disabled={metadataLocked || objectTypes.length === 0} onChange={(event) => setObjectType(event.target.value)}>
                  {objectTypes.length === 0 && <option value="">Типы объектов не загружены</option>}
                  {objectType && !objectTypes.some((item) => item.code === objectType) && (
                    <option value={objectType}>{objectType}</option>
                  )}
                  {objectTypes.map((item) => (
                    <option key={item.code} value={item.code}>{item.title}</option>
                  ))}
                </select>
              </FormRow>
              <Button onClick={saveMetadata} disabled={metadataLocked || saving || !name.trim() || !objectType}>Сохранить</Button>
            </Panel>

            <Panel title="Исходный комплект">
              <div className="template-link-row">
                <span>Шаблон реестра</span>
                <a className="button button--secondary" href={api.registryTemplateUrl()} download>
                  Скачать шаблон
                </a>
              </div>
              <FileDrop
                label="Реестр в Excel"
                hint="Загрузите Excel-файл по шаблону реестра. RECPart можно оставить пустым, тогда он появится в проверке комплекта"
                accept=".xls,.xlsx"
                fileName={task.registry_file_name}
                disabled={sourceLocked || saving}
                loading={uploadActivity?.kind === 'registry'}
                loadingTitle={uploadActivity?.fileName || 'Загружаем реестр...'}
                loadingHint="Файл отправляется на сервер"
                onFile={(file) => upload('registry', file)}
                onDownload={
                  task.registry_file_name
                    ? () => downloadSourceFile('registry', task.registry_file_name || 'registry.xlsx')
                    : undefined
                }
              />
              <MultiFileDrop
                label="PDF-файлы"
                hint="Можно выбрать несколько PDF. Имена файлов должны совпадать с реестром"
                accept=".pdf"
                disabled={sourceLocked || saving}
                onFiles={uploadDocuments}
              />
              {documents.length > 0 ? (
                <div className="document-list">
                  {documents.map((doc) => (
                    <div className="file-card file-card--ready" key={doc.file_name}>
                      <div>
                        <span>{doc.file_name}</span>
                        <div className="task-subline">{Math.round(doc.size_bytes / 1024)} KB</div>
                      </div>
                      <div className="file-card__actions">
                        <button
                          type="button"
                          className="file-action file-action--download"
                          onClick={() => downloadSourceFile('document', doc.file_name, doc.file_name)}
                        >
                          Скачать
                        </button>
                        {!sourceLocked && (
                          <button type="button" className="file-action file-action--danger" onClick={() => deleteDocument(doc.file_name)}>
                            Удалить
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="source-note">Пока нет загруженных PDF-файлов.</div>
              )}
              <Button onClick={validate} disabled={sourceLocked || saving || !task.registry_file_name || documents.length === 0}>
                {uploadActivity?.kind === 'validate' ? 'Проверяем комплект...' : 'Проверить комплект'}
              </Button>
              {uploadActivity?.kind === 'validate' && (
                <div className="file-drop-progress" role="status">
                  <span className="spinner" aria-hidden="true" />
                  <span>Проверяем реестр, PDF и соответствие имён файлов. Это может занять до минуты.</span>
                </div>
              )}
            </Panel>

            <Panel title="Эталонные данные">
              {task.has_ground_truth && task.ground_truth_file_name && (
                <div className="file-card file-card--ready">
                  <div>
                    <span>{task.ground_truth_file_name}</span>
                    <div className="task-subline">Эталонные данные загружены и проверены</div>
                  </div>
                  <div className="file-card__actions">
                    <button
                      type="button"
                      className="file-action file-action--download"
                      onClick={() =>
                        downloadSourceFile('groundTruth', task.ground_truth_file_name || 'ground_truth.xlsx')
                      }
                    >
                      Скачать
                    </button>
                    {!groundTruthLocked && (
                      <button type="button" className="file-action file-action--danger" onClick={deleteGroundTruth}>
                        Удалить
                      </button>
                    )}
                  </div>
                </div>
              )}
              <FileDrop
                label={task.has_ground_truth ? 'Заменить эталонные данные' : 'Загрузить эталонные данные'}
                hint="Excel-файл с эталонными значениями"
                accept=".xls,.xlsx"
                fileName={uploadActivity?.kind === 'groundTruth' ? uploadActivity.fileName : task.ground_truth_file_name}
                disabled={groundTruthLocked || saving || !validationReport?.is_valid}
                loading={uploadActivity?.kind === 'groundTruth'}
                loadingTitle={uploadActivity?.fileName || 'Проверяем эталонные данные...'}
                loadingHint="Сверяем RECPart, атрибуты и выравнивание листов. Обычно 10–30 секунд."
                onFile={(file) => upload('groundTruth', file)}
              />
              {!validationReport?.is_valid && (
                <div className="source-note">
                  Сначала проверьте комплект. После изменения реестра, PDF-файлов или типа объекта эталонные данные нужно загрузить заново.
                </div>
              )}
              {validationReport?.is_valid && (
                <div className="source-note">
                  Эталонные данные проверяются автоматически при загрузке. Если файл отображается выше, проверка уже пройдена.
                  После изменения реестра или PDF-файлов эталонные данные нужно загрузить заново.
                </div>
              )}
              {hasSyntheticRecparts && (
                <div className="warning-box">
                  В реестре есть RECPart, заполненные автоматически. Используйте значения из проверки комплекта при подготовке эталонных данных, чтобы сопоставление прошло по тем же пакетам.
                </div>
              )}
            </Panel>

            <ValidationPanel report={validationReport} />
          </div>
        )}

        {tab === 'processing' && <ProcessingPanel task={task} />}

        {tab === 'export' && (
          <Panel title="Выгрузка результатов">
            {task.status !== 'done' ? (
              <div className="warning-box">Результаты появятся после успешной обработки задачи.</div>
            ) : (
              <div className="export-box">
                <div>
                  <div className="export-title">Итоговый Excel-отчет</div>
                  <div className="export-subtitle">
                    {task.has_ground_truth
                      ? 'При первом скачивании отчет будет сформирован с метками и метриками по эталонным данным. Это может занять несколько минут.'
                      : 'При первом скачивании отчет будет сформирован с результатами обработки, уверенностью и текстом исходных фрагментов.'}
                  </div>
                  {exporting && (
                    <div className="export-progress" role="status">
                      <span className="spinner" aria-hidden="true" />
                      <span>{task.has_ground_truth ? 'Подготавливаем отчет и считаем метки...' : 'Подготавливаем отчет...'}</span>
                    </div>
                  )}
                </div>
                <Button onClick={downloadResult} disabled={exporting}>
                  {exporting ? 'Готовится...' : 'Скачать отчет'}
                </Button>
              </div>
            )}
          </Panel>
        )}
      </div>
      {groundTruthModalOpen && groundTruthReport && (
        <ValidationIssuesModal
          title="Проверка эталонных данных"
          report={groundTruthReport}
          onClose={() => setGroundTruthModalOpen(false)}
        />
      )}
    </section>
  );
}

function CreateTaskModal({
  objectTypes,
  busy,
  onClose,
  onCreate,
}: {
  objectTypes: ObjectType[];
  busy: boolean;
  onClose: () => void;
  onCreate: (payload: { name: string; object_type: string }) => void;
}) {
  const [name, setName] = useState('');
  const [objectType, setObjectType] = useState('');

  return (
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal">
        <div className="modal-header">
          <h2>Создать задачу</h2>
          <button type="button" onClick={onClose}>×</button>
        </div>
        <div className="modal-body">
          <FormRow label="Название задачи">
            <input className="text-input" value={name} onChange={(event) => setName(event.target.value)} autoFocus />
          </FormRow>
          <FormRow label="Тип объекта">
            <select className="select-input" value={objectType} disabled={objectTypes.length === 0} onChange={(event) => setObjectType(event.target.value)}>
              <option value="" disabled>{objectTypes.length === 0 ? 'Типы объектов не загружены' : 'Выберите тип объекта'}</option>
              {objectTypes.map((item) => (
                <option key={item.code} value={item.code}>{item.title}</option>
              ))}
            </select>
          </FormRow>
        </div>
        <div className="modal-footer">
          <Button variant="secondary" onClick={onClose}>Отмена</Button>
          <Button onClick={() => onCreate({ name: name.trim(), object_type: objectType })} disabled={busy || !name.trim() || !objectType}>
            Создать
          </Button>
        </div>
      </div>
    </div>
  );
}

function StartupErrorScreen({ error }: { error: StartupErrorState }) {
  const title = error.kind === 'backend_unavailable' ? 'Сервис временно недоступен' : 'Не удалось загрузить данные';
  return (
    <section className="page">
      <header className="page-header">
        <div>
          <h1>{title}</h1>
          <p>{error.message}</p>
        </div>
      </header>
      <div className="warning-box">
        Стартовая загрузка не выполнена. Обновите страницу после восстановления сервиса.
      </div>
      <div className="muted-box">{error.technical}</div>
    </section>
  );
}

function ProcessingPanel({ task }: { task: Task }) {
  const activeIndex = task.progress_step ? PROCESSING_STEPS.indexOf(task.progress_step) : -1;
  const hasTzProgress = Boolean(task.progress_tz_total && task.progress_tz_total > 0);
  const tzTotal = task.progress_tz_total || 0;
  const currentTzIndex = task.progress_tz_index || 0;
  const completedTzCount = task.status === 'done' || task.progress_step === 'export'
    ? tzTotal
    : Math.max(0, currentTzIndex - 1);
  const tzProgressPercent = hasTzProgress
    ? Math.min(100, Math.round((completedTzCount / tzTotal) * 100))
    : 0;
  const currentTzLabel = task.progress_tz_id && currentTzIndex && tzTotal
    ? `Обработка пакета ${formatPackageLabel(task.progress_tz_id, task.progress_execution_variant)}: ${currentTzIndex}/${tzTotal}`
    : null;
  const currentMessage = processingMessage(task.progress_message, task.progress_step);
  const errorMessage = userMessageFromText(task.error_message, 'Обработка остановлена из-за ошибки');

  return (
    <Panel title="Ход обработки">
      <div className="processing-summary">
        {task.status === 'processing' && currentMessage}
        {task.status === 'done' && 'Обработка завершена'}
        {task.status === 'error' && errorMessage}
        {(task.status === 'draft' || task.status === 'ready') && 'Когда все файлы будут загружены и проверены, можно запускать обработку.'}
      </div>
      {hasTzProgress && (
        <div className="tz-progress" aria-label="Прогресс обработки пакетов">
          <div className="tz-progress__header">
            <span>
              {task.status === 'processing' && currentTzLabel
                ? currentTzLabel
                : `Обработано пакетов: ${completedTzCount}/${tzTotal}`}
            </span>
            <span>{tzProgressPercent}%</span>
          </div>
          <div className="tz-progress__bar">
            <div className="tz-progress__fill" style={{ width: `${tzProgressPercent}%` }} />
          </div>
        </div>
      )}
      {task.status === 'error' && task.failed_tz_id && (
        <div className="warning-box">
          Пакет {formatPackageLabel(task.failed_tz_id, task.failed_execution_variant)} завершился с ошибкой{task.failed_tz_index && task.progress_tz_total ? `: ${task.failed_tz_index}/${task.progress_tz_total}` : ''}
        </div>
      )}
      <div className="steps">
        {PROCESSING_STEPS.map((step, index) => {
          const done = task.status === 'done' || (task.status === 'processing' && activeIndex > index);
          const active = task.status === 'processing' && activeIndex === index;
          return (
            <div className={`step ${done ? 'step--done' : ''} ${active ? 'step--active' : ''}`} key={step}>
              <div className="step__marker">{done ? '✓' : index + 1}</div>
              <div>
                <div className="step__title">{STEP_LABEL[step] || step}</div>
                {active && <div className="step__message">{currentMessage}</div>}
              </div>
            </div>
          );
        })}
      </div>
    </Panel>
  );
}

function ValidationPanel({ report }: { report: ValidationReport | null }) {
  if (!report) {
    return (
      <Panel title="Проверка комплекта">
        <div className="muted-box">Результат проверки появится после проверки комплекта.</div>
      </Panel>
    );
  }

  return (
    <Panel title="Проверка комплекта">
      <div className={report.is_valid ? 'success-box' : 'warning-box'}>
        {report.is_valid ? `Проверка пройдена. Пакетов: ${report.packages.length}` : `Найдены ошибки: ${report.issues.length}`}
      </div>
      {report.packages.some((item) => item.recpart_source === 'synthetic') && (
        <div className="warning-box">
          В загруженном реестре не было RECPart, поэтому система создала их автоматически. Для сопоставления с эталонными данными используйте значения из колонки RECPart ниже.
        </div>
      )}
      {report.issues.length > 0 && (
        <div className="issue-list">
          {report.issues.map((issue, index) => (
            <div className="issue" key={`${issue.code}-${index}`}>
              <div className="issue__title">{issue.message}</div>
              <div className="issue__meta">
                {issue.tz_id && <span>Пакет: {issue.tz_id}</span>}
                {issue.file_name && <span>Файл: {issue.file_name}</span>}
                <span>{issue.code}</span>
              </div>
            </div>
          ))}
        </div>
      )}
      {report.packages.length > 0 && (
        <div className="package-list">
          <div className="package-table__header" aria-hidden="true">
            <span>Основной файл</span>
            <span>Файлы-дополнения</span>
            <span>RECPart</span>
            <span>ТЗ</span>
          </div>
          {report.packages.slice(0, 8).map((item) => {
            const supplementFiles = listSupplementFiles(item);
            return (
              <div className="package-row" key={item.package_id || item.tz_id}>
                <div className="package-cell">
                  <div className="package-cell__label">Основной файл</div>
                  {item.main_file_name}
                </div>
                <div className="package-cell">
                  <div className="package-cell__label">Файлы-дополнения</div>
                  {supplementFiles.length > 0 ? (
                    <div className="package-file-list">
                      {supplementFiles.map((fileName, index) => (
                        <div className="package-file-list__item" key={`${item.tz_id}-${fileName}-${index}`}>
                          {fileName}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <span className="package-empty">Нет</span>
                  )}
                </div>
                <div className="package-cell">
                  <div className="package-cell__label">RECPart</div>
                  {item.recpart || 'не задан'}
                </div>
                <div className="package-cell">
                  <div className="package-cell__label">ТЗ</div>
                  {item.tz_id}
                </div>
              </div>
            );
          })}
          {report.packages.length > 8 && <div className="package-more">и еще {report.packages.length - 8}</div>}
        </div>
      )}
    </Panel>
  );
}

function ValidationIssuesModal({
  title,
  report,
  onClose,
}: {
  title: string;
  report: ValidationReport;
  onClose: () => void;
}) {
  return (
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal modal--wide">
        <div className="modal-header">
          <h2>{title}</h2>
          <button type="button" onClick={onClose}>×</button>
        </div>
        <div className="modal-body">
          <div className={report.is_valid ? 'success-box' : 'warning-box'}>
            {report.is_valid ? 'Эталонные данные соответствуют текущему комплекту.' : `Найдены ошибки: ${report.issues.length}`}
          </div>
          {report.issues.length > 0 && (
            <div className="issue-list issue-list--modal">
              {report.issues.map((issue, index) => (
                <div className="issue" key={`${issue.code}-${index}`}>
                  <div className="issue__title">{issue.message}</div>
                  <div className="issue__meta">
                    {issue.field && <span>Поле: {issue.field}</span>}
                    {issue.tz_id && <span>Пакет: {issue.tz_id}</span>}
                    {issue.file_name && <span>Файл: {issue.file_name}</span>}
                    <span>{issue.code}</span>
                  </div>
                  {Object.keys(issue.details || {}).length > 0 && (
                    <div className="issue__details">
                      {Object.entries(issue.details).map(([key, value]) => (
                        <div className="issue__detail-row" key={key}>
                          <span>{key}</span>
                          <code>{formatIssueDetail(value)}</code>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="modal-footer">
          <Button onClick={onClose}>Закрыть</Button>
        </div>
      </div>
    </div>
  );
}

function formatIssueDetail(value: unknown): string {
  if (Array.isArray(value)) return value.map((item) => String(item)).join(', ');
  if (value && typeof value === 'object') return JSON.stringify(value, null, 2);
  if (value === null || value === undefined) return 'Н/Д';
  return String(value);
}

function listSupplementFiles(item: TzPackage): string[] {
  return Object.entries(item.supplements_by_index)
    .sort(([left], [right]) => Number(left) - Number(right))
    .map(([, fileName]) => fileName)
    .filter((fileName): fileName is string => Boolean(fileName));
}

function FileDrop({
  label,
  hint,
  accept,
  fileName,
  disabled,
  loading,
  loadingTitle,
  loadingHint,
  onFile,
  onClear,
  onDownload,
}: {
  label: string;
  hint: string;
  accept: string;
  fileName?: string | null;
  disabled?: boolean;
  loading?: boolean;
  loadingTitle?: string;
  loadingHint?: string;
  onFile: (file: File) => void;
  onClear?: () => void;
  onDownload?: () => void;
}) {
  const ref = useRef<HTMLInputElement | null>(null);
  const showReady = Boolean(fileName) && !loading;
  const uploadDisabled = Boolean(disabled);
  const locked = uploadDisabled && showReady;
  const inactive = uploadDisabled && !showReady && !loading;

  return (
    <div
      className={`file-drop ${showReady ? 'file-drop--ready' : ''} ${loading ? 'file-drop--loading' : ''} ${locked ? 'file-drop--locked' : ''} ${inactive ? 'file-drop--inactive' : ''}`}
      onClick={() => !uploadDisabled && !loading && ref.current?.click()}
      aria-busy={loading || undefined}
    >
      <div className="file-drop__icon" aria-hidden="true">
        {loading ? <span className="spinner" /> : showReady ? '✓' : '↑'}
      </div>
      <div className="file-drop__body">
        <div className="file-drop__title">{loading ? loadingTitle || label : fileName || label}</div>
        <div className="file-drop__hint">
          {loading ? loadingHint || 'Проверяем файл на сервере...' : fileName ? hint : `${hint}. Нажмите для выбора файла.`}
        </div>
      </div>
      {onDownload && showReady && (
        <button
          className="file-drop__download"
          type="button"
          onClick={(event) => {
            event.stopPropagation();
            onDownload();
          }}
        >
          Скачать
        </button>
      )}
      {onClear && !loading && (
        <button
          className="file-drop__clear"
          type="button"
          onClick={(event) => {
            event.stopPropagation();
            onClear();
          }}
        >
          Удалить
        </button>
      )}
      <input
        ref={ref}
        hidden
        type="file"
        accept={accept}
        onChange={(event) => {
          const file = event.currentTarget.files?.[0];
          if (file) onFile(file);
          event.currentTarget.value = '';
        }}
      />
    </div>
  );
}
function MultiFileDrop({
  label,
  hint,
  accept,
  disabled,
  onFiles,
}: {
  label: string;
  hint: string;
  accept: string;
  disabled?: boolean;
  onFiles: (files: FileList) => void;
}) {
  const ref = useRef<HTMLInputElement | null>(null);

  return (
    <div className={`file-drop ${disabled ? 'file-drop--inactive' : ''}`} onClick={() => !disabled && ref.current?.click()}>
      <div className="file-drop__icon">↑</div>
      <div className="file-drop__body">
        <div className="file-drop__title">{label}</div>
        <div className="file-drop__hint">{`${hint}. Нажмите для выбора файлов.`}</div>
      </div>
      <input
        ref={ref}
        hidden
        multiple
        type="file"
        accept={accept}
        onChange={(event) => {
          const files = event.currentTarget.files;
          if (files && files.length > 0) onFiles(files);
          event.currentTarget.value = '';
        }}
      />
    </div>
  );
}

function FileSummary({ task }: { task: Task }) {
  const items = [
    task.registry_file_name ? 'реестр' : null,
    extractReport(task)?.packages?.length ? 'PDF-файлы' : null,
    task.has_ground_truth ? 'эталонные данные' : null,
  ].filter(Boolean);
  return <span className="file-summary">{items.length ? items.join(', ') : 'ничего не загружено'}</span>;
}

function StatusBadge({ status }: { status: TaskStatus }) {
  return <span className={`status status--${status}`}>{STATUS_LABEL[status]}</span>;
}

function Button({
  children,
  variant = 'primary',
  disabled,
  onClick,
}: {
  children: ReactNode;
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger';
  disabled?: boolean;
  onClick?: () => void;
}) {
  return (
    <button className={`button button--${variant}`} disabled={disabled} type="button" onClick={(event) => {
      event.stopPropagation();
      onClick?.();
    }}>
      {children}
    </button>
  );
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel">
      <h2>{title}</h2>
      {children}
    </section>
  );
}

function FormRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="form-row">
      <span>{label}</span>
      {children}
    </label>
  );
}

function Toast({ toast, onClose }: { toast: NonNullable<ToastState>; onClose: () => void }) {
  useEffect(() => {
    const timeout = window.setTimeout(onClose, 3500);
    return () => window.clearTimeout(timeout);
  }, [onClose]);

  return (
    <div className={`toast toast--${toast.type}`}>
      <span>{toast.message}</span>
      <button type="button" onClick={onClose}>×</button>
    </div>
  );
}
