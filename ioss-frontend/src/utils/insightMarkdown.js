/**
 * LLMs often return markdown-ish prose as a single line. Insert breaks so
 * react-markdown can render paragraphs, headings, and lists.
 */
export function normalizeInsightText(text) {
  if (!text || typeof text !== 'string') return ''
  let s = text.trim()
  if (!s) return ''

  // Break before "**Heading**:" (common LLM section pattern; avoids splitting inline **bold** mid-sentence)
  s = s.replace(/\s+(\*\*[^*]+\*\*:)/g, '\n\n$1')

  // Break before numbered sections: "1. **" "2. **"
  s = s.replace(/\s+(\d+\.\s+\*\*)/g, '\n\n$1')

  // Break before bullet lines: " * Something" (space + * + space + letter)
  s = s.replace(/\s+(\*\s+[A-Za-z*(`])/g, '\n$1')

  // Collapse 3+ newlines
  s = s.replace(/\n{3,}/g, '\n\n')
  return s.trim()
}

export function looksLikeJson(str) {
  if (!str || typeof str !== 'string') return false
  const t = str.trim()
  return (
    (t.startsWith('{') && t.endsWith('}')) ||
    (t.startsWith('[') && t.endsWith(']'))
  )
}
