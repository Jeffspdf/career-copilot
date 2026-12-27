import { useEffect, useRef, useState } from 'react';
import { ArrowUp, Check, History, PanelRightClose, PanelRightOpen, ShieldAlert, Square, Trash2, X } from 'lucide-react';
import type { AgentMode, ChatSession } from '../types';
import { CopyButton, Markdown } from './Markdown';

interface ChatWorkspaceProps {
  sessions: ChatSession[];
  onSwitch: (session: ChatSession) => void;
  onDelete: (id: string) => void;
  storageError: boolean;
  inspectorOpen: boolean;
  onToggleInspector: () => void;
  onModeChange: (mode: AgentMode) => void;
  isStreaming: boolean;
  onStop: () => void;
  onSend: (text: string, overrideMode?: AgentMode) => void;
  onApprove: (approved: boolean) => void;
  onOpenSettings: () => void;
}

const MODES: Array<{ id: AgentMode; label: string }> = [
  { id: 'auto', label: '智能路由' },
  { id: 'jd-analyzer', label: 'JD 拆解' },
  { id: 'mock-interviewer', label: '模拟面试官' },
  { id: 'app-tracker', label: '投递管家' },
];

const STARTERS: Array<{
  title: string;
  desc: string;
  mode: AgentMode;
  prompt: string;
}> = [
  {
    title: '诊断目标岗位 JD',
    desc: '结合简历做 ML 匹配打分与缺口定位',
    mode: 'jd-analyzer',
    prompt: '请帮我分析知识库里字节跳动抖音财经 AI 全栈开发实习生的 JD，结合我的简历做一次 ML 匹配打分，指出缺失技能和简历改写建议。',
  },
  {
    title: '开启技术一面模拟面试',
    desc: '结合简历与面经逐题追问，自动记薄弱点',
    mode: 'mock-interviewer',
    prompt: '请你现在担任技术一面面试官，结合我的简历和面经，向我提出第一个核心面试问题。',
  },
  {
    title: '登记投递并导出日历',
    desc: '触发写操作人工审批卡片与 .ics 导出',
    mode: 'app-tracker',
    prompt: '帮我记录一条投递：公司“字节跳动-抖音财经”，岗位“AI全栈开发实习生”，状态“一面待进行”，面试时间 2026-12-30T14:00:00，并导出面试日历。',
  },
  {
    title: '深挖 GitHub 项目亮点',
    desc: '通过 MCP 读取公开仓库并定制追问清单',
    mode: 'jd-analyzer',
    prompt: '请调用 GitHub 工具读取仓库 fastapi/fastapi 的技术构成，并结合后端/AI全栈面试常见的项目深挖角度给我一份准备清单。',
  },
];

