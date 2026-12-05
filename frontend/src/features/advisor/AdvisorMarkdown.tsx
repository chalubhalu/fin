import { useState, type ReactNode } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Check, Copy } from 'lucide-react';

function CodeBlock({ children, className }: { children: ReactNode; className?: string | undefined }) {
  const [copied, setCopied] = useState(false);
  const text = String(children ?? '').replace(/\n$/, '');

  const handleCopy = () => {
    void navigator.clipboard?.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div
      className="relative my-2 rounded-xl border overflow-hidden"
      style={{
        borderColor: 'var(--border-subtle)',
        backgroundColor: 'var(--bg-surface)',
      }}
    >
      <div
        className="flex items-center justify-between px-3 py-1 border-b text-[10px]"
        style={{
          borderColor: 'var(--border-subtle)',
          backgroundColor: 'var(--bg-surface-subtle)',
          color: 'var(--text-muted)',
        }}
      >
        <span>{className?.replace('language-', '') || 'text'}</span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1 font-medium cursor-pointer hover:underline"
          style={{ color: 'var(--text-secondary)' }}
        >
          {copied ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
          <span>{copied ? 'Copied' : 'Copy'}</span>
        </button>
      </div>
      <pre className="p-3 overflow-x-auto text-[11px] font-mono leading-relaxed">
        <code className={className}>{text}</code>
      </pre>
    </div>
  );
}

/**
 * Safe Markdown + GFM renderer for Advisor responses.
 * Never uses rehype-raw or dangerouslySetInnerHTML.
 */
export function AdvisorMarkdown({ content }: { content: string }) {
  return (
    <div className="space-y-2 text-xs leading-relaxed" style={{ color: 'var(--text-primary)' }}>
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => <h1 className="text-sm font-bold pt-1">{children}</h1>,
          h2: ({ children }) => <h2 className="text-sm font-semibold pt-1">{children}</h2>,
          h3: ({ children }) => <h3 className="text-xs font-semibold pt-1">{children}</h3>,
          p: ({ children }) => <p className="leading-relaxed">{children}</p>,
          strong: ({ children }) => (
            <strong className="font-semibold tabular-nums">{children}</strong>
          ),
          ul: ({ children }) => <ul className="list-disc pl-4 space-y-1">{children}</ul>,
          ol: ({ children }) => <ol className="list-decimal pl-4 space-y-1">{children}</ol>,
          li: ({ children }) => <li className="leading-relaxed">{children}</li>,
          blockquote: ({ children }) => (
            <blockquote
              className="border-l-2 pl-3 py-1 my-1.5 rounded-r-lg text-xs"
              style={{
                borderColor: 'var(--brand-primary)',
                backgroundColor: 'var(--bg-surface)',
                color: 'var(--text-secondary)',
              }}
            >
              {children}
            </blockquote>
          ),
          table: ({ children }) => (
            <div
              className="my-2 overflow-x-auto rounded-xl border"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
            >
              <table className="w-full border-collapse text-xs tabular-nums">{children}</table>
            </div>
          ),
          thead: ({ children }) => (
            <thead style={{ backgroundColor: 'var(--bg-surface-subtle)' }}>{children}</thead>
          ),
          th: ({ children }) => (
            <th
              className="px-3 py-2 text-left font-semibold border-b whitespace-nowrap"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
            >
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td
              className="px-3 py-1.5 border-b whitespace-nowrap"
              style={{ borderColor: 'var(--border-subtle)' }}
            >
              {children}
            </td>
          ),
          code: ({ className, children }) => {
            const isBlock = Boolean(className) || String(children ?? '').includes('\n');
            if (isBlock) {
              return <CodeBlock className={className}>{children}</CodeBlock>;
            }
            return (
              <code
                className="rounded px-1 py-0.5 text-[11px] font-mono"
                style={{
                  backgroundColor: 'var(--bg-surface)',
                  color: 'var(--brand-primary)',
                }}
              >
                {children}
              </code>
            );
          },
        }}
      >
        {content}
      </Markdown>
    </div>
  );
}
