import React from 'react'
import ReactMarkdown from 'react-markdown'
import remarkBreaks from 'remark-breaks'

const mdComponents = {
  p: ({ children }) => (
    <p className="mb-2 last:mb-0 leading-relaxed">{children}</p>
  ),
  ul: ({ children }) => (
    <ul className="my-2 ml-4 list-disc space-y-1 marker:text-gray-500">
      {children}
    </ul>
  ),
  ol: ({ children }) => (
    <ol className="my-2 ml-4 list-decimal space-y-1 marker:text-gray-500">
      {children}
    </ol>
  ),
  li: ({ children }) => <li className="leading-relaxed pl-0.5">{children}</li>,
  strong: ({ children }) => (
    <strong className="font-semibold text-gray-900">{children}</strong>
  ),
  code: ({ className, children, ...props }) => {
    const inline = !className
    return inline ? (
      <code
        className="rounded bg-gray-100 px-1 py-0.5 font-mono text-[0.85em] text-gray-800"
        {...props}
      >
        {children}
      </code>
    ) : (
      <code className={className} {...props}>
        {children}
      </code>
    )
  },
  pre: ({ children }) => (
    <pre className="my-2 overflow-x-auto rounded-md border border-gray-200 bg-gray-50 p-3 font-mono text-xs">
      {children}
    </pre>
  ),
  h1: ({ children }) => (
    <h3 className="mb-2 mt-3 text-base font-semibold text-gray-900">
      {children}
    </h3>
  ),
  h2: ({ children }) => (
    <h3 className="mb-2 mt-3 text-base font-semibold text-gray-900">
      {children}
    </h3>
  ),
  h3: ({ children }) => (
    <h4 className="mb-1 mt-2 text-sm font-semibold text-gray-900">
      {children}
    </h4>
  ),
}

export default function InsightMarkdown({
  children,
  className = '',
  emphasized = false,
}) {
  if (!children || !String(children).trim()) return null
  const tone = emphasized ? 'font-semibold text-gray-900' : 'text-gray-700'
  return (
    <div className={`text-sm ${tone} ${className}`}>
      <ReactMarkdown remarkPlugins={[remarkBreaks]} components={mdComponents}>
        {String(children)}
      </ReactMarkdown>
    </div>
  )
}
