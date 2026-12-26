import type {
  AgentMode,
  ApplicationItem,
  BigTechCompany,
  EvalResponse,
  HealthResponse,
  JobsSearchResponse,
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
  searchBigTechJobs: (params: { companies?: string; keyword?: string; limit?: number }) => {
    const q = new URLSearchParams();
    if (params.companies) q.set('companies', params.companies);
    if (params.keyword) q.set('keyword', params.keyword);
    if (params.limit) q.set('limit', String(params.limit));
    return jsonRequest<JobsSearchResponse>(`/api/jobs/search?${q.toString()}`);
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
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const parts = buffer.split('\n\n');
    buffer = parts.pop() || '';

    for (const part of parts) {
      const lines = part.split(/\r?\n/);
      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed.startsWith('data:')) continue;
        const raw = trimmed.slice(5).trim();
        if (!raw) continue;
        try {
          const parsed = JSON.parse(raw) as SseEvent;
          onEvent(parsed);
        } catch {
          // ignore keepalive frames
        }
      }
    }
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
