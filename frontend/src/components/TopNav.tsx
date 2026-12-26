import {
  BookOpen,
  Briefcase,
  Building2,
  Compass,
  HelpCircle,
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
  onOpenGuide: () => void;
}

const NAV_ITEMS: Array<{ id: NavTab; label: string; icon: typeof Sparkles }> = [
  { id: 'workspace', label: '工作台', icon: Sparkles },
  { id: 'jobs', label: '大厂岗位', icon: Building2 },
  { id: 'applications', label: '投递看板', icon: Briefcase },
  { id: 'knowledge', label: '知识库', icon: BookOpen },
  { id: 'settings', label: '设置', icon: Settings },
];

export function TopNav({ activeTab, onSelectTab, health, onNewChat, onOpenGuide }: TopNavProps) {
  const statusMode = !health
    ? { dot: 'warn', label: '未连接' }
    : health.llm_configured
      ? { dot: 'ok', label: health.model }
      : health.demo_mode
        ? { dot: 'demo', label: '演示模式' }
        : { dot: 'warn', label: '待配 Key' };

  return (
    <header className="topbar">
      <div className="topbar-inner">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            <Compass size={16} strokeWidth={2.2} />
          </span>
          <span>CareerCopilot</span>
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
            title="模型与服务状态"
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

          <button
            type="button"
            className="icon-btn"
            onClick={onOpenGuide}
            title="快速上手"
            aria-label="快速上手"
          >
            <HelpCircle size={17} />
          </button>
        </div>
      </div>
    </header>
  );
}
