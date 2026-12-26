import { useEffect, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  ArrowUp,
  Check,
  ShieldAlert,
  Sparkles,
  X,
} from 'lucide-react';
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
  tag: string;
  title: string;
  desc: string;
  mode: AgentMode;
  prompt: string;
}> = [
  {
    tag: 'RAG + 经典 ML',
    title: '诊断字节财经 AI 全栈 JD',
    desc: '结合我的简历与示例 JD，调用 scikit-learn 量化打分并定位缺口',
    mode: 'jd-analyzer',
    prompt: '请帮我分析知识库里字节跳动抖音财经 AI 全栈开发实习生的 JD，结合我的简历做一次 ML 匹配打分，指出缺失技能和简历改写建议。',
  },
  {
    tag: 'ReAct + 长期 Memory',
    title: '开启大厂一面模拟面试',
    desc: '结合简历项目与面经库逐题深挖追问，自动记录薄弱知识点',
    mode: 'mock-interviewer',
    prompt: '请你现在担任字节财经 AI 全栈技术一面面试官，结合我的简历和面经，向我提出第一个核心面试问题。',
  },
  {
    tag: 'MCP + 人工审批',
    title: '登记投递并导出面试日历',
    desc: '演示写操作安全门禁：Workflow 暂停并弹出审批卡片，确认后落库',
    mode: 'app-tracker',
    prompt: '帮我记录一条投递：公司“字节跳动-抖音财经”，岗位“AI全栈开发实习生”，状态“一面待进行”，面试时间 2026-12-30T14:00:00，并导出面试日历。',
  },
  {
    tag: '真实外部 MCP',
    title: '读取 GitHub 仓库准备项目追问',
    desc: '通过 MCP 实时拉取公开仓库 README 与语言构成，定制深挖问题',
    mode: 'jd-analyzer',
    prompt: '请调用 GitHub 工具读取仓库 fastapi/fastapi 的技术构成，并结合这类后端框架在 AI 全栈面试里常见的追问点给我做一份准备清单。',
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
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, pendingApproval]);

  const handleSubmit = () => {
    const trimmed = input.trim();
    if (!trimmed || isStreaming || pendingApproval) return;
    setInput('');
    onSend(trimmed);
  };

  return (
    <section className="chat-stage" aria-label="对话与模拟面试区">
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
        <span className="tiny muted">支持直接粘贴招聘官网 URL 或 GitHub 仓库地址</span>
      </div>

      <div className="chat-scroll">
        {messages.length === 0 ? (
          <div className="hero-empty">
            <div className="hero-eyebrow">
              <Sparkles size={13} />
              Workflow · ReAct · Skills · MCP · RAG · Memory · ML
            </div>
            <h1 className="hero-title">把每一次准备，都变成一次真实演练。</h1>
            <p className="hero-desc">
              连接你的简历、面经库、公开招聘页与 GitHub 项目。右侧面板将实时透明地展示
              Agent 的状态流转、技能加载、MCP 工具调用、经典 ML 打分与安全门禁。
            </p>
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
                  <span className="starter-tag">{item.tag}</span>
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
                      {msg.content || (isStreaming ? '正在思考并编排工具...' : '')}
                    </ReactMarkdown>
                  </div>
                  {msg.errorCode === 'LLM_NOT_CONFIGURED' && (
                    <div style={{ marginTop: 12 }}>
                      <button type="button" className="btn btn-primary" onClick={onOpenSettings}>
                        前往设置 API Key 或开启离线演示模式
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
                Human-in-the-Loop · 写操作待人工审批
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
                批准并执行
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={isStreaming}
                onClick={() => onApprove(false)}
              >
                <X size={14} />
                拒绝取消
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
            placeholder={
              pendingApproval
                ? '请先在上方批准或拒绝待确认的写操作...'
                : '粘贴招聘链接、JD 正文、GitHub 仓库，或直接开始模拟面试回答...'
            }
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
        <div className="composer-hint">
          <span>Enter 发送 · Shift + Enter 换行</span>
          <span>写操作受 LangGraph 中断门禁保护，需你确认才落盘</span>
        </div>
      </div>
    </section>
  );
}
