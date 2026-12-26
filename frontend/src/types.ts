export type AgentMode = 'auto' | 'jd-analyzer' | 'mock-interviewer' | 'app-tracker';

export type NavTab = 'workspace' | 'jobs' | 'applications' | 'knowledge' | 'settings';

export interface HealthResponse {
  status: string;
  llm_configured: boolean;
  demo_mode: boolean;
  model: string;
  mcp_tools: string[];
  skills_loaded: string[];
  knowledge_count: number;
}

export interface SettingsResponse {
  api_base_url: string;
  api_key_masked: string;
  has_api_key: boolean;
  model: string;
  temperature: number;
  demo_mode: boolean;
}

export interface SettingsUpdate {
  api_base_url?: string;
  api_key?: string;
  model?: string;
  temperature?: number;
  demo_mode?: boolean;
}

export interface ApplicationItem {
  id: number;
  company: string;
  role: string;
  status: string;
  jd_url: string;
  match_score: number | null;
  next_interview_at: string;
  notes: string;
  updated_at: string;
}

export interface KnowledgeItem {
  filename: string;
  category: string;
  size_bytes: number;
  updated_at: string;
  preview: string;
}

export interface KnowledgeDocument extends Omit<KnowledgeItem, 'preview'> {
  content: string;
}

export interface WeaknessItem {
  id: number;
  topic: string;
  severity: string;
  note: string;
  count: number;
  updated_at: string;
}

export interface SkillItem {
  name: string;
  title: string;
  description: string;
  triggers: string[];
  path: string;
}

export interface BigTechCompany {
  key: string;
  name: string;
  portal_url: string;
  custom: boolean;
  id?: number;
}

export interface BigTechJob {
  id: string;
  company: string;
  company_key: string;
  title: string;
  category: string;
  city: string;
  department: string;
  recruit_type: string;
  description: string;
  requirement: string;
  url: string;
  portal_url: string;
}

export interface BigTechJobSourceStatus {
  company: string;
  company_key: string;
  portal_url: string;
  status: 'ok' | 'error';
  count: number;
  error: string;
}

export interface JobsSearchResponse {
  items: BigTechJob[];
  sources: BigTechJobSourceStatus[];
  keyword: string;
}

export interface TraceSummary {
  trace_id: string;
  thread_id: string;
  mode: string;
  skill_name: string;
  total_duration_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  status: string;
  created_at: string;
}

export interface EvalDimension {
  key: string;
  label: string;
  score: number;
  passed: number;
  total: number;
  avg_ms: number;
}

export interface EvalReport {
  generated_at: string;
  overall_score: number;
  passed_cases: number;
  total_cases: number;
  p50_ms: number;
  p95_ms: number;
  dimensions: EvalDimension[];
}

export interface EvalResponse {
  available: boolean;
  report: EvalReport | null;
}

export interface NodeEventData {
  node: string;
  status: 'running' | 'completed' | 'interrupted' | 'error';
  duration_ms?: number;
  summary?: string;
}

export interface SkillEventData {
  name: string;
  title: string;
  description: string;
  path: string;
}

export interface RagHit {
  source: string;
  chunk_id: string;
  score: number;
  snippet: string;
}

export interface ToolEventData {
  tool_name: string;
  via: string;
  status: 'running' | 'completed' | 'error';
  duration_ms?: number;
  arguments?: Record<string, unknown>;
  result_preview?: string;
  structured_result?: Record<string, unknown>;
}

export interface MlScoreData {
  score: number;
  matched_skills: string[];
  missing_skills: string[];
  feature_breakdown?: Record<string, number>;
  explanation?: string;
}

export interface MemoryEventData {
  action: 'read' | 'write';
  items: Array<{
    id?: number;
    topic: string;
    severity?: string;
    note?: string;
  }>;
}

export interface ApprovalRequest {
  approval_id: string;
  thread_id: string;
  action_type: string;
  summary: string;
  tool_name: string;
  arguments: Record<string, unknown>;
}

export interface TraceMetrics {
  trace_id: string;
  total_duration_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_cny: number | null;
  is_demo: boolean;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  isError?: boolean;
  errorCode?: string;
}

export interface TelemetryState {
  traceId: string | null;
  nodes: Record<string, NodeEventData>;
  activeSkill: SkillEventData | null;
  ragQuery: string | null;
  ragHits: RagHit[];
  tools: ToolEventData[];
  mlScore: MlScoreData | null;
  memoryEvents: MemoryEventData[];
  metrics: TraceMetrics | null;
}

export interface ChatSession {
  id: string;
  title: string;
  mode: AgentMode;
  updatedAt: number;
  messages: ChatMessage[];
  telemetry: TelemetryState;
  pendingApproval: ApprovalRequest | null;
}

export type SseEvent =
  | { type: 'run_start'; data: { trace_id: string; thread_id: string; mode: AgentMode } }
  | { type: 'node'; data: NodeEventData }
  | { type: 'skill'; data: SkillEventData }
  | { type: 'rag'; data: { query: string; hits: RagHit[] } }
  | { type: 'tool'; data: ToolEventData }
  | { type: 'ml_score'; data: MlScoreData }
  | { type: 'memory'; data: MemoryEventData }
  | { type: 'approval_required'; data: ApprovalRequest }
  | { type: 'token'; data: { content: string } }
  | { type: 'trace'; data: TraceMetrics }
  | { type: 'error'; data: { message: string; code?: string } }
  | { type: 'done'; data: { thread_id: string; interrupted: boolean } };
