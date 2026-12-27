import { useEffect, useState } from 'react';
import { Brain, CheckCircle2, FileText, FolderGit2, Globe, Image as ImageIcon, List, MessageSquare, Trash2, Upload, X } from 'lucide-react';
import { ApiError, api } from '../api';
import { Markdown, type Heading } from './Markdown';
import { Modal } from './Modal';
import type { KnowledgeDocument, KnowledgeItem, WeaknessItem } from '../types';

type ImportMode = 'image' | 'repo' | 'url' | 'text';

const categories = [
  { key: 'resume', label: '个人简历', color: 'green' },
  { key: 'notes', label: '面经与笔记', color: 'blue' },
  { key: 'jd', label: '岗位 JD', color: 'amber' },
] as const;
type Category = typeof categories[number]['key'];

function CategorySelect({ item, disabled, onSaved, onError, onBusy }: {
  item: KnowledgeItem | KnowledgeDocument;
  disabled: boolean;
  onSaved: (item: KnowledgeItem) => void;
  onError: (message: string) => void;
  onBusy: (busy: boolean) => void;
}) {
  const [pending, setPending] = useState<Category | null>(null);
  const value = pending ?? item.category;
  const change = async (category: Category) => {
    setPending(category);
    onBusy(true);
    onError('');
    try {
      onSaved(await api.updateKnowledgeCategory(item.filename, category));
    } catch (err) {
      onError(`修改分类失败：${err instanceof Error ? err.message : '请稍后重试'}`);
    } finally {
      setPending(null);
      onBusy(false);
    }
  };
  return (
    <select aria-label={`修改分类 ${item.filename}`} value={value} disabled={disabled}
      className={`chip category-select ${categories.find(entry => entry.key === value)?.color ?? ''}`}
      onChange={event => change(event.target.value as Category)}>
      {categories.map(entry => <option key={entry.key} value={entry.key}>{entry.label}</option>)}
    </select>
  );
}

interface KnowledgeMemoryViewProps {
  onStartRepoInterview?: (repoName: string, filename: string) => void;
}

