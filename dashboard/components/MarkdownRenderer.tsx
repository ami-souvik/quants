import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

const markdownComponents: Components = {
  h1: ({ children }) => (
    <h1 className="mt-6 mb-3 text-[20px] font-semibold tracking-tight text-text first:mt-0">
      {children}
    </h1>
  ),
  h2: ({ children }) => (
    <h2 className="mt-8 mb-3 border-b border-border pb-2 text-[13px] font-semibold uppercase tracking-widest text-text first:mt-0">
      {children}
    </h2>
  ),
  h3: ({ children }) => (
    <h3 className="mt-5 mb-2 text-[14px] font-semibold text-text">
      {children}
    </h3>
  ),
  p: ({ children }) => (
    <p className="my-2.5 text-[13px] leading-relaxed text-muted">{children}</p>
  ),
  strong: ({ children }) => (
    <strong className="font-semibold text-text">{children}</strong>
  ),
  em: ({ children }) => <em className="italic text-subtle">{children}</em>,
  hr: () => <hr className="my-6 border-border" />,
  blockquote: ({ children }) => (
    <blockquote className="my-4 border-l-2 border-accent bg-surface px-4 py-3 text-[13px] text-text [&>p]:my-1 [&>p]:text-text">
      {children}
    </blockquote>
  ),
  ul: ({ children }) => (
    <ul className="my-2.5 list-disc space-y-1.5 pl-5 text-[13px] leading-relaxed text-muted">
      {children}
    </ul>
  ),
  ol: ({ children }) => (
    <ol className="my-2.5 list-decimal space-y-2.5 pl-5 text-[13px] leading-relaxed text-muted marker:font-mono marker:font-semibold marker:text-text">
      {children}
    </ol>
  ),
  li: ({ children }) => <li className="pl-0.5">{children}</li>,
  a: ({ href, children }) => (
    <a
      href={href}
      target={href?.startsWith("http") ? "_blank" : undefined}
      rel={href?.startsWith("http") ? "noreferrer noopener" : undefined}
      className="font-medium text-text underline decoration-black/25 underline-offset-2 hover:decoration-text"
    >
      {children}
    </a>
  ),
  code: ({ className, children, ...props }) => {
    const isBlock = Boolean(className?.includes("language-"));
    if (isBlock) {
      return (
        <code
          className={`block font-mono text-[12px] leading-relaxed text-text ${className ?? ""}`}
          {...props}
        >
          {children}
        </code>
      );
    }
    return (
      <code
        className="rounded border border-border bg-surface px-1.5 py-0.5 font-mono text-[11.5px] text-text"
        {...props}
      >
        {children}
      </code>
    );
  },
  pre: ({ children }) => (
    <pre className="my-3 overflow-x-auto rounded-lg border border-border bg-surface p-3.5 font-mono text-[12px] text-text">
      {children}
    </pre>
  ),
  table: ({ children }) => (
    <div className="my-4 overflow-x-auto rounded-lg border border-border bg-bg">
      <table className="w-full border-collapse text-left text-[12.5px]">
        {children}
      </table>
    </div>
  ),
  thead: ({ children }) => (
    <thead className="border-b border-border bg-surface text-[10.5px] uppercase tracking-wider text-subtle">
      {children}
    </thead>
  ),
  tbody: ({ children }) => (
    <tbody className="divide-y divide-border">{children}</tbody>
  ),
  tr: ({ children }) => (
    <tr className="transition-colors hover:bg-surface/60">{children}</tr>
  ),
  th: ({ children }) => (
    <th className="px-3 py-2.5 font-semibold text-muted">{children}</th>
  ),
  td: ({ children }) => (
    <td className="px-3 py-2.5 align-top leading-relaxed text-muted">
      {children}
    </td>
  ),
};

/**
 * Renders GFM Markdown documents with dashboard design tokens.
 */
export function MarkdownRenderer({ content }: { content: string }) {
  return (
    <article className="min-w-0">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={markdownComponents}
      >
        {content}
      </ReactMarkdown>
    </article>
  );
}
