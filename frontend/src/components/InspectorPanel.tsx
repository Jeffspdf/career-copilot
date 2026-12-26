import { useEffect, useState } from 'react';
import {
  ChevronDown,
  History,
  Activity,
  Brain,
  Cpu,
  Download,
  FileSearch,
  Gauge,
  Layers,
  Wrench,
} from 'lucide-react';
import { api } from '../api';
import type { TelemetryState, TraceSummary } from '../types';

interface InspectorPanelProps {
  telemetry: TelemetryState;
  mcpToolsCount: number;
}

const WORKFLOW_STEPS: Array<{ key: string; label: string; desc: string }> = [
  { key: 'router', label: 'Router', desc: '意图分流' },
  { key: 'load_skill', label: 'Skill', desc: '动态加载技能' },
  { key: 'rag_retrieve', label: 'RAG', desc: '混合检索溯源' },
  { key: 'react_agent', label: 'ReAct & MCP', desc: '推理与工具调用' },
  { key: 'approval_gate', label: 'Approval Gate', desc: '写操作门禁' },
  { key: 'memory_update', label: 'Memory', desc: '长期记忆沉淀' },
  { key: 'finalize', label: 'Finalize', desc: '输出与追踪' },
];

export function InspectorPanel({ telemetry, mcpToolsCount }: InspectorPanelProps) {
  const hasAnyEvent =
    Boolean(telemetry.traceId) ||
    Object.keys(telemetry.nodes).length > 0 ||
    telemetry.tools.length > 0;

  return (
    <aside className="inspector" aria-label="Agent 实时透视面板">
      {/* Workflow Pipeline */}
      <section className="inspector-card">
        <h3 className="inspector-title">
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <Activity size={13} />
            Workflow 状态图
          </span>
          <span className="chip">{hasAnyEvent ? '实时追踪' : '待命'}</span>
        </h3>

        <div className="wf-list">
          {WORKFLOW_STEPS.map((step) => {
            const nodeData = telemetry.nodes[step.key];
            const status = nodeData?.status || 'idle';
            return (
              <div key={step.key} className={`wf-item ${status}`}>
                <div className="wf-left">
                  <span className={`wf-dot ${status}`} />
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600, fontSize: 12.5 }}>
                      {step.label}
                      <span className="muted" style={{ fontWeight: 400, marginLeft: 6 }}>
                        {step.desc}
                      </span>
                    </div>
                    {nodeData?.summary && (
                      <div
                        className="tiny muted"
                        style={{
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {nodeData.summary}
                      </div>
                    )}
                  </div>
                </div>
                {typeof nodeData?.duration_ms === 'number' && (
                  <span className="wf-ms">{nodeData.duration_ms}ms</span>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* Active Skill */}
      <section className="inspector-card">
        <h3 className="inspector-title">
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <Layers size={13} />
            当前加载 Skill
          </span>
          {telemetry.activeSkill && <span className="chip blue">{telemetry.activeSkill.name}</span>}
        </h3>
        {telemetry.activeSkill ? (
          <div>
            <div style={{ fontWeight: 600, fontSize: 13.5, marginBottom: 4 }}>
              {telemetry.activeSkill.title}
            </div>
            <div className="tiny muted" style={{ marginBottom: 6 }}>
              {telemetry.activeSkill.description}
            </div>
            <div className="tiny mono muted">{telemetry.activeSkill.path}</div>
          </div>
        ) : (
          <div className="tiny muted">待路由</div>
        )}
      </section>

      {/* Classical ML Match Scorecard */}
      {telemetry.mlScore && (
        <section className="inspector-card">
          <h3 className="inspector-title">
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <Gauge size={13} />
              经典 ML 匹配打分
            </span>
            <span className="chip green">scikit-learn</span>
          </h3>
          <div className="ml-score-row">
            <div>
              <span className="ml-score-big">{Math.round(telemetry.mlScore.score)}</span>
              <span className="muted" style={{ fontSize: 14, marginLeft: 4 }}>
                / 100
              </span>
            </div>
            <span className="tiny muted">TF-IDF + 技能特征模型</span>
          </div>
          <div className="ml-bar-track">
            <div
              className="ml-bar-fill"
              style={{ width: `${Math.min(100, Math.max(0, telemetry.mlScore.score))}%` }}
            />
          </div>

          {telemetry.mlScore.matched_skills.length > 0 && (
            <div style={{ marginBottom: 8 }}>
              <div className="tiny muted" style={{ marginBottom: 4 }}>
                已命中技能
              </div>
              <div className="chip-row">
                {telemetry.mlScore.matched_skills.map((s) => (
                  <span key={s} className="chip green">
                    {s}
                  </span>
                ))}
              </div>
            </div>
          )}

          {telemetry.mlScore.missing_skills.length > 0 && (
            <div>
              <div className="tiny muted" style={{ marginBottom: 4 }}>
                待补齐缺口
              </div>
              <div className="chip-row">
                {telemetry.mlScore.missing_skills.map((s) => (
                  <span key={s} className="chip amber">
                    {s}
                  </span>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {/* MCP Tool Calls */}
      <section className="inspector-card">
        <h3 className="inspector-title">
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <Wrench size={13} />
            MCP 工具调用
          </span>
          <span className="chip">{telemetry.tools.length} 次 / {mcpToolsCount} 可用</span>
        </h3>

        {telemetry.tools.length === 0 ? (
          <div className="tiny muted">暂无调用</div>
        ) : (
          <div className="stack-sm">
            {telemetry.tools.map((t, idx) => {
              const downloadUrl =
                typeof t.structured_result?.download_url === 'string'
                  ? t.structured_result.download_url
                  : null;
              return (
                <div key={`${t.tool_name}-${idx}`} className="tool-box">
                  <div className="tool-box-head">
                    <span className="mono" style={{ fontWeight: 600 }}>
                      {t.tool_name}
                    </span>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                      <span className="chip blue">{t.via.toUpperCase()}</span>
                      {typeof t.duration_ms === 'number' && (
                        <span className="wf-ms">{t.duration_ms}ms</span>
                      )}
                    </div>
                  </div>
                  {t.result_preview && (
                    <div className="tiny muted" style={{ wordBreak: 'break-word' }}>
                      {t.result_preview}
                    </div>
                  )}
                  {downloadUrl && (
                    <div style={{ marginTop: 8 }}>
                      <a href={downloadUrl} download className="btn btn-secondary" style={{ padding: '4px 10px', fontSize: 12 }}>
                        <Download size={12} />
                        下载 .ics 面试日历
                      </a>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* RAG Citations */}
      <section className="inspector-card">
        <h3 className="inspector-title">
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <FileSearch size={13} />
            RAG 检索溯源
          </span>
          <span className="chip">{telemetry.ragHits.length} 条引用</span>
        </h3>

        {telemetry.ragHits.length === 0 ? (
          <div className="tiny muted">暂无引用</div>
        ) : (
          <div className="stack-sm">
            {telemetry.ragHits.map((hit, i) => (
              <div key={`${hit.source}-${hit.chunk_id}-${i}`} className="rag-box">
                <div className="tool-box-head">
                  <span className="mono" style={{ fontWeight: 600, fontSize: 11.5 }}>
                    {hit.source}
                  </span>
                  <span className="chip">RRF {hit.score.toFixed(3)}</span>
                </div>
                <div className="tiny muted" style={{ lineHeight: 1.5 }}>
                  “{hit.snippet}”
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Memory & Run Telemetry */}
      {(telemetry.memoryEvents.length > 0 || telemetry.metrics) && (
        <section className="inspector-card">
          <h3 className="inspector-title">
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <Brain size={13} />
              记忆与可观测指标
            </span>
            {telemetry.metrics?.is_demo && <span className="chip blue">Demo 模式</span>}
          </h3>

          {telemetry.memoryEvents.length > 0 && (
            <div className="stack-sm" style={{ marginBottom: telemetry.metrics ? 12 : 0 }}>
              {telemetry.memoryEvents.map((m, i) => (
                <div key={i} className="tiny">
                  <span className={`chip ${m.action === 'write' ? 'amber' : 'blue'}`} style={{ marginRight: 6 }}>
                    {m.action === 'write' ? '写入薄弱点' : '读取记忆'}
                  </span>
                  <span className="muted">
                    {m.items.map((x) => x.topic).join(' · ') || '暂无记录'}
                  </span>
                </div>
              ))}
            </div>
          )}

          {telemetry.metrics && (
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(3, 1fr)',
                gap: 8,
                paddingTop: 10,
                borderTop: '1px solid var(--border-hairline)',
              }}
            >
              <div>
                <div className="tiny muted">总耗时</div>
                <div className="mono" style={{ fontWeight: 600, fontSize: 13 }}>
                  {telemetry.metrics.total_duration_ms}ms
                </div>
              </div>
              <div>
                <div className="tiny muted">Tokens</div>
                <div className="mono" style={{ fontWeight: 600, fontSize: 13 }}>
                  {telemetry.metrics.prompt_tokens + telemetry.metrics.completion_tokens}
                </div>
              </div>
              <div>
                <div className="tiny muted">
                  <Cpu size={11} style={{ verticalAlign: -1, marginRight: 2 }} />
                  估算成本
                </div>
                <div className="mono" style={{ fontWeight: 600, fontSize: 13 }}>
                  {telemetry.metrics.is_demo
                    ? '¥0.0000'
                    : telemetry.metrics.estimated_cost_cny === null
                      ? '费率未知'
                      : `¥${telemetry.metrics.estimated_cost_cny.toFixed(4)}`}
                </div>
              </div>
            </div>
          )}
        </section>
      )}
      <TraceHistory />
    </aside>
  );
}

function TraceHistory() {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<TraceSummary[]>([]);
  const [message, setMessage] = useState('');

  useEffect(() => {
    if (!open) return;
    let current = true;
    setMessage('加载中…');
    api.getTraces(10).then(result => {
      if (!current) return;
      setItems(result.items);
      setMessage(result.items.length ? '' : '暂无记录');
    }).catch(() => {
      if (current) setMessage('无法读取历史记录');
    });
    return () => { current = false; };
  }, [open]);

  return (
    <section className="inspector-card">
      <button type="button" className="trace-toggle" aria-expanded={open} onClick={() => setOpen(v => !v)}>
        <History size={14} />历史 Trace<ChevronDown size={14} />
      </button>
      {open && (
        <div className="trace-list">
          {message ? <span className="muted">{message}</span> : items.map(item => (
            <div key={item.trace_id} className="trace-row">
              <span>{item.skill_name || item.mode}</span>
              <span className="muted">{item.status}</span>
              <span className="muted">{item.total_duration_ms} ms · {item.prompt_tokens + item.completion_tokens} Tokens</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