export function ChatWorkspace({
  sessions,
  onSwitch,
  onDelete,
  storageError,
  inspectorOpen,
  onToggleInspector,
  onModeChange,
  isStreaming,
  onStop,
  onSend,
  onApprove,
  onOpenSettings,
}: ChatWorkspaceProps) {
  const [{ messages, mode, pendingApproval }] = sessions;
  const [historyOpen, setHistoryOpen] = useState(false);
  const history = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!historyOpen) return;
    const dismiss = (e: PointerEvent) => {
      if (e.target instanceof Node && !history.current?.contains(e.target)) setHistoryOpen(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setHistoryOpen(false);
    };
    document.addEventListener('pointerdown', dismiss);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', dismiss);
      document.removeEventListener('keydown', escape);
    };
  }, [historyOpen]);

  const [input, setInput] = useState('');
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (messages.length > 0 || pendingApproval) {
      const panel = scrollRef.current;
      if (panel) panel.scrollTop = panel.scrollHeight;
    }
  }, [messages, pendingApproval]);

  const handleSubmit = () => {
    const trimmed = input.trim();
    if (!trimmed || isStreaming || pendingApproval) return;
    setInput('');
    onSend(trimmed);
  };

  return (
    <section className="chat-stage" aria-label="对话工作台">
      <div className="chat-topbar">
        <div className="mode-pills" role="group" aria-label="Skill 模式">
          {MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              className={`mode-pill ${mode === m.id ? 'active' : ''}`}
              onClick={() => onModeChange(m.id)}
            >
              {m.label}
            </button>
          ))}
        </div>
        <div className="workspace-actions">
          {messages.length > 0 && (
            <button type="button" className="btn btn-ghost" aria-label="删除当前对话" title="删除当前对话"
              onClick={() => onDelete(sessions[0].id)}>
              <Trash2 size={15} /><span>删除当前对话</span>
            </button>
          )}
          <div ref={history}>
            <button type="button" className="btn btn-ghost" aria-expanded={historyOpen}
              onClick={() => setHistoryOpen(open => !open)} title="历史会话" aria-label="历史会话">
              <History size={15} /><span>历史会话</span>
            </button>
            {historyOpen && (
              <div className="history-menu">
                {sessions.every(s => !s.messages.length) && <span className="tiny muted">暂无会话</span>}
                {sessions.filter(s => s.messages.length).map(s => (
                  <div key={s.id} className="history-row" aria-current={s.id === sessions[0].id}>
                    <button type="button" onClick={() => { setHistoryOpen(false); onSwitch(s); }}>
                      <span>{s.title}</span>
                      <time>{new Date(s.updatedAt).toLocaleString('zh-CN', { dateStyle: 'short', timeStyle: 'short' })}</time>
                    </button>
                    <button type="button" aria-label={`删除会话 ${s.title}`}
                      onClick={() => { setHistoryOpen(false); onDelete(s.id); }}>
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
          <button type="button" className="btn btn-ghost" onClick={onToggleInspector}
            aria-expanded={inspectorOpen} aria-label={inspectorOpen ? '收起透视面板' : '展开透视面板'}
            title={inspectorOpen ? '收起透视面板' : '展开透视面板'}>
            {inspectorOpen ? <PanelRightClose size={16} /> : <PanelRightOpen size={16} />}
          </button>
        </div>
      </div>

      {storageError && <div className="banner error" role="alert">无法保存本地会话</div>}
      <div className="chat-scroll" ref={scrollRef}>
        {messages.length === 0 ? (
          <div className="hero-empty">
            <h1 className="hero-title">准备下一次技术面试。</h1>
            <p className="hero-desc">分析岗位、模拟追问、追踪投递。</p>
            <div className="starter-grid">
              {STARTERS.map((item) => (
                <button
                  key={item.title}
                  type="button"
                  className="starter-card"
                  disabled={isStreaming}
                  onClick={() => onSend(item.prompt, item.mode)}
                >
                  <span className="starter-title">{item.title}</span>
                  <span className="starter-desc">{item.desc}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <div key={msg.id} className={`msg-row ${msg.role}`}>
              <div className="msg-meta">
                <span>{msg.role === 'user' ? '你' : 'CareerCopilot'}</span>
                <span>{msg.timestamp}</span>
                {msg.role === 'assistant' && msg.content && <CopyButton getText={() => msg.content} />}
              </div>
              {msg.role === 'user' ? (
                <div className="msg-bubble-user">{msg.content}</div>
              ) : (
                <div className={`msg-bubble-assistant ${msg.isError ? 'error' : ''}`}>
                  {msg.content ? <Markdown content={msg.content} /> : (
                    <span className="thinking" role="status">思考中…</span>
                  )}
                  {msg.errorCode === 'LLM_NOT_CONFIGURED' && (
                    <div style={{ marginTop: 12 }}>
                      <button type="button" className="btn btn-primary" onClick={onOpenSettings}>
                        前往模型设置
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          ))
        )}

        {pendingApproval && !isStreaming && (
          <div className="approval-sheet" role="alertdialog" aria-label="人工确认审批">
            <div className="approval-head">
              <span className="approval-badge">
                <ShieldAlert size={14} />
                待确认写操作
              </span>
              <span className="tiny mono muted">{pendingApproval.tool_name}</span>
            </div>
            <div style={{ fontSize: 14, fontWeight: 500 }}>{pendingApproval.summary}</div>
            <pre className="approval-code">
              {JSON.stringify(pendingApproval.arguments, null, 2)}
            </pre>
            <div className="approval-actions">
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => onApprove(true)}
              >
                <Check size={14} />
                批准执行
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => onApprove(false)}
              >
                <X size={14} />
                拒绝
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="composer-wrap">
        <div className="composer-box">
          <textarea
            className="composer-input"
            rows={1}
            placeholder={pendingApproval ? '请先确认上方操作...' : '输入问题、招聘链接或面试回答...'}
            value={input}
            disabled={isStreaming || Boolean(pendingApproval)}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                handleSubmit();
              }
            }}
          />
          {isStreaming ? (
            <button type="button" className="btn btn-secondary stop-btn" onClick={onStop}>
              <Square size={11} fill="currentColor" />停止生成
            </button>
          ) : (
            <button type="button" className="btn btn-primary send-btn"
              disabled={!input.trim() || Boolean(pendingApproval)} onClick={handleSubmit} aria-label="发送">
              <ArrowUp size={17} strokeWidth={2.2} />
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
