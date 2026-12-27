import type {
  AgentMode,
  ApplicationItem,
  BigTechCompany,
  EvalResponse,
  HealthResponse,
  JobsSearchResponse,
  KnowledgeDocument,
  KnowledgeItem,
  SettingsResponse,
  SettingsUpdate,
  SkillItem,
  SseEvent,
  TraceSummary,
  WeaknessItem,
} from './types';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function parseError(res: Response): Promise<ApiError> {
  let message = `请求失败 (${res.status})`;
  const text = await res.text().catch(() => '');
  try {
    const parsed = JSON.parse(text);
    if (parsed?.detail) message = String(parsed.detail);
    else if (text) message = text;
  } catch {
    if (text) message = text;
  }
  return new ApiError(message, res.status);
}

async function jsonRequest<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) throw await parseError(res);
  return res.json() as Promise<T>;
}

export const api = {
  deleteThread: (threadId: string) =>
    jsonRequest<{ deleted: boolean; thread_id: string; deleted_traces: number }>(
      `/api/threads/${encodeURIComponent(threadId)}`, { method: 'DELETE' }),
  getHealth: () => jsonRequest<HealthResponse>('/api/health'),
  getSettings: () => jsonRequest<SettingsResponse>('/api/settings'),
  updateSettings: (payload: SettingsUpdate) =>
    jsonRequest<SettingsResponse>('/api/settings', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getApplications: () => jsonRequest<{ items: ApplicationItem[] }>('/api/applications'),
  upsertApplication: (payload: Partial<ApplicationItem>) =>
    jsonRequest<ApplicationItem>('/api/applications', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteApplication: (id: number) =>
    jsonRequest<{ deleted: boolean; id: number }>(`/api/applications/${id}`, {
      method: 'DELETE',
    }),

  getKnowledge: () => jsonRequest<{ items: KnowledgeItem[] }>('/api/knowledge'),
  updateKnowledgeCategory: (filename: string, category: 'resume' | 'notes' | 'jd') =>
    jsonRequest<KnowledgeItem>(`/api/knowledge/${encodeURIComponent(filename)}`, {
      method: 'PATCH',
      body: JSON.stringify({ category }),
    }),
  getDocument: (filename: string, signal: AbortSignal) =>
    jsonRequest<KnowledgeDocument>(`/api/knowledge/${encodeURIComponent(filename)}`, { signal }),
  uploadKnowledge: (payload: {
    filename: string;
    content: string;
    category: string;
    overwrite?: boolean;
  }) =>
    jsonRequest<KnowledgeItem>('/api/knowledge', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  importImageKnowledge: async (payload: {
    file: File;
    filename: string;
    category: string;
    overwrite?: boolean;
    useVisionLlm?: boolean;
  }) => {
    const form = new FormData();
    form.append('file', payload.file);
    form.append('filename', payload.filename);
    form.append('category', payload.category);
    form.append('overwrite', String(Boolean(payload.overwrite)));
    form.append('use_vision_llm', String(Boolean(payload.useVisionLlm)));
    const res = await fetch('/api/knowledge/import-image', { method: 'POST', body: form });
    if (!res.ok) throw await parseError(res);
    return res.json() as Promise<{ item: KnowledgeItem; ocr_engine: string; extracted_text: string }>;
  },
  importUrlKnowledge: (payload: {
    url: string;
    filename?: string;
    category: string;
    overwrite?: boolean;
  }) =>
    jsonRequest<{ item: KnowledgeItem }>('/api/knowledge/import-url', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  importLocalRepoKnowledge: (payload: {
    repo_path: string;
    filename?: string;
    focus?: string;
    category?: string;
    save_to_knowledge?: boolean;
    overwrite?: boolean;
  }) =>
    jsonRequest<{
      analysis: {
        status: string;
        repo_name: string;
        total_files_scanned: number;
        frameworks: string[];
        languages: Record<string, number>;
        markdown_report: string;
      };
      item: KnowledgeItem | null;
    }>('/api/knowledge/import-local-repo', {
      method: 'POST',
      body: JSON.stringify({
        category: 'notes',
        save_to_knowledge: true,
        overwrite: false,
        ...payload,
      }),
    }),
  deleteKnowledge: (filename: string) =>
    jsonRequest<{ deleted: boolean }>(`/api/knowledge/${encodeURIComponent(filename)}`, {
      method: 'DELETE',
    }),

  getJobCompanies: () => jsonRequest<{ items: BigTechCompany[] }>('/api/jobs/companies'),
  addJobSource: (name: string, portal_url: string) =>
    jsonRequest<BigTechCompany>('/api/jobs/custom-sources', {
      method: 'POST', body: JSON.stringify({ name, portal_url }),
    }),
  deleteJobSource: (id: number) =>
    jsonRequest<{ deleted: boolean; id: number }>(`/api/jobs/custom-sources/${id}`, { method: 'DELETE' }),
  searchBigTechJobs: (
    params: { companies?: string; keyword?: string; limit?: number; refresh?: boolean },
    signal?: AbortSignal,
  ) => {
    const q = new URLSearchParams();
    if (params.companies) q.set('companies', params.companies);
    if (params.keyword) q.set('keyword', params.keyword);
    if (params.limit) q.set('limit', String(params.limit));
    if (params.refresh) q.set('refresh', 'true');
    return jsonRequest<JobsSearchResponse>(`/api/jobs/search?${q.toString()}`, { signal });
  },

  getMemory: (userId = 'default') =>
    jsonRequest<{ weaknesses: WeaknessItem[] }>(`/api/memory?user_id=${encodeURIComponent(userId)}`),
  deleteMemory: (id: number) =>
    jsonRequest<{ deleted: boolean }>(`/api/memory/${id}`, { method: 'DELETE' }),

  getSkills: () => jsonRequest<{ items: SkillItem[] }>('/api/skills'),
  getTraces: (limit = 20) => jsonRequest<{ items: TraceSummary[] }>(`/api/traces?limit=${limit}`),
  getLatestEval: () => jsonRequest<EvalResponse>('/api/eval/latest'),
  runEval: () => jsonRequest<EvalResponse>('/api/eval/run', { method: 'POST' }),
};

function parseFrame(frame: string): SseEvent | null {
  const lines = frame.split(/\r?\n/).filter((line) => line && !line.startsWith(':'));
  if (!lines.length) return null;
  const data = lines.filter((line) => line.startsWith('data:')).map((line) => line.slice(5).trimStart());
  let event: SseEvent;
  try {
    event = JSON.parse(data.join('\n'));
  } catch {
    throw new Error('无法解析流式回复');
  }
  if (!validEvent(event)) throw new Error('流式事件数据异常');
  return event;
}

function validEvent(event: SseEvent): boolean {
  if (!event?.data || typeof event.data !== 'object' || Array.isArray(event.data)) return false;
  const { type, data } = event;
  const isText = (value: unknown) => typeof value === 'string';
  switch (type) {
    case 'run_start':
      return isText(data.trace_id) && isText(data.thread_id);
    case 'token':
      return isText(data.content);
    case 'node':
      return isText(data.node) && ['running', 'completed', 'interrupted', 'error'].includes(data.status)
        && (data.summary === undefined || isText(data.summary));
    case 'skill':
      return [data.name, data.title, data.description, data.path].every(isText);
    case 'tool':
      return isText(data.tool_name) && isText(data.via) && ['running', 'completed', 'error'].includes(data.status)
        && (data.result_preview === undefined || isText(data.result_preview));
    case 'rag':
      return Array.isArray(data.hits) && data.hits.every(hit =>
        typeof hit?.score === 'number' && isText(hit.source) && isText(hit.snippet));
    case 'memory':
      return Array.isArray(data.items) && data.items.every(item => isText(item?.topic));
    case 'ml_score':
      return typeof data.score === 'number' && [data.matched_skills, data.missing_skills]
        .every(skills => Array.isArray(skills) && skills.every(isText));
    case 'approval_required':
      return [data.approval_id, data.thread_id, data.tool_name, data.summary].every(isText);
    case 'trace':
      return [data.total_duration_ms, data.prompt_tokens, data.completion_tokens].every(Number.isFinite)
        && (data.estimated_cost_cny === null || Number.isFinite(data.estimated_cost_cny));
    case 'error':
      return isText(data.message) && Boolean(data.message);
    case 'done':
      return typeof data.interrupted === 'boolean' && isText(data.thread_id);
    default:
      return false;
  }
}

async function consumeSse(
  url: string,
  body: Record<string, unknown>,
  onEvent: (evt: SseEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  });

  if (!res.ok || !res.body) {
    throw await parseError(res);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder('utf-8', { fatal: true });
  let buffer = '';

  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = done ? '' : frames.pop() || '';
      for (const frame of frames) {
        const event = parseFrame(frame);
        if (!event) continue;
        if ('thread_id' in event.data && event.data.thread_id !== body.thread_id) {
          throw new Error('流式回复与当前会话不匹配');
        }
        onEvent(event);
        if (event.type === 'done') return;
      }
      if (done) throw new Error('连接中断，回复未完成');
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}

export function streamChat(
  params: { thread_id: string; message: string; mode: AgentMode; user_id?: string },
  onEvent: (evt: SseEvent) => void,
  signal?: AbortSignal,
) {
  return consumeSse('/api/chat/stream', { user_id: 'default', ...params }, onEvent, signal);
}

export function streamApproval(
  params: { thread_id: string; approval_id: string; approved: boolean; comment?: string },
  onEvent: (evt: SseEvent) => void,
  signal?: AbortSignal,
) {
  return consumeSse('/api/chat/approve', params, onEvent, signal);
}
