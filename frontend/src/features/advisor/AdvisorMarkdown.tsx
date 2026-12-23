import { Children, Fragment, isValidElement, useState, type ReactNode } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Check, Copy } from 'lucide-react';
import type { AdvisorCitation } from '../../types/api';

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

const CITATION_GROUP_RE = /(\[\d+(?:\s*,\s*\d+)*\])/g;

function stripCitationTags(text: string): string {
  return text
    .replace(CITATION_GROUP_RE, '')
    .replace(/\s+([.,;:)])/g, '$1')
    .replace(/[,;]\s*\./g, '.')
    .replace(/ {2,}/g, ' ');
}

function renderTextWithCitations(
  node: ReactNode,
  validIndices: Set<number>,
  showCitations: boolean,
  onCiteClick?: (index: number) => void,
): ReactNode {
  if (!showCitations) {
    return Children.map(node, (child) => {
      if (typeof child === 'string') {
        return stripCitationTags(child);
      }
      if (isValidElement<{ children?: ReactNode }>(child) && child.props.children !== undefined) {
        if (child.type === 'code' || child.type === CodeBlock) {
          return child;
        }
        return {
          ...child,
          props: {
            ...child.props,
            children: renderTextWithCitations(child.props.children, validIndices, false, onCiteClick),
          },
        };
      }
      return child;
    });
  }

  if (validIndices.size === 0 || !onCiteClick) return node;

  return Children.map(node, (child, childIdx) => {
    if (typeof child === 'string') {
      const parts = child.split(CITATION_GROUP_RE);
      if (parts.length === 1) return child;
      return (
        <Fragment key={childIdx}>
          {parts.map((part, pIdx) => {
            if (part.startsWith('[') && part.endsWith(']')) {
              const nums = part
                .slice(1, -1)
                .split(',')
                .map((s) => Number(s.trim()))
                .filter((n) => Number.isInteger(n) && validIndices.has(n));
              if (nums.length > 0) {
                return (
                  <span key={pIdx} className="inline-flex items-baseline gap-0.5 mx-0.5 align-baseline">
                    {nums.map((num) => (
                      <button
                        key={num}
                        type="button"
                        data-testid={`inline-citation-${num}`}
                        onClick={() => onCiteClick(num)}
                        className="inline-flex items-center justify-center rounded-full px-1.5 min-w-[16px] h-[16px] text-[10px] font-semibold leading-none align-super cursor-pointer transition-colors"
                        style={{
                          backgroundColor: 'var(--brand-subtle)',
                          color: 'var(--brand-primary)',
                        }}
                        title={`View source [${num}]`}
                      >
                        {num}
                      </button>
                    ))}
                  </span>
                );
              }
            }
            return <Fragment key={pIdx}>{part}</Fragment>;
          })}
        </Fragment>
      );
    }

    if (isValidElement<{ children?: ReactNode }>(child) && child.props.children !== undefined) {
      if (child.type === 'code' || child.type === CodeBlock) {
        return child;
      }
      return {
        ...child,
        props: {
          ...child.props,
          children: renderTextWithCitations(child.props.children, validIndices, showCitations, onCiteClick),
        },
      };
    }

    return child;
  });
}

/**
 * Safe Markdown + GFM renderer for Advisor responses.
 * Never uses rehype-raw or dangerouslySetInnerHTML.
 */
export function AdvisorMarkdown({
  content,
  citations = [],
  showCitations = false,
  onCiteClick,
  isStreaming = false,
}: {
  content: string;
  citations?: AdvisorCitation[];
  showCitations?: boolean;
  onCiteClick?: (index: number) => void;
  isStreaming?: boolean;
}) {
  const validIndices = new Set<number>(
    citations.map((c, idx) => c.index ?? idx + 1),
  );

  return (
    <div className="space-y-2.5 text-sm leading-relaxed" style={{ color: 'var(--text-primary)' }}>
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => <h1 className="text-base font-bold pt-1">{children}</h1>,
          h2: ({ children }) => <h2 className="text-sm font-semibold pt-1">{children}</h2>,
          h3: ({ children }) => <h3 className="text-sm font-semibold pt-0.5">{children}</h3>,
          p: ({ children }) => (
            <p className="leading-relaxed">
              {renderTextWithCitations(children, validIndices, showCitations, onCiteClick)}
            </p>
          ),
          strong: ({ children }) => (
            <strong className="font-semibold tabular-nums">
              {renderTextWithCitations(children, validIndices, showCitations, onCiteClick)}
            </strong>
          ),
          ul: ({ children }) => <ul className="list-disc pl-5 space-y-1">{children}</ul>,
          ol: ({ children }) => <ol className="list-decimal pl-5 space-y-1">{children}</ol>,
          li: ({ children }) => (
            <li className="leading-relaxed">
              {renderTextWithCitations(children, validIndices, showCitations, onCiteClick)}
            </li>
          ),
          blockquote: ({ children }) => (
            <blockquote
              className="border-l-2 pl-3 py-1 my-1.5 rounded-r-lg text-sm"
              style={{
                borderColor: 'var(--brand-primary)',
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-secondary)',
              }}
            >
              {renderTextWithCitations(children, validIndices, showCitations, onCiteClick)}
            </blockquote>
          ),
          table: ({ children }) => (
            <div
              className="my-2 overflow-x-auto max-w-full rounded-xl border"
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
              {renderTextWithCitations(children, validIndices, showCitations, onCiteClick)}
            </th>
          ),
          td: ({ children }) => (
            <td
              className="px-3 py-1.5 border-b whitespace-nowrap"
              style={{ borderColor: 'var(--border-subtle)' }}
            >
              {renderTextWithCitations(children, validIndices, showCitations, onCiteClick)}
            </td>
          ),
          code: ({ className, children }) => {
            const isBlock = Boolean(className) || String(children ?? '').includes('\n');
            if (isBlock) {
              return <CodeBlock className={className}>{children}</CodeBlock>;
            }
            return (
              <code
                className="rounded px-1 py-0.5 text-xs font-mono"
                style={{
                  backgroundColor: 'var(--bg-surface-subtle)',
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
      {isStreaming && (
        <span
          data-testid="advisor-streaming-caret"
          className="inline-block align-middle ml-0.5 text-xs animate-pulse"
          style={{ color: 'var(--brand-primary)' }}
        >
          ▌
        </span>
      )}
    </div>
  );
}
