import { useCallback, useEffect, useRef, useState } from 'react';
import { api, streamApproval, streamChat } from './api';
import { ApplicationsView } from './components/ApplicationsView';
import { ChatWorkspace } from './components/ChatWorkspace';
import { InspectorPanel } from './components/InspectorPanel';
import { JobsRadarView } from './components/JobsRadarView';
import { KnowledgeMemoryView } from './components/KnowledgeMemoryView';
import { Modal } from './components/Modal';
import { QuickStartModal } from './components/QuickStartModal';
import { SettingsView } from './components/SettingsView';
import { TopNav } from './components/TopNav';
import type {
  AgentMode,
  BigTechJob,
  ChatMessage,
  ChatSession,
  HealthResponse,
  NavTab,
  SseEvent,
  TelemetryState,
} from './types';

function createEmptyTelemetry(): TelemetryState {
  return {
    traceId: null,
    nodes: {},
    activeSkill: null,
    ragQuery: null,
    ragHits: [],
    tools: [],
    mlScore: null,
    memoryEvents: [],
    metrics: null,
  };
}

function makeId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `id-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
}

function formatNow() {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

const HISTORY_KEY = 'career-copilot.sessions.v1';

function newSession(mode: AgentMode = 'auto'): ChatSession {
  return {
    id: makeId(), title: '', mode, updatedAt: Date.now(),
    messages: [], telemetry: createEmptyTelemetry(), pendingApproval: null,
  };
}

function settleSession(session: ChatSession): ChatSession {
  const { telemetry } = session;
  const nodes = { ...telemetry.nodes };
  for (const node of Object.values(nodes)) {
    if (node.status === 'running') {
      nodes[node.node] = { ...node, status: 'interrupted', summary: '已中断' };
    }
  }
  return {
    ...session,
    messages: session.messages.filter(m => m.content),
    telemetry: { ...telemetry, nodes },
  };
}

function loadHistory(): ChatSession[] {
  try {
    const saved: ChatSession[] = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
    const sessions = saved.filter(s => s?.id && s.telemetry?.nodes && s.messages?.length).map(settleSession);
    if (sessions.length) return sessions;
  } catch {
    // Storage may be unavailable in private browsing.
  }
  return [newSession()];
}

function applyEvent(session: ChatSession, assistantId: string, event: SseEvent): ChatSession {
  const { type, data } = event;
  const t = session.telemetry;
  let telemetry: TelemetryState;
  switch (type) {
    case 'run_start':
      telemetry = { ...t, traceId: data.trace_id };
      break;
    case 'node':
      telemetry = { ...t, nodes: { ...t.nodes, [data.node]: data } };
      break;
    case 'skill':
      telemetry = { ...t, activeSkill: data };
      break;
    case 'rag':
      telemetry = { ...t, ragQuery: data.query, ragHits: data.hits };
      break;
    case 'tool': {
      const tools = [...t.tools];
      const index = tools.findIndex(tool => tool.tool_name === data.tool_name && tool.status === 'running');
      tools[index < 0 ? tools.length : index] = data;
      telemetry = { ...t, tools };
      break;
    }
    case 'ml_score':
      telemetry = { ...t, mlScore: data };
      break;
    case 'memory':
      telemetry = { ...t, memoryEvents: [...t.memoryEvents, data] };
      break;
    case 'trace':
      telemetry = { ...t, metrics: data };
      break;
    case 'approval_required':
      return { ...session, pendingApproval: data };
    case 'token':
    case 'error':
      return {
        ...session,
        messages: session.messages.map(m => {
          if (m.id !== assistantId) return m;
          if (type === 'token') return { ...m, content: m.content + data.content };
          return {
            ...m, isError: true, errorCode: data.code,
            content: [m.content, data.message].filter(Boolean).join('\n\n'),
          };
        }),
      };
    case 'done': {
      const reply = session.messages.find(m => m.id === assistantId);
      const retry = reply?.isError && reply.errorCode !== 'INVALID_APPROVAL';
      return data.interrupted || retry ? session : { ...session, pendingApproval: null };
    }
  }
  return { ...session, telemetry };
}

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>('workspace');
  const [guideOpen, setGuideOpen] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);

  const [sessions, setSessions] = useState(loadHistory);
  const [current] = sessions;
  const [deleteId, setDeleteId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState('');
  const deleteTarget = sessions.find(session => session.id === deleteId);
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [isStreaming, setIsStreaming] = useState(false);
  const [storageError, setStorageError] = useState(false);
  const active = useRef<{ threadId: string; runId: string; controller: AbortController } | null>(null);

  useEffect(() => {
    const save = () => {
      try {
        localStorage.setItem(HISTORY_KEY, JSON.stringify(sessions.filter(s => s.messages.length)));
        setStorageError(false);
      } catch {
        setStorageError(true);
      }
    };
    if (!isStreaming) return save();
    const timer = window.setTimeout(save, 300);
    window.addEventListener('pagehide', save);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('pagehide', save);
    };
  }, [sessions, isStreaming]);

  const refreshHealth = useCallback(async () => {
    try {
      const h = await api.getHealth();
      setHealth(h);
    } catch {
      setHealth(null);
    }
  }, []);

  useEffect(() => {
    void refreshHealth();
  }, [refreshHealth]);

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'auto' });
  }, [activeTab]);

  const updateSession = (id: string, update: (s: ChatSession) => ChatSession) => {
    setSessions(prev => prev.map(s => s.id === id ? update(s) : s));
  };

  const stop = () => {
    const run = active.current;
    if (!run) return;
    active.current = null;
    run.controller.abort();
    updateSession(run.threadId, settleSession);
    setIsStreaming(false);
  };

  const switchSession = (session: ChatSession) => {
    if (session.id === current.id) return;
    stop();
    setSessions(prev => [session, ...prev.filter(s => s.id !== session.id && s.messages.length)]);
  };

  const closeDelete = () => {
    if (deleting) return;
    setDeleteId(null);
    setDeleteError('');
  };

  const deleteSession = async () => {
    if (!deleteTarget || deleting) return;
    const { id } = deleteTarget;
    setDeleting(true);
    setDeleteError('');
    if (active.current?.threadId === id) stop();
    try {
      await api.deleteThread(id);
      const empty = newSession(current.mode);
      setSessions(prev => {
        const remaining = prev.filter(session => session.id !== id);
        return remaining.length ? remaining : [empty];
      });
      setDeleteId(null);
    } catch (err) {
      setDeleteError(`删除失败，已保留本地对话。${err instanceof Error ? err.message : '请稍后重试。'}`);
    } finally {
      setDeleting(false);
    }
  };

  const runStream = async (
    threadId: string,
    request: (onEvent: (event: SseEvent) => void, signal: AbortSignal) => Promise<void>,
  ) => {
    const runId = makeId();
    const controller = new AbortController();
    active.current = { threadId, runId, controller };
    const isCurrent = () => active.current?.runId === runId && active.current.threadId === threadId;
    const onEvent = (event: SseEvent) => {
      if (isCurrent()) updateSession(threadId, s => applyEvent(s, runId, event));
    };
    const reply: ChatMessage = { id: runId, role: 'assistant', content: '', timestamp: formatNow() };
    const updatedAt = Date.now();
    updateSession(threadId, s => ({ ...s, updatedAt, messages: [...s.messages, reply] }));
    setIsStreaming(true);
    try {
      await request(onEvent, controller.signal);
    } catch (err) {
      if (!controller.signal.aborted) {
        const message = err instanceof TypeError ? '连接中断，回复未完成'
          : err instanceof Error ? err.message : '连接后端失败';
        onEvent({ type: 'error', data: { message } });
      }
    } finally {
      if (isCurrent()) {
        active.current = null;
        updateSession(threadId, settleSession);
        setIsStreaming(false);
      }
    }
  };

  const handleSend = (text: string, mode = current.mode, threadId = current.id) => {
    if (active.current) return;
    const message: ChatMessage = { id: makeId(), role: 'user', content: text, timestamp: formatNow() };
    updateSession(threadId, s => ({
      ...s, mode, title: s.title || text.slice(0, 36),
      messages: [...s.messages, message], telemetry: createEmptyTelemetry(),
    }));
    void runStream(threadId, (onEvent, signal) =>
      streamChat({ thread_id: threadId, message: text, mode }, onEvent, signal));
  };

  const handleApprove = (approved: boolean) => {
    const approval = current.pendingApproval;
    if (!approval || active.current) return;
    void runStream(current.id, (onEvent, signal) =>
      streamApproval({ thread_id: current.id, approval_id: approval.approval_id, approved }, onEvent, signal));
  };

  const launch = (prompt: string, mode: AgentMode) => {
    const session = newSession(mode);
    switchSession(session);
    setActiveTab('workspace');
    handleSend(prompt, mode, session.id);
  };

  const launchFromJob = (job: BigTechJob, targetMode: AgentMode) => {
    const instruction = targetMode === 'jd-analyzer'
      ? '请结合我的简历分析以下岗位并做 ML 匹配打分：'
      : `请你担任 ${job.company}「${job.title}」技术一面面试官，结合我的简历和以下岗位要求，向我提出第一个核心面试问题。`;
    launch([
      instruction,
      `公司：${job.company}`,
      `岗位：${job.title}${job.city ? `（${job.city}）` : ''}`,
      `岗位职责：${job.description.slice(0, 1500) || '详见官网'}`,
      `岗位要求：${job.requirement.slice(0, 1500) || '详见官网'}`,
      `官网链接：${job.url}`,
    ].join('\n'), targetMode);
  };

  const launchFromRepo = (repoName: string, filename: string) => {
    launch(
      `请你担任技术面试官，结合知识库中刚生成的项目资料《${filename}》（项目：${repoName}），围绕它的真实架构与核心代码向我提出第一个深度追问问题。`,
      'mock-interviewer',
    );
  };

  return (
    <div className="app-shell">
      <TopNav
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        health={health}
        onNewChat={() => switchSession(newSession(current.mode))}
        onOpenGuide={() => setGuideOpen(true)}
      />

      {activeTab === 'workspace' && (
        <main className={`workspace-container${inspectorOpen ? '' : ' focused'}`}>
          <ChatWorkspace
            key={current.id}
            sessions={sessions}
            onSwitch={switchSession}
            onDelete={setDeleteId}
            storageError={storageError}
            inspectorOpen={inspectorOpen}
            onToggleInspector={() => setInspectorOpen(open => !open)}
            onModeChange={mode => updateSession(current.id, s => ({ ...s, mode }))}
            isStreaming={isStreaming}
            onStop={stop}
            onSend={handleSend}
            onApprove={handleApprove}
            onOpenSettings={() => setActiveTab('settings')}
          />
          {inspectorOpen && (
            <InspectorPanel telemetry={current.telemetry} mcpToolsCount={health?.mcp_tools.length || 9} />
          )}
        </main>
      )}

      {activeTab === 'jobs' && (
        <JobsRadarView
          onAnalyzeJob={(job) => launchFromJob(job, 'jd-analyzer')}
          onMockInterviewJob={(job) => launchFromJob(job, 'mock-interviewer')}
        />
      )}

      {activeTab === 'applications' && <ApplicationsView />}
      {activeTab === 'knowledge' && (
        <KnowledgeMemoryView onStartRepoInterview={launchFromRepo} />
      )}
      {activeTab === 'settings' && <SettingsView onSettingsUpdated={refreshHealth} />}

      {deleteTarget && (
        <Modal label="删除对话" className="delete-dialog" onClose={closeDelete}>
          <div className="modal-header"><h2>删除对话？</h2></div>
          <div className="modal-body stack-sm">
            <strong>「{deleteTarget.title || '未命名对话'}」</strong>
            <p>将同步清理这段对话的本地记录与后端 SQLite 中的会话记忆和执行轨迹。删除后无法恢复。</p>
            {deleteError && <div className="banner error" role="alert">{deleteError}</div>}
            <div className="delete-actions">
              <button type="button" className="btn btn-secondary" disabled={deleting} onClick={closeDelete}>取消</button>
              <button type="button" className="btn btn-danger-soft" disabled={deleting} onClick={deleteSession}>
                {deleting ? '删除中…' : '确认删除'}
              </button>
            </div>
          </div>
        </Modal>
      )}
      <QuickStartModal open={guideOpen} onClose={() => setGuideOpen(false)} />
    </div>
  );
}