export function KnowledgeMemoryView({ onStartRepoInterview }: KnowledgeMemoryViewProps) {
  const [preview, setPreview] = useState<string | null>(null);
  const [docs, setDocs] = useState<KnowledgeItem[]>([]);
  const [filter, setFilter] = useState<Category | 'all'>('all');
  const [search, setSearch] = useState('');
  const [changingCategory, setChangingCategory] = useState(false);
  const [categoryError, setCategoryError] = useState('');
  const query = search.trim().toLowerCase();
  const visibleDocs = docs.filter(doc => (filter === 'all' || doc.category === filter)
    && (doc.filename.toLowerCase().includes(query) || doc.preview.toLowerCase().includes(query)));
  const replaceDoc = (item: KnowledgeItem) => {
    setDocs(prev => prev.map(doc => doc.filename === item.filename ? item : doc));
  };
  const [weaknesses, setWeaknesses] = useState<WeaknessItem[]>([]);
  const [importMode, setImportMode] = useState<ImportMode>('image');

  const [filename, setFilename] = useState('');
  const [category, setCategory] = useState('notes');
  const [content, setContent] = useState('');

  const [imageFile, setImageFile] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(null);
  const [useVisionLlm, setUseVisionLlm] = useState(false);

  const [webUrl, setWebUrl] = useState('');
  const [repoPath, setRepoPath] = useState('');
  const [repoFocus, setRepoFocus] = useState('');
  const [lastImportedRepo, setLastImportedRepo] = useState<{ repoName: string; filename: string } | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pendingOverwrite, setPendingOverwrite] = useState<{
    kind: ImportMode;
    filename: string;
    category: string;
    content?: string;
    file?: File;
    useVisionLlm?: boolean;
    url?: string;
    repoPath?: string;
    repoFocus?: string;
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

  const selectImage = (file: File) => {
    setImageFile(file);
    setImportMode('image');
    if (!filename.trim()) {
      const stamp = new Date().toISOString().slice(5, 16).replace(/[-:T]/g, '');
      const stem = file.name && file.name !== 'image.png' ? file.name.replace(/\.[^.]+$/, '') : `面经截图_${stamp}`;
      setFilename(`${stem}.md`);
    }
    const reader = new FileReader();
    reader.onload = () => setImagePreview(typeof reader.result === 'string' ? reader.result : null);
    reader.readAsDataURL(file);
  };

  // Support direct Ctrl+V clipboard screenshot paste anywhere in this view
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      if (preview) return;
      const items = e.clipboardData?.items;
      if (!items) return;
      for (const item of items) {
        if (item.type.startsWith('image/')) {
          const blob = item.getAsFile();
          if (blob) {
            e.preventDefault();
            selectImage(blob);
            return;
          }
        }
      }
    };
    window.addEventListener('paste', onPaste);
    return () => window.removeEventListener('paste', onPaste);
  }, [filename, preview]);

  const handleFilePick = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.type.startsWith('image/')) {
      selectImage(file);
      return;
    }
    const text = await file.text();
    setImportMode('text');
    setFilename(file.name);
    setContent(text);
  };

  const executeImport = async (
    payload: NonNullable<typeof pendingOverwrite>,
    overwrite = false,
  ) => {
    setSubmitting(true);
    setError(null);
    setStatusMsg(null);
    try {
      if (payload.kind === 'image' && payload.file) {
        const res = await api.importImageKnowledge({
          file: payload.file,
          filename: payload.filename,
          category: payload.category,
          overwrite,
          useVisionLlm: payload.useVisionLlm,
        });
        setImageFile(null);
        setImagePreview(null);
        setFilename('');
        setPendingOverwrite(null);
        setStatusMsg(`已识别并入库 ${res.item.filename}（${res.ocr_engine === 'vision_llm' ? '视觉模型' : '本机 Windows OCR'}）`);
      } else if (payload.kind === 'repo' && payload.repoPath) {
        const res = await api.importLocalRepoKnowledge({
          repo_path: payload.repoPath,
          filename: payload.filename || undefined,
          focus: payload.repoFocus || undefined,
          category: payload.category,
          save_to_knowledge: true,
          overwrite,
        });
        setRepoPath('');
        setRepoFocus('');
        setFilename('');
        setPendingOverwrite(null);
        const savedName = res.item?.filename || payload.filename;
        setLastImportedRepo({ repoName: res.analysis.repo_name, filename: savedName });
        setStatusMsg(
          `已扫描 ${res.analysis.repo_name}（${res.analysis.total_files_scanned} 个文件，识别 ${res.analysis.frameworks.slice(0, 4).join(' / ') || '源码结构'}）并生成面经库 ${savedName}`,
        );
      } else if (payload.kind === 'url' && payload.url) {
        const res = await api.importUrlKnowledge({
          url: payload.url,
          filename: payload.filename,
          category: payload.category,
          overwrite,
        });
        setWebUrl('');
        setFilename('');
        setPendingOverwrite(null);
        setStatusMsg(`已抓取并入库 ${res.item.filename}`);
      } else if (payload.kind === 'text' && payload.content) {
        await api.uploadKnowledge({
          filename: payload.filename,
          content: payload.content,
          category: payload.category,
          overwrite,
        });
        setFilename('');
        setContent('');
        setPendingOverwrite(null);
        setStatusMsg(`已保存 ${payload.filename}`);
      }
      await loadAll();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setPendingOverwrite(payload);
        return;
      }
      setError(err instanceof Error ? err.message : '导入失败');
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const rawName = filename.trim();
    const cleanName = rawName
      ? rawName.endsWith('.md') || rawName.endsWith('.txt')
        ? rawName
        : `${rawName}.md`
      : '';

    if (importMode === 'image') {
      if (!imageFile) return;
      await executeImport({
        kind: 'image',
        file: imageFile,
        filename: cleanName || 'screenshot.md',
        category,
        useVisionLlm,
      });
    } else if (importMode === 'repo') {
      if (!repoPath.trim()) return;
      await executeImport({
        kind: 'repo',
        repoPath: repoPath.trim(),
        repoFocus: repoFocus.trim(),
        filename: cleanName,
        category,
      });
    } else if (importMode === 'url') {
      if (!webUrl.trim()) return;
      await executeImport({
        kind: 'url',
        url: webUrl.trim(),
        filename: cleanName,
        category,
      });
    } else {
      if (!cleanName || !content.trim()) return;
      await executeImport({
        kind: 'text',
        filename: cleanName,
        content,
        category,
      });
    }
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
        <h1 className="page-title">知识库与记忆</h1>
      </div>

      {statusMsg && (
        <div className="banner success">
          <span>{statusMsg}</span>
          {lastImportedRepo && onStartRepoInterview && (
            <button
              type="button"
              className="btn btn-primary"
              style={{ padding: '5px 12px', fontSize: 12 }}
              onClick={() => onStartRepoInterview(lastImportedRepo.repoName, lastImportedRepo.filename)}
            >
              <MessageSquare size={12} />
              立即模拟面试
            </button>
          )}
        </div>
      )}
      {error && <div className="banner error">{error}</div>}
      {pendingOverwrite && (
        <div className="banner info">
          <span>
            已存在同名文档 <strong className="mono">{pendingOverwrite.filename}</strong>，确认覆盖吗？
          </span>
          <div style={{ display: 'flex', gap: 8 }}>
            <button
              type="button"
              className="btn btn-primary"
              style={{ padding: '5px 12px', fontSize: 12 }}
              onClick={() => executeImport(pendingOverwrite, true)}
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
          <form className="card" style={{ padding: 24 }} onSubmit={handleSubmit}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 18 }}>
              <div className="segmented-nav">
                <button
                  type="button"
                  className={`nav-pill ${importMode === 'image' ? 'active' : ''}`}
                  onClick={() => setImportMode('image')}
                >
                  <ImageIcon size={13} />
                  截图识字
                </button>
                <button
                  type="button"
                  className={`nav-pill ${importMode === 'repo' ? 'active' : ''}`}
                  onClick={() => setImportMode('repo')}
                >
                  <FolderGit2 size={13} />
                  本地项目
                </button>
                <button
                  type="button"
                  className={`nav-pill ${importMode === 'url' ? 'active' : ''}`}
                  onClick={() => setImportMode('url')}
                >
                  <Globe size={13} />
                  网页链接
                </button>
                <button
                  type="button"
                  className={`nav-pill ${importMode === 'text' ? 'active' : ''}`}
                  onClick={() => setImportMode('text')}
                >
                  <FileText size={13} />
                  文档 / 文本
                </button>
              </div>

              <label className="btn btn-secondary" style={{ cursor: 'pointer' }}>
                <Upload size={14} />
                选择文件
                <input
                  type="file"
                  accept=".png,.jpg,.jpeg,.webp,.bmp,.md,.txt"
                  style={{ display: 'none' }}
                  onChange={handleFilePick}
                />
              </label>
            </div>

            <div className="field-grid" style={{ marginBottom: 14 }}>
              <div className="field">
                <label>保存名称</label>
                <input
                  className="input"
                  value={filename}
                  onChange={(e) => setFilename(e.target.value)}
                  placeholder={importMode === 'image' ? '面经截图_字节一面.md' : 'my_resume.md'}
                  required={importMode === 'text'}
                />
              </div>
              <div className="field">
                <label>分类</label>
                <select className="select" value={category} onChange={(e) => setCategory(e.target.value)}>
                  {categories.map(entry => <option key={entry.key} value={entry.key}>{entry.label}</option>)}
                </select>
              </div>
            </div>

            {importMode === 'image' && (
              <div className="stack-sm" style={{ gap: 12 }}>
                <label
                  className="dropzone"
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault();
                    const file = e.dataTransfer.files?.[0];
                    if (file && file.type.startsWith('image/')) selectImage(file);
                  }}
                >
                  <input
                    type="file"
                    accept=".png,.jpg,.jpeg,.webp,.bmp"
                    style={{ display: 'none' }}
                    onChange={handleFilePick}
                  />
                  {imagePreview ? (
                    <img src={imagePreview} alt="待识别截图" className="dropzone-preview" />
                  ) : (
                    <div style={{ textAlign: 'center' }}>
                      <ImageIcon size={24} className="muted" style={{ marginBottom: 8 }} />
                      <div style={{ fontWeight: 500, fontSize: 14 }}>点击上传、拖入图片，或直接 Ctrl + V 粘贴截图</div>
                      <div className="tiny muted" style={{ marginTop: 4 }}>支持 PNG / JPG / WEBP · 默认本机免费 OCR</div>
                    </div>
                  )}
                </label>

                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 12.5, color: 'var(--text-secondary)', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={useVisionLlm}
                    onChange={(e) => setUseVisionLlm(e.target.checked)}
                  />
                  使用已配置的多模态视觉模型精修排版（需当前模型支持图片）
                </label>
              </div>
            )}

            {importMode === 'repo' && (
              <div className="stack-sm" style={{ gap: 12 }}>
                <div className="field">
                  <label>本机项目目录路径</label>
                  <input
                    className="input mono"
                    value={repoPath}
                    onChange={(e) => setRepoPath(e.target.value)}
                    placeholder="例如：C:\Users\23076\Desktop\learning-mall"
                    required
                  />
                </div>
                <div className="field">
                  <label>重点深挖方向（可选）</label>
                  <input
                    className="input"
                    value={repoFocus}
                    onChange={(e) => setRepoFocus(e.target.value)}
                    placeholder="例如：高并发、Redis 缓存、数据库事务、微服务"
                  />
                </div>
              </div>
            )}

            {importMode === 'url' && (
              <div className="field">
                <label>公开面经或岗位链接</label>
                <input
                  className="input"
                  value={webUrl}
                  onChange={(e) => setWebUrl(e.target.value)}
                  placeholder="https://..."
                  required
                />
              </div>
            )}

            {importMode === 'text' && (
              <div className="field">
                <label>正文内容</label>
                <textarea
                  className="textarea"
                  rows={6}
                  value={content}
                  onChange={(e) => setContent(e.target.value)}
                  placeholder="粘贴简历、面经或 JD 内容..."
                  required
                />
              </div>
            )}

            <div style={{ marginTop: 16, display: 'flex', justifyContent: 'flex-end' }}>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={
                  submitting ||
                  (importMode === 'image' && !imageFile) ||
                  (importMode === 'repo' && !repoPath.trim()) ||
                  (importMode === 'url' && !webUrl.trim())
                }
              >
                {submitting
                  ? '处理中...'
                  : importMode === 'image'
                    ? '识别并入库'
                    : importMode === 'repo'
                      ? '扫描并生成面经入库'
                      : importMode === 'url'
                        ? '抓取并入库'
                        : '保存入库'}
              </button>
            </div>
          </form>

          <div className="card" style={{ padding: 22 }}>
            <div style={{ fontWeight: 600, fontSize: 15, marginBottom: 14 }}>
              已入库文档（{docs.length}）
            </div>
            <div className="doc-filters">
              <div className="segmented-nav" role="group" aria-label="按分类筛选">
                <button type="button" className={`nav-pill ${filter === 'all' ? 'active' : ''}`}
                  aria-pressed={filter === 'all'} onClick={() => setFilter('all')}>全部 {docs.length}</button>
                {categories.map(entry => (
                  <button type="button" key={entry.key} className={`nav-pill ${filter === entry.key ? 'active' : ''}`}
                    aria-pressed={filter === entry.key} onClick={() => setFilter(entry.key)}>
                    {entry.label} {docs.filter(doc => doc.category === entry.key).length}
                  </button>
                ))}
              </div>
              <input type="search" className="input" aria-label="搜索文档" placeholder="搜索文件名或内容摘要"
                value={search} onChange={event => setSearch(event.target.value)} />
            </div>
            {categoryError && <div className="banner error" role="alert">{categoryError}</div>}
            <div className="stack-sm">
              {visibleDocs.map((doc) => (
                <div key={doc.filename} className="card-subtle doc-card">
                  <button type="button" className="doc-link" disabled={changingCategory} onClick={() => setPreview(doc.filename)}>
                    <div className="doc-meta">
                      <FileText size={14} />
                      <span className="mono" style={{ fontWeight: 600, fontSize: 13 }}>{doc.filename}</span>
                      <span className="chip">{Math.max(1, Math.round(doc.size_bytes / 1024))} KB</span>
                    </div>
                    <div className="tiny muted" style={{ lineHeight: 1.5 }}>{doc.preview}</div>
                  </button>
                  <CategorySelect item={doc} disabled={changingCategory} onBusy={setChangingCategory}
                    onSaved={replaceDoc} onError={setCategoryError} />
                  <button
                    type="button"
                    className="btn btn-ghost"
                    disabled={changingCategory}
                    style={{ alignSelf: 'flex-start', padding: '6px 8px' }}
                    onClick={() => handleDeleteDoc(doc.filename)}
                    title="删除文档"
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
              {!visibleDocs.length && <div className="tiny muted">{docs.length ? '没有匹配的文档' : '暂无文档'}</div>}
            </div>
          </div>
        </div>

        <section className="card" style={{ padding: 24 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600, fontSize: 16 }}>
              <Brain size={17} />
              薄弱点记忆
            </div>
            <span className="chip amber">{weaknesses.length}</span>
          </div>

          <div className="stack-sm">
            {weaknesses.length === 0 ? (
              <div className="card-subtle" style={{ padding: 20, textAlign: 'center' }}>
                <div className="tiny muted">暂无记录</div>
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
                    {w.count} 次 · {w.severity}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>
      </div>
      {preview && (
        <DocumentModal filename={preview} onClose={() => setPreview(null)} onSaved={replaceDoc} />
      )}
    </main>
  );
}

const readerWidths = { normal: '普通', wide: '宽屏', full: '全屏' } as const;

function DocumentModal({ filename, onClose, onSaved }: {
  filename: string;
  onClose: () => void;
  onSaved: (item: KnowledgeItem) => void;
}) {
  const [doc, setDoc] = useState<KnowledgeDocument | null>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [width, setWidth] = useState<keyof typeof readerWidths>('normal');
  const [fontSize, setFontSize] = useState(15);
  const [outline, setOutline] = useState<Heading[]>([]);
  const [outlineOpen, setOutlineOpen] = useState(() => !window.matchMedia('(max-width: 720px)').matches);
  const showOutline = draft === null && outline.length > 0;

  useEffect(() => {
    const controller = new AbortController();
    api.getDocument(filename, controller.signal).then(setDoc).catch(err => {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : '无法读取文档');
    });
    return () => controller.abort();
  }, [filename]);

  const save = async () => {
    if (!doc || draft === null) return;
    setSaving(true);
    setError('');
    try {
      const item = await api.uploadKnowledge({ filename, content: draft, category: doc.category, overwrite: true });
      onSaved(item);
      setDoc({ ...item, content: draft });
      setDraft(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存失败');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal label={filename} className={`reader reader-${width}`} onClose={() => !saving && onClose()}>
      <div className="modal-header doc-header">
        <h2 title={filename}>{filename}</h2>
        {doc && <CategorySelect item={doc} disabled={saving} onBusy={setSaving} onError={setError}
          onSaved={item => { onSaved(item); setDoc({ ...doc, category: item.category }); }} />}
        <button type="button" className="icon-btn" aria-label="关闭" disabled={saving} onClick={onClose}><X size={16} /></button>
      </div>
      {doc && (
        <div className="reader-toolbar">
          {showOutline && (
            <button type="button" className="btn btn-ghost" aria-expanded={outlineOpen}
              onClick={() => setOutlineOpen(open => !open)}><List size={15} />目录</button>
          )}
          <div className="segmented-nav" role="group" aria-label="阅读宽度">
            {(Object.keys(readerWidths) as (keyof typeof readerWidths)[]).map(value => (
              <button type="button" key={value} className={`nav-pill ${width === value ? 'active' : ''}`}
                aria-pressed={width === value} onClick={() => setWidth(value)}>{readerWidths[value]}</button>
            ))}
          </div>
          <div className="reader-font" role="group" aria-label="正文字号">
            <button type="button" className="btn btn-ghost" disabled={fontSize <= 12}
              onClick={() => setFontSize(size => size - 1)}>A-</button>
            <span>{fontSize}px</span>
            <button type="button" className="btn btn-ghost" disabled={fontSize >= 22}
              onClick={() => setFontSize(size => size + 1)}>A+</button>
          </div>
          <div className="reader-mode">
            {draft === null ? (
              <button type="button" className="btn btn-secondary" disabled={saving} onClick={() => setDraft(doc.content)}>编辑</button>
            ) : (
              <>
                <button type="button" className="btn btn-ghost" disabled={saving}
                  onClick={() => { setDraft(null); setError(''); }}>取消编辑</button>
                <button type="button" className="btn btn-primary" disabled={saving} onClick={save}>
                  {saving ? '保存中…' : '保存'}
                </button>
              </>
            )}
          </div>
        </div>
      )}
      {error && <div className="banner error" role="alert">{error}</div>}
      <div className="reader-layout">
        {showOutline && outlineOpen && (
          <nav className="reader-outline" aria-label="文档目录">
            {outline.map(heading => (
              <button type="button" key={heading.id} style={{ paddingLeft: 10 + (heading.level - 1) * 12 }}
                onClick={() => {
                  document.getElementById(heading.id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                  if (window.matchMedia('(max-width: 720px)').matches) setOutlineOpen(false);
                }}>{heading.title}</button>
            ))}
          </nav>
        )}
        <div className="doc-body" style={{ fontSize }}>
          {!doc ? !error && '加载中…' : draft !== null ? (
            <textarea autoFocus className="textarea mono" aria-label="文档正文" disabled={saving}
              value={draft} onChange={event => setDraft(event.target.value)} />
          ) : filename.toLowerCase().endsWith('.md') ? (
            <Markdown content={doc.content} onOutline={setOutline} />
          ) : (
            <div className="doc-text">{doc.content}</div>
          )}
        </div>
      </div>
    </Modal>
  );
}
