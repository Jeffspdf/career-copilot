import { useCallback, useEffect, useState } from 'react';
import { api, streamApproval, streamChat } from './api';
import { ApplicationsView } from './components/ApplicationsView';
import { ChatWorkspace } from './components/ChatWorkspace';
import { InspectorPanel } from './components/InspectorPanel';
import { JobsRadarView } from './components/JobsRadarView';
import { KnowledgeMemoryView } from './components/KnowledgeMemoryView';
import { QuickStartModal } from './components/QuickStartModal';
import { SettingsView } from './components/SettingsView';
import { TopNav } from './components/TopNav';
import type {
  AgentMode,
  ApprovalRequest,
  BigTechJob,
  ChatMessage,
  HealthResponse,
  MemoryEventData,
  MlScoreData,
  NavTab,
  NodeEventData,
  RagHit,
  SkillEventData,
  SseEvent,
  TelemetryState,
  ToolEventData,
  TraceMetrics,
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

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>('workspace');
  const [guideOpen, setGuideOpen] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);

  const [threadId, setThreadId] = useState<string>(() => makeId());
  const [mode, setMode] = useState<AgentMode>('auto');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [telemetry, setTelemetry] = useState<TelemetryState>(() => createEmptyTelemetry());
  const [pendingApproval, setPendingApproval] = useState<ApprovalRequest | null>(null);
  const [isStreaming, setIsStreaming] = useState(false);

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

  const applySseEvent = useCallback((assistantId: string, evt: SseEvent) => {
    const data = evt.data || {};
    switch (evt.type) {
      case 'run_start':
        setTelemetry((prev) => ({
          ...prev,
          traceId: String(data.trace_id || prev.traceId || ''),
        }));
        break;
      case 'node': {
        const nodeEvt = data as unknown as NodeEventData;
        setTelemetry((prev) => ({
          ...prev,
          nodes: { ...prev.nodes, [nodeEvt.node]: nodeEvt },
        }));
        break;
      }
      case 'skill':
        setTelemetry((prev) => ({
          ...prev,
          activeSkill: data as unknown as SkillEventData,
        }));
        break;
      case 'rag':
        setTelemetry((prev) => ({
          ...prev,
          ragQuery: String(data.query || ''),
          ragHits: (data.hits as RagHit[]) || [],
        }));
        break;
      case 'tool': {
        const toolEvt = data as unknown as ToolEventData;
        setTelemetry((prev) => {
          const existingIdx = prev.tools.findIndex(
            (t) => t.tool_name === toolEvt.tool_name && t.status === 'running',
          );
          if (existingIdx >= 0) {
            const next = [...prev.tools];
            next[existingIdx] = toolEvt;
            return { ...prev, tools: next };
          }
          return { ...prev, tools: [...prev.tools, toolEvt] };
        });
        break;
      }
      case 'ml_score':
        setTelemetry((prev) => ({ ...prev, mlScore: data as unknown as MlScoreData }));
        break;
      case 'memory':
        setTelemetry((prev) => ({
          ...prev,
          memoryEvents: [...prev.memoryEvents, data as unknown as MemoryEventData],
        }));
        break;
      case 'approval_required':
        setPendingApproval(data as unknown as ApprovalRequest);
        break;
      case 'token': {
        const chunk = String(data.content || '');
        if (!chunk) return;
        setMessages((prev) =>
          prev.map((m) => (m.id === assistantId ? { ...m, content: m.content + chunk } : m)),
        );
        break;
      }
      case 'trace':
        setTelemetry((prev) => ({ ...prev, metrics: data as unknown as TraceMetrics }));
        break;
      case 'error': {
        const errMsg = String(data.message || '执行失败');
        const errCode = typeof data.code === 'string' ? data.code : undefined;
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? {
                  ...m,
                  content: m.content ? `${m.content}\n\n**提示**：${errMsg}` : errMsg,
                  isError: true,
                  errorCode: errCode,
                }
              : m,
          ),
        );
        break;
      }
      case 'done':
        if (!data.interrupted) {
          setPendingApproval(null);
        }
        break;
    }
  }, []);

  const handleSend = async (text: string, overrideMode?: AgentMode, overrideThreadId?: string) => {
    const activeMode = overrideMode || mode;
    const targetThread = overrideThreadId || threadId;
    const userMsg: ChatMessage = {
      id: makeId(),
      role: 'user',
      content: text,
      timestamp: formatNow(),
    };
    const assistantId = makeId();
    const assistantMsg: ChatMessage = {
      id: assistantId,
      role: 'assistant',
      content: '',
      timestamp: formatNow(),
    };

    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    setTelemetry(createEmptyTelemetry());
    setPendingApproval(null);
    setIsStreaming(true);

    try {
      await streamChat(
        { thread_id: targetThread, message: text, mode: activeMode },
        (evt) => applySseEvent(assistantId, evt),
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : '连接后端失败';
      setMessages((prev) =>
        prev.map((m) => (m.id === assistantId ? { ...m, content: msg, isError: true } : m)),
      );
    } finally {
      setIsStreaming(false);
    }
  };

  const handleApprove = async (approved: boolean) => {
    if (!pendingApproval) return;
    const approval = pendingApproval;
    const assistantId = makeId();
    setPendingApproval(null);
    setMessages((prev) => [
      ...prev,
      { id: assistantId, role: 'assistant', content: '', timestamp: formatNow() },
    ]);
    setIsStreaming(true);

    try {
      await streamApproval(
        { thread_id: approval.thread_id, approval_id: approval.approval_id, approved },
        (evt) => applySseEvent(assistantId, evt),
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : '恢复审批流程失败';
      setMessages((prev) =>
        prev.map((m) => (m.id === assistantId ? { ...m, content: msg, isError: true } : m)),
      );
    } finally {
      setIsStreaming(false);
    }
  };

  const handleNewChat = () => {
    setThreadId(makeId());
    setMessages([]);
    setTelemetry(createEmptyTelemetry());
    setPendingApproval(null);
  };

  const launchFromJob = (job: BigTechJob, targetMode: AgentMode) => {
    const newThread = makeId();
    setThreadId(newThread);
    setMessages([]);
    setTelemetry(createEmptyTelemetry());
    setPendingApproval(null);
    setMode(targetMode);
    setActiveTab('workspace');
    const jdBody = [job.description, job.requirement].filter(Boolean).join('\n');
    const prompt =
      targetMode === 'jd-analyzer'
        ? `请结合我的简历分析以下岗位并做 ML 匹配打分：\n公司：${job.company}\n岗位：${job.title}（${job.city}）\nJD：${jdBody || job.title}`
        : `请你担任 ${job.company}「${job.title}」技术一面面试官，结合我的简历和岗位要求（${(jdBody || job.title).slice(0, 400)}），向我提出第一个核心面试问题。`;
    void handleSend(prompt, targetMode, newThread);
  };

  const launchFromRepo = (repoName: string, filename: string) => {
    const newThread = makeId();
    setThreadId(newThread);
    setMessages([]);
    setTelemetry(createEmptyTelemetry());
    setPendingApproval(null);
    setMode('mock-interviewer');
    setActiveTab('workspace');
    void handleSend(
      `请你担任一线大厂研发面试官，结合知识库中刚生成的项目资料《${filename}》（项目：${repoName}），围绕它的真实架构与核心代码向我提出第一个深度追问问题。`,
      'mock-interviewer',
      newThread,
    );
  };

  return (
    <div className="app-shell">
      <TopNav
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        health={health}
        onNewChat={handleNewChat}
        onOpenGuide={() => setGuideOpen(true)}
      />

      {activeTab === 'workspace' && (
        <main className="workspace-container">
          <ChatWorkspace
            messages={messages}
            mode={mode}
            onModeChange={setMode}
            isStreaming={isStreaming}
            pendingApproval={pendingApproval}
            onSend={handleSend}
            onApprove={handleApprove}
            onOpenSettings={() => setActiveTab('settings')}
          />
          <InspectorPanel
            telemetry={telemetry}
            mcpToolsCount={health?.mcp_tools.length || 9}
          />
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

      <QuickStartModal open={guideOpen} onClose={() => setGuideOpen(false)} />
    </div>
  );
}
