import { useEffect, useState } from 'react';
import { Brain, CheckCircle2, FileText, Trash2, Upload } from 'lucide-react';
import { ApiError, api } from '../api';
import type { KnowledgeItem, WeaknessItem } from '../types';

export function KnowledgeMemoryView() {
  const [docs, setDocs] = useState<KnowledgeItem[]>([]);
  const [weaknesses, setWeaknesses] = useState<WeaknessItem[]>([]);
  const [filename, setFilename] = useState('');
  const [category, setCategory] = useState('resume');
  const [content, setContent] = useState('');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pendingOverwrite, setPendingOverwrite] = useState<{
    filename: string;
    content: string;
    category: string;
  } | null>(null);

  const loadAll = async () => {
    setError(null);
    try {
      const [kRes, mRes] = await Promise.all([api.getKnowledge(), api.getMemory()]);
      setDocs(kRes.items || []);
      setWeaknesses(mRes.weaknesses || []);
    } catch (e) {
      setError(e instanceof Error ? e.message : '加载知识库失败');
    }
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const handleFilePick = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setFilename(file.name);
    setContent(text);
  };

  const submitDoc = async (payload: { filename: string; content: string; category: string }, overwrite = false) => {
    setError(null);
    setStatusMsg(null);
    try {
      await api.uploadKnowledge({ ...payload, overwrite });
      setFilename('');
      setContent('');
      setPendingOverwrite(null);
      setStatusMsg(`已保存 ${payload.filename} 并即时刷新混合检索 RAG 索引。`);
      await loadAll();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setPendingOverwrite(payload);
        return;
      }
      setError(err instanceof Error ? err.message : '保存文档失败');
    }
  };

  const handleSaveDoc = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!filename.trim() || !content.trim()) return;
    const cleanName = filename.trim().endsWith('.md') || filename.trim().endsWith('.txt')
      ? filename.trim()
      : `${filename.trim()}.md`;
    await submitDoc({ filename: cleanName, content, category }, false);
  };

  const handleDeleteDoc = async (name: string) => {
    try {
      await api.deleteKnowledge(name);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除文档失败');
    }
  };

  const handleResolveWeakness = async (id: number) => {
    try {
      await api.deleteMemory(id);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : '更新记忆失败');
    }
  };

  return (
    <main className="page-container">
      <div className="page-header">
        <div>
          <h1 className="page-title">知识库与长期记忆</h1>
          <p className="page-subtitle">
            放入你的真实简历、面经和目标 JD；模拟面试中答错或卡壳的知识点会自动沉淀到右侧长期记忆库。
          </p>
        </div>
      </div>

      {statusMsg && <div className="banner success">{statusMsg}</div>}
      {error && <div className="banner error">{error}</div>}
      {pendingOverwrite && (
        <div className="banner info">
          <span>
            知识库中已存在同名文件 <strong className="mono">{pendingOverwrite.filename}</strong>，确认要覆盖原文件吗？
          </span>
          <div style={{ display: 'flex', gap: 8 }}>
            <button
              type="button"
              className="btn btn-primary"
              style={{ padding: '5px 12px', fontSize: 12 }}
              onClick={() => submitDoc(pendingOverwrite, true)}
            >
              确认覆盖
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              style={{ padding: '5px 12px', fontSize: 12 }}
              onClick={() => setPendingOverwrite(null)}
            >
              取消
            </button>
          </div>
        </div>
      )}

      <div className="split-2">
        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
          <form className="card" style={{ padding: 24 }} onSubmit={handleSaveDoc}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
              <div style={{ fontWeight: 600, fontSize: 16 }}>导入简历 / 面经 / JD（支持 .md / .txt）</div>
              <label className="btn btn-secondary" style={{ cursor: 'pointer' }}>
                <Upload size={14} />
                选择本地文件
                <input type="file" accept=".md,.txt" style={{ display: 'none' }} onChange={handleFilePick} />
              </label>
            </div>

            <div className="field-grid" style={{ marginBottom: 14 }}>
              <div className="field">
                <label>文件名 *</label>
                <input
                  className="input"
                  value={filename}
                  onChange={(e) => setFilename(e.target.value)}
                  placeholder="例如：my_resume.md"
                  required
                />
              </div>
              <div className="field">
                <label>文档类型</label>
                <select className="select" value={category} onChange={(e) => setCategory(e.target.value)}>
                  <option value="resume">个人简历</option>
                  <option value="notes">面经与八股笔记</option>
                  <option value="jd">目标岗位 JD</option>
                </select>
              </div>
            </div>

            <div className="field">
              <label>正文内容 *</label>
              <textarea
                className="textarea"
                rows={6}
                value={content}
                onChange={(e) => setContent(e.target.value)}
                placeholder="直接粘贴你的简历 Markdown、面经或 JD 内容..."
                required
              />
            </div>

            <div style={{ marginTop: 16, display: 'flex', justifyContent: 'flex-end' }}>
              <button type="submit" className="btn btn-primary">保存并重建 RAG 索引</button>
            </div>
          </form>

          <div className="card" style={{ padding: 22 }}>
            <div style={{ fontWeight: 600, fontSize: 15, marginBottom: 14 }}>
              已入库文档（{docs.length} 份）
            </div>
            <div className="stack-sm">
              {docs.map((doc) => (
                <div
                  key={doc.filename}
                  className="card-subtle"
                  style={{ padding: '14px 16px', display: 'flex', justifyContent: 'space-between', gap: 14 }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                      <FileText size={14} />
                      <span className="mono" style={{ fontWeight: 600, fontSize: 13 }}>{doc.filename}</span>
                      <span className="chip">{Math.max(1, Math.round(doc.size_bytes / 1024))} KB</span>
                    </div>
                    <div className="tiny muted" style={{ lineHeight: 1.5 }}>{doc.preview}</div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-ghost"
                    style={{ alignSelf: 'flex-start', padding: '6px 8px' }}
                    onClick={() => handleDeleteDoc(doc.filename)}
                    title="删除文档"
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
              {docs.length === 0 && <div className="tiny muted">知识库为空，请先上传或粘贴简历与面经。</div>}
            </div>
          </div>
        </div>

        {/* Long-term Weakness Memory */}
        <section className="card" style={{ padding: 24 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600, fontSize: 16 }}>
              <Brain size={17} />
              长期记忆 · 薄弱知识点
            </div>
            <span className="chip amber">{weaknesses.length} 项待攻克</span>
          </div>
          <p className="tiny muted" style={{ marginTop: 0, marginBottom: 16 }}>
            跨会话持久化在本地 SQLite。下次开启模拟面试时，面试官会自动读取这里的内容进行重点复测。
          </p>

          <div className="stack-sm">
            {weaknesses.length === 0 ? (
              <div className="card-subtle" style={{ padding: 18, textAlign: 'center' }}>
                <div className="tiny muted">
                  暂无待攻克薄弱项。去工作台开启一次模拟面试，若遇到答不上来的问题，系统会自动记录到这里。
                </div>
              </div>
            ) : (
              weaknesses.map((w) => (
                <div key={w.id} className="card-subtle" style={{ padding: '14px 16px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <span style={{ fontWeight: 600, fontSize: 13.5 }}>{w.topic}</span>
                    <button
                      type="button"
                      className="btn btn-ghost"
                      style={{ padding: '4px 8px', fontSize: 12 }}
                      onClick={() => handleResolveWeakness(w.id)}
                    >
                      <CheckCircle2 size={13} />
                      已掌握
                    </button>
                  </div>
                  {w.note && <div className="tiny muted" style={{ marginTop: 6 }}>{w.note}</div>}
                  <div className="tiny muted" style={{ marginTop: 8 }}>
                    出现 {w.count} 次 · 优先级 {w.severity}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </main>
  );
}
