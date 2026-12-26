import { X } from 'lucide-react';
import { Modal } from './Modal';

interface QuickStartModalProps {
  open: boolean;
  onClose: () => void;
}

const TERMS = [
  ['Workflow', 'LangGraph 7 节点状态图管控主流程，可暂停、可恢复'],
  ['ReAct', '自主决定查知识库、调 MCP 工具或追问下一题'],
  ['Skills', '按意图动态加载 jd-analyzer / mock-interviewer / app-tracker'],
  ['MCP', '通过标准 stdio 协议调用职位搜索、GitHub 等工具'],
  ['RAG', 'BM25 + 向量混合检索，带来源文件名与原文溯源'],
  ['Memory', '短期保存对话与审批断点，长期跨会话沉淀面试薄弱项'],
  ['经典 ML', 'scikit-learn 量化评估简历与 JD 匹配分及缺失技能'],
  ['安全与可观测', '写库/导出日程强制人工审批；右侧实时追踪耗时与 Token 成本'],
];

export function QuickStartModal({ open, onClose }: QuickStartModalProps) {
  if (!open) return null;

  return (
    <Modal label="快速上手" onClose={onClose}>
      <div className="modal-header">
        <div>
          <h2 style={{ margin: 0, fontSize: 22, letterSpacing: '-0.02em' }}>快速上手</h2>
          <p className="tiny muted" style={{ margin: '4px 0 0' }}>
            3 分钟跑通你的日常求职与模拟面试 Agent
          </p>
        </div>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="关闭">
          <X size={16} />
        </button>
      </div>

      <div className="modal-body">
        <div className="guide-grid">
          <div className="guide-step">
            <span className="guide-num">1</span>
            <div className="guide-title">连接模型或演示模式</div>
            <div className="tiny muted">
              在「设置」填入任意 OpenAI 兼容 API Key（DeepSeek / 豆包 / 千问 / OpenAI），或先开启「离线演示模式」零成本体验全链路。
            </div>
          </div>
          <div className="guide-step">
            <span className="guide-num">2</span>
            <div className="guide-title">导入简历与截图面经</div>
            <div className="tiny muted">
              在「知识库」直接按 <code>Ctrl+V</code> 粘贴网页面经截图（本机 Windows OCR 免费识字），或粘贴公开链接与 Markdown。
            </div>
          </div>
          <div className="guide-step">
            <span className="guide-num">3</span>
            <div className="guide-title">职位搜索</div>
            <div className="tiny muted">
              按公司或关键词搜索职位，也可添加招聘官网、匹配简历或发起模拟面试。
            </div>
          </div>
          <div className="guide-step">
            <span className="guide-num">4</span>
            <div className="guide-title">右侧实时透视原理</div>
            <div className="tiny muted">
              对话时右侧面板会实时展示 Workflow、Skill、MCP、RAG 引用、ML 分数与写操作人工审批断点，面试时可直接对照讲解。
            </div>
          </div>
        </div>

        <div style={{ marginTop: 22 }}>
          <div style={{ fontWeight: 600, fontSize: 13.5, marginBottom: 10 }}>涵盖的 Agent 核心术语</div>
          <div className="term-list">
            {TERMS.map(([name, desc]) => (
              <div key={name} className="term-row">
                <span className="chip blue" style={{ flexShrink: 0 }}>{name}</span>
                <span className="tiny muted">{desc}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </Modal>
  );
}
