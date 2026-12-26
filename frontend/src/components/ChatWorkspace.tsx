import { useEffect, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { ArrowUp, Check, ShieldAlert, X } from 'lucide-react';
import type { AgentMode, ApprovalRequest, ChatMessage } from '../types';

interface ChatWorkspaceProps {
  messages: ChatMessage[];
  mode: AgentMode;
  onModeChange: (mode: AgentMode) => void;
  isStreaming: boolean;
  pendingApproval: ApprovalRequest | null;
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
    prompt: '请你现在担任一线大厂研发一面面试官，结合我的简历和面经，向我提出第一个核心面试问题。',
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
  messages,
  mode,
  onModeChange,
  isStreaming,
  pendingApproval,
  onSend,
  onApprove,
  onOpenSettings,
}: ChatWorkspaceProps) {
  const [input, setInput] = useState('');
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (messages.length > 0 || pendingApproval) {
      bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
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
      </div>

      <div className="chat-scroll">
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
                  onClick={() => {
                    onModeChange(item.mode);
                    onSend(item.prompt, item.mode);
                  }}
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
              </div>
              {msg.role === 'user' ? (
                <div className="msg-bubble-user">{msg.content}</div>
              ) : (
                <div className={`msg-bubble-assistant ${msg.isError ? 'error' : ''}`}>
                  <div className="markdown-body">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>
                      {msg.content || (isStreaming ? '正在编排工作流...' : '')}
                    </ReactMarkdown>
                  </div>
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

        {pendingApproval && (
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
                disabled={isStreaming}
                onClick={() => onApprove(true)}
              >
                <Check size={14} />
                批准执行
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={isStreaming}
                onClick={() => onApprove(false)}
              >
                <X size={14} />
                拒绝
              </button>
            </div>
          </div>
        )}

        <div ref={bottomRef} />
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
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleSubmit();
              }
            }}
          />
          <button
            type="button"
            className="btn btn-primary"
            style={{ width: 38, height: 38, padding: 0, borderRadius: '50%' }}
            disabled={!input.trim() || isStreaming || Boolean(pendingApproval)}
            onClick={handleSubmit}
            aria-label="发送"
          >
            <ArrowUp size={17} strokeWidth={2.2} />
          </button>
        </div>
      </div>
    </section>
  );
}
