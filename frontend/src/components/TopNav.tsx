import {
  BookOpen,
  Briefcase,
  Compass,
  Plus,
  Settings,
  Sparkles,
} from 'lucide-react';
import type { HealthResponse, NavTab } from '../types';

interface TopNavProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  health: HealthResponse | null;
  onNewChat: () => void;
}

const NAV_ITEMS: Array<{ id: NavTab; label: string; icon: typeof Sparkles }> = [
  { id: 'workspace', label: 'Agent 工作台', icon: Sparkles },
  { id: 'applications', label: '投递看板', icon: Briefcase },
  { id: 'knowledge', label: '知识库与记忆', icon: BookOpen },
  { id: 'settings', label: '模型设置', icon: Settings },
];

export function TopNav({ activeTab, onSelectTab, health, onNewChat }: TopNavProps) {
  const statusMode = !health
    ? { dot: 'warn', label: '后端未连接' }
    : health.llm_configured
      ? { dot: 'ok', label: `${health.model} · MCP ${health.mcp_tools.length} 工具` }
      : health.demo_mode
        ? { dot: 'demo', label: `离线演示模式 · MCP ${health.mcp_tools.length} 工具` }
        : { dot: 'warn', label: '待配置 API Key' };

  return (
    <header className="topbar">
      <div className="topbar-inner">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            <Compass size={16} strokeWidth={2.2} />
          </span>
          <span>CareerCopilot</span>
          <span className="brand-sub">AI 求职与面试 Agent</span>
        </div>

        <nav className="segmented-nav" aria-label="主导航">
          {NAV_ITEMS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              className={`nav-pill ${activeTab === id ? 'active' : ''}`}
              onClick={() => onSelectTab(id)}
            >
              <Icon size={14} strokeWidth={2} />
              <span>{label}</span>
            </button>
          ))}
        </nav>

        <div className="topbar-actions">
          <button
            type="button"
            className="status-chip"
            onClick={() => onSelectTab('settings')}
            title="点击查看或配置模型与 MCP 状态"
          >
            <span className={`status-dot ${statusMode.dot}`} />
            <span>{statusMode.label}</span>
          </button>

          {activeTab === 'workspace' && (
            <button type="button" className="btn btn-secondary" onClick={onNewChat}>
              <Plus size={14} />
              <span>新会话</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
