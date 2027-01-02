import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { resolveImageUrl } from "../../lib/images";

interface MarkdownRendererProps {
  content: string;
  expanded?: boolean;
}

/**
 * XSS-safe GFM Markdown renderer (react-markdown escapes all raw HTML by default;
 * no rehype-raw or dangerouslySetInnerHTML is enabled).
 */
export default function MarkdownRenderer({ content, expanded = false }: MarkdownRendererProps) {
  return (
    <div
      className={`space-y-2.5 break-words text-[var(--text-primary)] ${
        expanded ? "text-[15px] leading-7" : "text-sm leading-relaxed"
      }`}
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => (
            <h3 className={`font-display font-bold ${expanded ? "text-xl pt-2" : "text-base pt-1"}`}>
              {children}
            </h3>
          ),
          h2: ({ children }) => (
            <h4 className={`font-display font-bold ${expanded ? "text-lg pt-2" : "text-[15px] pt-1"}`}>
              {children}
            </h4>
          ),
          h3: ({ children }) => (
            <h5 className={`font-display font-bold ${expanded ? "text-base pt-1.5" : "text-sm pt-1"}`}>
              {children}
            </h5>
          ),
          p: ({ children }) => <p className="leading-relaxed">{children}</p>,
          ul: ({ children }) => <ul className="list-disc space-y-1 pl-5">{children}</ul>,
          ol: ({ children }) => <ol className="list-decimal space-y-1 pl-5">{children}</ol>,
          li: ({ children }) => <li className="leading-relaxed">{children}</li>,
          blockquote: ({ children }) => (
            <blockquote className="rounded-r-xl border-l-3 border-[var(--brand)] bg-[var(--brand-soft)]/50 px-3.5 py-2 text-[var(--text-secondary)]">
              {children}
            </blockquote>
          ),
          code: ({ className, children, ...props }) => {
            const isBlock = Boolean(className?.includes("language-"));
            if (isBlock) {
              return (
                <code
                  className="font-mono text-xs leading-relaxed text-slate-100"
                  {...props}
                >
                  {children}
                </code>
              );
            }
            return (
              <code
                className="rounded bg-[var(--bg-muted)] px-1.5 py-0.5 font-mono text-[12px] text-[var(--brand-text)]"
                {...props}
              >
                {children}
              </code>
            );
          },
          pre: ({ children }) => (
            <pre className="thin-scroll overflow-x-auto rounded-xl border border-[var(--border-subtle)] bg-slate-950 p-3.5">
              {children}
            </pre>
          ),
          table: ({ children }) => (
            <div className="thin-scroll overflow-x-auto rounded-xl border border-[var(--border-subtle)]">
              <table className="w-full border-collapse text-left text-xs">{children}</table>
            </div>
          ),
          thead: ({ children }) => (
            <thead className="bg-[var(--bg-muted)] text-[var(--text-primary)]">{children}</thead>
          ),
          th: ({ children }) => (
            <th className="border-b border-[var(--border-subtle)] px-3 py-2 font-bold">{children}</th>
          ),
          td: ({ children }) => (
            <td className="border-b border-[var(--border-subtle)] px-3 py-2 text-[var(--text-secondary)]">
              {children}
            </td>
          ),
          a: ({ href, children }) => {
            const safeHref =
              href && (href.startsWith("https://") || href.startsWith("http://"))
                ? href
                : undefined;
            if (!safeHref) return <span>{children}</span>;
            return (
              <a
                href={safeHref}
                target="_blank"
                rel="noopener noreferrer"
                className="font-semibold text-[var(--brand)] underline underline-offset-2"
              >
                {children}
              </a>
            );
          },
          img: ({ src, alt }) => {
            if (!src) return null;
            const safeSrc = resolveImageUrl(src);
            if (!safeSrc) return null;
            return (
              <img
                src={safeSrc}
                alt={alt || "Study diagram"}
                loading="lazy"
                crossOrigin="use-credentials"
                className="my-2 max-h-72 max-w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] object-contain shadow-xs"
              />
            );
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
