import { useEffect, useState } from 'react';
import { BarChart3, Check, Cpu, Layers, Play, ShieldCheck, Wrench } from 'lucide-react';
import { api } from '../api';
import type { EvalReport, HealthResponse, SettingsResponse, SkillItem } from '../types';

interface SettingsViewProps {
  onSettingsUpdated: () => void;
}

const PROVIDER_PRESETS = [
  { label: 'DeepSeek', baseUrl: 'https://api.deepseek.com/v1', model: 'deepseek-chat' },
  { label: '火山方舟 / 豆包', baseUrl: 'https://ark.cn-beijing.volces.com/api/v3', model: 'doubao-1-5-pro-32k-250115' },
  { label: '通义千问 (DashScope)', baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model: 'qwen-plus' },
  { label: 'OpenAI', baseUrl: 'https://api.openai.com/v1', model: 'gpt-4o-mini' },
];

export function SettingsView({ onSettingsUpdated }: SettingsViewProps) {
  const [settings, setSettings] = useState<SettingsResponse | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [evalReport, setEvalReport] = useState<EvalReport | null>(null);
  const [runningEval, setRunningEval] = useState(false);

  const [apiBaseUrl, setApiBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [model, setModel] = useState('');
  const [temperature, setTemperature] = useState(0.3);
  const [demoMode, setDemoMode] = useState(false);

  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const providerChanged = Boolean(
    settings?.has_api_key &&
      apiBaseUrl.trim().replace(/\/+$/, '') !== settings.api_base_url.trim().replace(/\/+$/, ''),
  );

  const load = async () => {
    try {
      const [s, h, sk, ev] = await Promise.all([
        api.getSettings(),
        api.getHealth(),
        api.getSkills(),
        api.getLatestEval().catch(() => ({ available: false, report: null })),
      ]);
      setSettings(s);
      setHealth(h);
      setSkills(sk.items || []);
      setEvalReport(ev.report || null);
      setApiBaseUrl(s.api_base_url);
      setModel(s.model);
      setTemperature(s.temperature);
      setDemoMode(s.demo_mode);
    } catch (e) {
      setFeedback({ type: 'error', text: e instanceof Error ? e.message : '加载配置失败' });
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await api.updateSettings({
        api_base_url: apiBaseUrl.trim(),
        ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
        model: model.trim(),
        temperature,
        demo_mode: demoMode,
      });
      setSettings(updated);
      setApiKey('');
      setFeedback({ type: 'success', text: '配置已安全写入本地 .env 并立即生效。' });
      onSettingsUpdated();
      const h = await api.getHealth();
      setHealth(h);
    } catch (err) {
      setFeedback({ type: 'error', text: err instanceof Error ? err.message : '保存失败' });
    } finally {
      setSaving(false);
    }
  };

  const handleRunEval = async () => {
    setRunningEval(true);
    setFeedback(null);
    try {
      const res = await api.runEval();
      setEvalReport(res.report || null);
      setFeedback({ type: 'success', text: 'Agent 5 维自动化评测完成。' });
    } catch (err) {
      setFeedback({ type: 'error', text: err instanceof Error ? err.message : '评测执行失败' });
    } finally {
      setRunningEval(false);
    }
  };

  return (
    <main className="page-container">
      <div className="page-header">
        <h1 className="page-title">模型设置</h1>
      </div>

      {feedback && <div className={`banner ${feedback.type}`}>{feedback.text}</div>}

      <div className="split-2">
        <form className="card" style={{ padding: 28 }} onSubmit={handleSave}>
          <div style={{ fontWeight: 600, fontSize: 17, marginBottom: 14 }}>大模型连接配置</div>

          <div style={{ marginBottom: 18 }}>
            <div className="chip-row">
              {PROVIDER_PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  className="btn btn-secondary"
                  style={{ padding: '5px 12px', fontSize: 12 }}
                  onClick={() => {
                    setApiBaseUrl(p.baseUrl);
                    setModel(p.model);
                  }}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          <div className="stack-sm" style={{ gap: 16 }}>
            <div className="field">
              <label>API Base URL</label>
              <input
                className="input mono"
                value={apiBaseUrl}
                onChange={(e) => setApiBaseUrl(e.target.value)}
                placeholder="https://api.deepseek.com/v1"
              />
            </div>

            <div className="field">
              <label>
                API Key
                {settings?.has_api_key && (
                  <span className="chip green" style={{ marginLeft: 8 }}>
                    已配置 ({settings.api_key_masked})
                  </span>
                )}
              </label>
              <input
                className="input mono"
                type="password"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={
                  providerChanged
                    ? '已切换服务商，请填入新服务商的 API Key'
                    : settings?.has_api_key
                      ? '留空则保持当前密钥不变，输入新值可覆盖'
                      : '填入 sk-...'
                }
              />
              {providerChanged && !apiKey.trim() && (
                <div className="tiny" style={{ color: 'var(--warning)' }}>
                  安全保护：切换 API Base URL 且未填新密钥时，保存后将自动清空原服务商密钥，防止凭证泄露。
                </div>
              )}
            </div>

            <div className="field-grid">
              <div className="field">
                <label>模型名称（Model）</label>
                <input
                  className="input mono"
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                  placeholder="deepseek-chat"
                />
              </div>
              <div className="field">
                <label>温度（Temperature：{temperature.toFixed(1)}）</label>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.1}
                  value={temperature}
                  onChange={(e) => setTemperature(Number(e.target.value))}
                  style={{ marginTop: 10 }}
                />
              </div>
            </div>

            <div
              className="card-subtle"
              style={{
                padding: '16px 18px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 16,
              }}
            >
              <div>
                <div style={{ fontWeight: 600, fontSize: 14 }}>离线演示模式</div>
                <div className="tiny muted" style={{ marginTop: 4 }}>
                  无 API Key 时体验完整 Workflow / MCP / RAG / ML 与审批链路
                </div>
              </div>
              <label className="switch">
                <input
                  type="checkbox"
                  checked={demoMode}
                  onChange={(e) => setDemoMode(e.target.checked)}
                />
                <span className="switch-slider" />
              </label>
            </div>
          </div>

          <div style={{ marginTop: 22, display: 'flex', justifyContent: 'flex-end' }}>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              <Check size={14} />
              {saving ? '保存中...' : '保存配置'}
            </button>
          </div>
        </form>

        {/* System Architecture & Live Inventory */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <section className="card" style={{ padding: 22 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600 }}>
                <BarChart3 size={15} />
                Agent 评测成绩单
              </div>
              <button
                type="button"
                className="btn btn-secondary"
                style={{ padding: '5px 12px', fontSize: 12 }}
                disabled={runningEval}
                onClick={handleRunEval}
              >
                <Play size={12} />
                {runningEval ? '评测中...' : '运行评测'}
              </button>
            </div>
            {evalReport ? (
              <div className="stack-sm" style={{ gap: 10 }}>
                <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between' }}>
                  <div>
                    <span style={{ fontSize: 28, fontWeight: 700, letterSpacing: '-0.03em' }}>
                      {Math.round(evalReport.overall_score)}
                    </span>
                    <span className="tiny muted" style={{ marginLeft: 4 }}>/ 100</span>
                  </div>
                  <span className="tiny mono muted">
                    {evalReport.passed_cases}/{evalReport.total_cases} 通过 · P50 {evalReport.p50_ms.toFixed(1)}ms · P95 {evalReport.p95_ms.toFixed(1)}ms
                  </span>
                </div>
                {evalReport.dimensions.map((d) => (
                  <div key={d.key}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 4 }}>
                      <span>{d.label}</span>
                      <span className="mono muted">{d.passed}/{d.total} ({Math.round(d.score)}%)</span>
                    </div>
                    <div className="ml-bar-track" style={{ marginBottom: 0 }}>
                      <div className="ml-bar-fill" style={{ width: `${Math.min(100, d.score)}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="tiny muted">点击“运行评测”执行 5 维自动化评测集</div>
            )}
          </section>

          <section className="card" style={{ padding: 22 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600, marginBottom: 12 }}>
              <Wrench size={15} />
              已注册 MCP 工具（{health?.mcp_tools.length || 0}）
            </div>
            <div className="chip-row">
              {(health?.mcp_tools || []).map((t) => (
                <span key={t} className="chip blue mono">
                  {t}
                </span>
              ))}
            </div>
          </section>

          <section className="card" style={{ padding: 22 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600, marginBottom: 12 }}>
              <Layers size={15} />
              已加载 Skills 模块（{skills.length}）
            </div>
            <div className="stack-sm">
              {skills.map((s) => (
                <div key={s.name} className="card-subtle" style={{ padding: '10px 12px' }}>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>
                    {s.title} <span className="mono tiny muted">({s.name})</span>
                  </div>
                  <div className="tiny muted" style={{ marginTop: 3 }}>{s.description}</div>
                </div>
              ))}
            </div>
          </section>

          <section className="card" style={{ padding: 22 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600, marginBottom: 8 }}>
              <ShieldCheck size={15} />
              安全与工程特性
            </div>
            <div className="tiny muted" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              <div><Cpu size={12} style={{ verticalAlign: -2, marginRight: 5 }} />标准 stdio MCP Server，可独立接入任意 MCP Client</div>
              <div>· 招聘抓取采用 HTTP 优先 + 本机 Edge/Chrome 动态渲染降级 + 防 SSRF 校验</div>
              <div>· 写库与导出日程强制经过 LangGraph interrupt 人工确认门禁</div>
            </div>
          </section>
        </div>
      </div>
    </main>
  );
}
