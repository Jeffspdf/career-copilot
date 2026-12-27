import { memo, useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Check, Copy } from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

export function CopyButton({ getText }: { getText: () => string }) {
  const [status, setStatus] = useState('复制');
  const timer = useRef<number>();
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(getText());
      setStatus('已复制');
    } catch {
      setStatus('复制失败');
    }
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setStatus('复制'), 1500);
  };
  return (
    <button type="button" className="copy-btn" onClick={copy} aria-label={status} title={status}>
      {status === '已复制' ? <Check size={14} /> : <Copy size={14} />}
      {status === '复制失败' && status}
    </button>
  );
}

function CodeBlock({ children }: { children?: ReactNode }) {
  const code = useRef<HTMLPreElement>(null);
  return (
    <div className="code-block">
      <CopyButton getText={() => code.current?.textContent?.replace(/\n$/, '') ?? ''} />
      <pre ref={code}>{children}</pre>
    </div>
  );
}

export interface Heading {
  id: string;
  level: number;
  title: string;
}

export const Markdown = memo(function Markdown({ content, onOutline }: {
  content: string;
  onOutline?: (headings: Heading[]) => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const prefix = useId();
  useEffect(() => {
    if (!onOutline || !root.current) return;
    const headings = root.current.querySelectorAll('h1, h2, h3, h4');
    onOutline(Array.from(headings, (heading, index) => {
      heading.id = `${prefix}-heading-${index}`;
      const title = heading.textContent?.trim() || heading.querySelector('img')?.alt || '无标题';
      return { id: heading.id, level: Number(heading.tagName[1]), title };
    }));
  }, [content, onOutline, prefix]);

  return (
    <div className="markdown-body" ref={root}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ pre: CodeBlock }}>{content}</ReactMarkdown>
    </div>
  );
});
