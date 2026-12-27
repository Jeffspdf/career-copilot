import { useEffect, useRef, useState } from 'react';
import {
  BookmarkPlus,
  ExternalLink,
  MapPin,
  MessageSquare,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  X,
} from 'lucide-react';
import { api } from '../api';
import { Modal } from './Modal';
import type { BigTechCompany, BigTechJob, BigTechJobSourceStatus } from '../types';

interface JobsRadarViewProps {
  onAnalyzeJob: (job: BigTechJob) => void;
  onMockInterviewJob: (job: BigTechJob) => void;
}

const DIRECTIONS = [
  { label: '全部方向', kw: '' },
  { label: '后端', kw: '后端' },
  { label: '前端', kw: '前端' },
  { label: '全栈', kw: '全栈' },
  { label: 'AI / Agent', kw: 'AI' },
  { label: '算法', kw: '算法' },
  { label: '客户端', kw: '客户端' },
  { label: '测开', kw: '测试' },
];

export function JobsRadarView({ onAnalyzeJob, onMockInterviewJob }: JobsRadarViewProps) {
  const [companies, setCompanies] = useState<BigTechCompany[]>([]);
  const [selectedCompany, setSelectedCompany] = useState<string>('all');
  const [keyword, setKeyword] = useState('');
  const [jobs, setJobs] = useState<BigTechJob[]>([]);
  const [sources, setSources] = useState<BigTechJobSourceStatus[]>([]);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [activeJob, setActiveJob] = useState<BigTechJob | null>(null);

  const [adding, setAdding] = useState(false);
  const [savingSource, setSavingSource] = useState(false);
  const search = useRef<AbortController | null>(null);

  const fetchJobs = async (companyKey = selectedCompany, kw = keyword, forceRefresh = false) => {
    search.current?.abort();
    const controller = new AbortController();
    search.current = controller;
    setLoading(true);
    setError(null);
    try {
      const res = await api.searchBigTechJobs({
        companies: companyKey,
        keyword: kw.trim(),
        limit: companyKey === 'all' ? 4 : 10,
        refresh: forceRefresh,
      }, controller.signal);
      if (controller.signal.aborted) return;
      setJobs(res.items || []);
      setSources(res.sources || []);
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : '职位搜索失败');
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  };

  useEffect(() => {
    let current = true;
    api.getJobCompanies().then(r => {
      if (current) setCompanies(r.items);
    }).catch(() => {
      if (current) setError('无法读取公司列表');
    });
    void fetchJobs('all', '');
    return () => {
      current = false;
      search.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 2200);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const selectCompany = (key: string) => {
    setSelectedCompany(key);
    void fetchJobs(key, keyword);
  };

  const addCompany = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setSavingSource(true);
    try {
      const company = await api.addJobSource(String(form.get('name')).trim(), String(form.get('url')).trim());
      setCompanies(prev => [...prev, company]);
      setAdding(false);
      selectCompany(company.key);
    } catch (err) {
      setError(err instanceof Error ? err.message : '添加失败');
    } finally {
      setSavingSource(false);
    }
  };

  const removeCompany = async (company: BigTechCompany) => {
    if (!company.custom || company.id === undefined) return;
    setSavingSource(true);
    try {
      await api.deleteJobSource(company.id);
      setCompanies(prev => prev.filter(c => c.key !== company.key));
      if (selectedCompany === company.key || selectedCompany === 'all') selectCompany('all');
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除失败');
    } finally {
      setSavingSource(false);
    }
  };

  const addApplication = async (job: BigTechJob) => {
    setError(null);
    try {
      const { items } = await api.getApplications();
      if (items.some(item => item.company === job.company && item.role === job.title)) {
        setNotice('已在投递看板中');
        return;
      }
      await api.upsertApplication({
        company: job.company, role: job.title, status: '准备投递', jd_url: job.url,
      });
      setNotice('已加入投递看板');
    } catch (err) {
      setError(err instanceof Error ? err.message : '加入投递失败');
    }
  };

  const handleSaveToKnowledge = async (job: BigTechJob) => {
    setNotice(null);
    const safeName = `${job.company}_${job.title}`.replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 46) + '.md';
    const md = [
      `# ${job.company} - ${job.title}`,
      ...[job.city && `城市：${job.city}`, job.recruit_type && `类型：${job.recruit_type}`,
        job.category && `类别：${job.category}`].filter(Boolean).map(field => `- ${field}`),
      `- 官网链接：${job.url}`,
      '',
      '## 岗位描述',
      job.description || '详见官网页面',
      '',
      '## 岗位要求',
      job.requirement || '详见官网页面',
    ].join('\n');
    try {
      await api.uploadKnowledge({ filename: safeName, content: md, category: 'jd', overwrite: true });
      setNotice(`已存入知识库：${safeName}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : '存入知识库失败');
    }
  };

  return (
    <main className="page-container">
      <div className="page-header">
        <div>
          <h1 className="page-title">职位搜索</h1>
        </div>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={loading}
          onClick={() => fetchJobs(selectedCompany, keyword, true)}
        >
          <RefreshCw size={14} className={loading ? 'spin' : ''} />
          {loading ? '同步中...' : '刷新官网'}
        </button>
      </div>

      {notice && <div className="jobs-notice" role="status">{notice}</div>}
      {error && <div className="banner error">{error}</div>}

      {/* Filter Bar */}
      <section className="card" style={{ padding: 20, marginBottom: 22 }}>
        <div className="jobs-filter-row">
          <div className="chip-row company-list">
            <button type="button" className={`mode-pill ${selectedCompany === 'all' ? 'active' : ''}`}
              onClick={() => selectCompany('all')}>全部来源</button>
            {companies.map(c => (
              <div key={c.key} className={`mode-pill company-pill ${selectedCompany === c.key ? 'active' : ''}`}>
                <button type="button" onClick={() => selectCompany(c.key)}>{c.name}</button>
                {c.custom && (
                  <button type="button" aria-label={`删除公司 ${c.name}`} disabled={savingSource}
                    onClick={() => removeCompany(c)}><X size={12} /></button>
                )}
              </div>
            ))}
            <button type="button" className="mode-pill add-company" aria-expanded={adding}
              onClick={() => setAdding(v => !v)}>
              <Plus size={13} />添加公司
            </button>
          </div>

          <form
            className="jobs-search"
            onSubmit={(e) => {
              e.preventDefault();
              void fetchJobs(selectedCompany, keyword);
            }}
          >
            <Search size={15} className="muted" />
            <input
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              placeholder="搜索岗位关键词..."
            />
            <button type="submit" className="btn btn-primary" style={{ padding: '6px 14px', fontSize: 12.5 }}>
              检索
            </button>
          </form>
        </div>

        {adding && (
          <form className="company-form" onSubmit={addCompany}>
            <input autoFocus className="input" name="name" placeholder="公司名称" aria-label="公司名称" required />
            <input className="input" name="url" type="url" placeholder="招聘官网链接" aria-label="招聘官网链接" required />
            <button type="submit" className="btn btn-primary" disabled={savingSource}>添加</button>
          </form>
        )}

        <div className="chip-row" style={{ marginTop: 14 }}>
          {DIRECTIONS.map((d) => (
            <button
              key={d.label}
              type="button"
              className={`chip ${keyword === d.kw ? 'blue' : ''}`}
              style={{ cursor: 'pointer' }}
              onClick={() => {
                setKeyword(d.kw);
                void fetchJobs(selectedCompany, d.kw);
              }}
            >
              {d.label}
            </button>
          ))}
        </div>

        {/* Official Portals Strip */}
        {sources.length > 0 && (
          <div className="portal-strip">
            {sources.map((s) => (
              <a
                key={s.company_key}
                href={s.portal_url}
                target="_blank"
                rel="noreferrer"
                className="portal-pill"
                title={s.error || s.company}
              >
                <span className={`status-dot ${s.status === 'ok' ? 'ok' : 'warn'}`} />
                <span>{s.company}</span>
                <span className="muted">{s.status === 'ok' ? `${s.count}` : '受限'}</span>
                <ExternalLink size={11} className="muted" />
              </a>
            ))}
          </div>
        )}
      </section>

      {/* Job Cards */}
      {loading ? (
        <div className="card" style={{ padding: 48, textAlign: 'center' }}>
          <div className="muted">正在搜索职位…</div>
        </div>
      ) : jobs.length === 0 ? (
        <div className="card" style={{ padding: 48, textAlign: 'center' }}>
          <div className="muted">暂无匹配职位</div>
        </div>
      ) : (
        <div className="jobs-grid">
          {jobs.map((job) => (
            <article key={job.id} className="job-card">
              <div className="job-card-head">
                <span className="chip blue">{job.company}</span>
                <span className="job-links">
                  <button type="button" className="btn btn-ghost" onClick={() => handleSaveToKnowledge(job)}
                    title="存入知识库" aria-label="存入知识库"><BookmarkPlus size={14} /></button>
                  <a href={job.url} target="_blank" rel="noreferrer" className="btn btn-ghost"
                    title="前往官网查看" aria-label="前往官网查看"><ExternalLink size={14} /></a>
                </span>
              </div>
              <h3 className="job-card-title">
                <button type="button" onClick={() => setActiveJob(job)}>{job.title}</button>
              </h3>
              {(job.city || job.department || job.recruit_type) && (
                <div className="job-card-meta">
                  {job.city && <span><MapPin size={12} /> {job.city}</span>}
                  {[job.department, job.recruit_type].filter(Boolean).join(' · ')}
                </div>
              )}
              <p className="job-card-snippet">
                {job.description || job.requirement || '点击查看详情或跳转官网'}
              </p>

              <div className="job-card-actions">
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => onAnalyzeJob(job)}
                >
                  <Sparkles size={12} />
                  匹配打分
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => onMockInterviewJob(job)}
                >
                  <MessageSquare size={12} />
                  模拟面试
                </button>
                <button type="button" className="btn btn-secondary" onClick={() => addApplication(job)}>
                  <Plus size={12} />加入投递
                </button>
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Job Detail Modal */}
      {activeJob && (
        <Modal label={activeJob.title} onClose={() => setActiveJob(null)}>
          <div className="modal-header">
            <div>
              <div className="chip-row" style={{ marginBottom: 8 }}>
                <span className="chip blue">{activeJob.company}</span>
                {activeJob.city && <span className="chip">{activeJob.city}</span>}
                {activeJob.recruit_type && <span className="chip">{activeJob.recruit_type}</span>}
              </div>
              <h2 style={{ margin: 0, fontSize: 20 }}>{activeJob.title}</h2>
            </div>
            <button type="button" className="icon-btn" aria-label="关闭" onClick={() => setActiveJob(null)}>
              <X size={16} />
            </button>
          </div>
          <div className="modal-body" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {activeJob.description && (
              <div>
                <div style={{ fontWeight: 600, fontSize: 13.5, marginBottom: 6 }}>岗位描述</div>
                <div className="tiny muted" style={{ whiteSpace: 'pre-wrap', lineHeight: 1.7 }}>
                  {activeJob.description}
                </div>
              </div>
            )}
            {activeJob.requirement && (
              <div>
                <div style={{ fontWeight: 600, fontSize: 13.5, marginBottom: 6 }}>岗位要求</div>
                <div className="tiny muted" style={{ whiteSpace: 'pre-wrap', lineHeight: 1.7 }}>
                  {activeJob.requirement}
                </div>
              </div>
            )}
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, paddingTop: 12, borderTop: '1px solid var(--border-hairline)' }}>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => {
                  const target = activeJob;
                  setActiveJob(null);
                  onAnalyzeJob(target);
                }}
              >
                <Sparkles size={14} />
                用简历匹配打分
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  const target = activeJob;
                  setActiveJob(null);
                  onMockInterviewJob(target);
                }}
              >
                <MessageSquare size={14} />
                针对此岗模拟面试
              </button>
              <a href={activeJob.url} target="_blank" rel="noreferrer" className="btn btn-ghost">
                <ExternalLink size={14} />
                官网详情
              </a>
            </div>
          </div>
        </Modal>
      )}
    </main>
  );
}
