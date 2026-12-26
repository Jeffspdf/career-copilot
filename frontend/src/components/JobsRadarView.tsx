import { useEffect, useState } from 'react';
import {
  BookmarkPlus,
  ExternalLink,
  MapPin,
  MessageSquare,
  RefreshCw,
  Search,
  Sparkles,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { BigTechCompany, BigTechJob, BigTechJobSourceStatus } from '../types';

interface JobsRadarViewProps {
  onAnalyzeJob: (job: BigTechJob) => void;
  onMockInterviewJob: (job: BigTechJob) => void;
}

const DIRECTIONS = [
  { label: '全部研发', kw: '' },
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

  const fetchJobs = async (companyKey = selectedCompany, kw = keyword) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.searchBigTechJobs({
        companies: companyKey,
        keyword: kw.trim(),
        limit: companyKey === 'all' ? 4 : 10,
      });
      setJobs(res.items || []);
      setSources(res.sources || []);
    } catch (e) {
      setError(e instanceof Error ? e.message : '拉取大厂岗位失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    api.getJobCompanies().then((r) => setCompanies(r.items || [])).catch(() => {});
    void fetchJobs('all', '');
  }, []);

  const handleSaveToKnowledge = async (job: BigTechJob) => {
    setNotice(null);
    const safeName = `${job.company}_${job.title}`.replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 46) + '.md';
    const md = [
      `# ${job.company} - ${job.title}`,
      `- 城市：${job.city} | 类型：${job.recruit_type} | 类别：${job.category}`,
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
          <h1 className="page-title">大厂研发岗位</h1>
        </div>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={loading}
          onClick={() => fetchJobs(selectedCompany, keyword)}
        >
          <RefreshCw size={14} className={loading ? 'spin' : ''} />
          {loading ? '同步中...' : '刷新官网'}
        </button>
      </div>

      {notice && <div className="banner success">{notice}</div>}
      {error && <div className="banner error">{error}</div>}

      {/* Filter Bar */}
      <section className="card" style={{ padding: 20, marginBottom: 22 }}>
        <div className="jobs-filter-row">
          <div className="chip-row">
            <button
              type="button"
              className={`mode-pill ${selectedCompany === 'all' ? 'active' : ''}`}
              onClick={() => {
                setSelectedCompany('all');
                void fetchJobs('all', keyword);
              }}
            >
              全部 6 家
            </button>
            {companies.map((c) => (
              <button
                key={c.key}
                type="button"
                className={`mode-pill ${selectedCompany === c.key ? 'active' : ''}`}
                onClick={() => {
                  setSelectedCompany(c.key);
                  void fetchJobs(c.key, keyword);
                }}
              >
                {c.name}
              </button>
            ))}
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
              placeholder="搜岗位关键词（如 Java / Go / 前端 / 实习）"
            />
            <button type="submit" className="btn btn-primary" style={{ padding: '6px 14px', fontSize: 12.5 }}>
              检索
            </button>
          </form>
        </div>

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
          <div className="muted">正在实时拉取大厂招聘官网研发岗位...</div>
        </div>
      ) : jobs.length === 0 ? (
        <div className="card" style={{ padding: 48, textAlign: 'center' }}>
          <div className="muted">当前条件下暂无匹配岗位，可更换关键词或切换公司重试。</div>
        </div>
      ) : (
        <div className="jobs-grid">
          {jobs.map((job) => (
            <article key={job.id} className="job-card">
              <div className="job-card-head">
                <span className="chip blue">{job.company}</span>
                <span className="chip">{job.recruit_type}</span>
              </div>
              <h3 className="job-card-title" onClick={() => setActiveJob(job)}>
                {job.title}
              </h3>
              <div className="job-card-meta">
                <span><MapPin size={12} style={{ verticalAlign: -2, marginRight: 3 }} />{job.city}</span>
                {job.department && <span>· {job.department}</span>}
              </div>
              <p className="job-card-snippet">
                {job.description || job.requirement || '点击查看详情或跳转官网'}
              </p>

              <div className="job-card-actions">
                <button
                  type="button"
                  className="btn btn-primary"
                  style={{ padding: '6px 12px', fontSize: 12 }}
                  onClick={() => onAnalyzeJob(job)}
                >
                  <Sparkles size={12} />
                  匹配打分
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ padding: '6px 12px', fontSize: 12 }}
                  onClick={() => onMockInterviewJob(job)}
                >
                  <MessageSquare size={12} />
                  模拟面试
                </button>
                <button
                  type="button"
                  className="btn btn-ghost"
                  style={{ padding: '6px 8px' }}
                  onClick={() => handleSaveToKnowledge(job)}
                  title="存入知识库"
                >
                  <BookmarkPlus size={14} />
                </button>
                <a
                  href={job.url}
                  target="_blank"
                  rel="noreferrer"
                  className="btn btn-ghost"
                  style={{ padding: '6px 8px' }}
                  title="前往官网查看"
                >
                  <ExternalLink size={14} />
                </a>
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Job Detail Modal */}
      {activeJob && (
        <div className="modal-backdrop" onClick={() => setActiveJob(null)}>
          <div className="modal-sheet" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <div>
                <div className="chip-row" style={{ marginBottom: 8 }}>
                  <span className="chip blue">{activeJob.company}</span>
                  <span className="chip">{activeJob.city}</span>
                  <span className="chip">{activeJob.recruit_type}</span>
                </div>
                <h2 style={{ margin: 0, fontSize: 20 }}>{activeJob.title}</h2>
              </div>
              <button type="button" className="icon-btn" onClick={() => setActiveJob(null)}>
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
              <div style={{ display: 'flex', gap: 10, paddingTop: 12, borderTop: '1px solid var(--border-hairline)' }}>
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
          </div>
        </div>
      )}
    </main>
  );
}
