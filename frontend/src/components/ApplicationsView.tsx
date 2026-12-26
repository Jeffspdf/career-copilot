import { useEffect, useState } from 'react';
import { ExternalLink, Plus, RefreshCw, Trash2 } from 'lucide-react';
import { api } from '../api';
import type { ApplicationItem } from '../types';

const STATUS_OPTIONS = ['准备投递', '已投递', '笔试中', '一面待进行', '二面待进行', 'HR面', 'Offer', '已结束'];

export function ApplicationsView() {
  const [items, setItems] = useState<ApplicationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);

  const [company, setCompany] = useState('');
  const [role, setRole] = useState('');
  const [status, setStatus] = useState('已投递');
  const [jdUrl, setJdUrl] = useState('');
  const [matchScore, setMatchScore] = useState('');
  const [nextInterviewAt, setNextInterviewAt] = useState('');
  const [notes, setNotes] = useState('');

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getApplications();
      setItems(res.items || []);
    } catch (e) {
      setError(e instanceof Error ? e.message : '加载投递记录失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!company.trim() || !role.trim()) return;
    try {
      await api.upsertApplication({
        company: company.trim(),
        role: role.trim(),
        status,
        jd_url: jdUrl.trim(),
        match_score: matchScore ? Number(matchScore) : null,
        next_interview_at: nextInterviewAt.trim(),
        notes: notes.trim(),
      });
      setCompany('');
      setRole('');
      setJdUrl('');
      setMatchScore('');
      setNextInterviewAt('');
      setNotes('');
      setShowForm(false);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存失败');
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await api.deleteApplication(id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除失败');
    }
  };

  const activeCount = items.filter((i) => !['已结束'].includes(i.status)).length;
  const scored = items.filter((i) => typeof i.match_score === 'number');
  const avgScore = scored.length
    ? Math.round(scored.reduce((acc, cur) => acc + (cur.match_score || 0), 0) / scored.length)
    : null;

  return (
    <main className="page-container">
      <div className="page-header">
        <div>
          <h1 className="page-title">投递看板</h1>
          <p className="page-subtitle">与 MCP 工具实时共享同一份本地 SQLite 投递库，支持对话审批写入与手动维护。</p>
        </div>
        <div style={{ display: 'flex', gap: 10 }}>
          <button type="button" className="btn btn-secondary" onClick={load}>
            <RefreshCw size={14} />
            刷新
          </button>
          <button type="button" className="btn btn-primary" onClick={() => setShowForm((v) => !v)}>
            <Plus size={14} />
            {showForm ? '收起表单' : '新增投递'}
          </button>
        </div>
      </div>

      {error && <div className="banner error">{error}</div>}

      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">总投递岗位</div>
          <div className="kpi-value">{items.length}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">流程推进中</div>
          <div className="kpi-value">{activeCount}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">平均 ML 匹配分</div>
          <div className="kpi-value">{avgScore !== null ? `${avgScore}` : '—'}</div>
        </div>
      </div>

      {showForm && (
        <form className="card" style={{ padding: 24, marginBottom: 24 }} onSubmit={handleSave}>
          <div className="field-grid">
            <div className="field">
              <label>公司名称 *</label>
              <input className="input" value={company} onChange={(e) => setCompany(e.target.value)} placeholder="如：字节跳动 - 抖音财经" required />
            </div>
            <div className="field">
              <label>岗位名称 *</label>
              <input className="input" value={role} onChange={(e) => setRole(e.target.value)} placeholder="如：AI 全栈开发实习生" required />
            </div>
            <div className="field">
              <label>当前状态</label>
              <select className="select" value={status} onChange={(e) => setStatus(e.target.value)}>
                {STATUS_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>{opt}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>下次面试时间</label>
              <input className="input" value={nextInterviewAt} onChange={(e) => setNextInterviewAt(e.target.value)} placeholder="如：2026-12-30 14:00" />
            </div>
            <div className="field">
              <label>招聘链接（可选）</label>
              <input className="input" value={jdUrl} onChange={(e) => setJdUrl(e.target.value)} placeholder="https://jobs.bytedance.com/..." />
            </div>
            <div className="field">
              <label>匹配度评分（0-100，可选）</label>
              <input className="input" type="number" min={0} max={100} value={matchScore} onChange={(e) => setMatchScore(e.target.value)} placeholder="由 ML 自动计算或手动填" />
            </div>
          </div>
          <div className="field" style={{ marginTop: 14 }}>
            <label>备注</label>
            <input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="重点考察方向、内推人或复盘提醒" />
          </div>
          <div style={{ marginTop: 18, display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
            <button type="button" className="btn btn-secondary" onClick={() => setShowForm(false)}>取消</button>
            <button type="submit" className="btn btn-primary">保存到投递库</button>
          </div>
        </form>
      )}

      <div className="data-table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>公司与岗位</th>
              <th>状态</th>
              <th>ML 匹配分</th>
              <th>下次面试</th>
              <th>备注</th>
              <th style={{ textAlign: 'right' }}>操作</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={6} className="muted">正在加载投递记录...</td></tr>
            ) : items.length === 0 ? (
              <tr><td colSpan={6} className="muted">暂无投递记录，可点击右上角新增或在工作台通过对话录入。</td></tr>
            ) : (
              items.map((item) => (
                <tr key={item.id}>
                  <td>
                    <div style={{ fontWeight: 600 }}>{item.company}</div>
                    <div className="tiny muted" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                      <span>{item.role}</span>
                      {item.jd_url && (
                        <a href={item.jd_url} target="_blank" rel="noreferrer" title="查看原 JD 链接">
                          <ExternalLink size={11} />
                        </a>
                      )}
                    </div>
                  </td>
                  <td>
                    <span className={`chip ${item.status.includes('Offer') ? 'green' : item.status.includes('面') ? 'blue' : ''}`}>
                      {item.status}
                    </span>
                  </td>
                  <td className="mono">
                    {typeof item.match_score === 'number' ? `${Math.round(item.match_score)} / 100` : '—'}
                  </td>
                  <td className="tiny muted">{item.next_interview_at || '—'}</td>
                  <td className="tiny muted" style={{ maxWidth: 260 }}>{item.notes || '—'}</td>
                  <td style={{ textAlign: 'right' }}>
                    <button
                      type="button"
                      className="btn btn-ghost"
                      style={{ padding: '6px 10px' }}
                      onClick={() => handleDelete(item.id)}
                      title="删除"
                    >
                      <Trash2 size={14} />
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </main>
  );
}
