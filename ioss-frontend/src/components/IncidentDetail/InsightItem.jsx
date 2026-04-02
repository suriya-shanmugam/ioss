import React from 'react'
import InsightMarkdown from './InsightMarkdown'
import {
  normalizeInsightText,
  looksLikeJson,
} from '../../utils/insightMarkdown'

const InsightItem = ({ insight, index }) => {
  const typeColors = {
    metric: 'bg-blue-50 border-blue-200',
    kubernetes: 'bg-amber-50 border-amber-200',
    log: 'bg-slate-50 border-slate-200',
    pattern: 'bg-purple-50 border-purple-200',
    trend: 'bg-green-50 border-green-200',
  }

  const valueMd = normalizeInsightText(insight.value)
  const descMd = normalizeInsightText(insight.description)
  const showResultPre =
    insight.result &&
    insight.result !== 'No tool results' &&
    (looksLikeJson(insight.result) || insight.result.includes('---\n'))

  return (
    <div
      className={`p-4 rounded-lg border-2 ${typeColors[insight.type] || 'bg-gray-50 border-gray-200'}`}
    >
      <div className="flex items-start gap-3">
        <div className="flex-shrink-0 w-8 h-8 rounded-full bg-white border-2 border-current flex items-center justify-center font-bold text-sm">
          {index + 1}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold uppercase text-gray-500">
              {insight.type}
            </span>
            <span className="text-xs text-gray-400">•</span>
            <span className="text-xs font-mono text-gray-600 break-all">
              {insight.key}
            </span>
          </div>
          <div className="mb-2">
            <InsightMarkdown emphasized>{valueMd}</InsightMarkdown>
          </div>
          <InsightMarkdown className="text-gray-600">{descMd}</InsightMarkdown>
          {insight.result && insight.result !== 'No tool results' && (
            <>
              {showResultPre ? (
                <pre className="mt-3 text-xs font-mono text-gray-800 bg-white/80 border border-gray-200 rounded p-3 max-h-64 overflow-auto whitespace-pre-wrap break-words">
                  {insight.result}
                </pre>
              ) : (
                <div className="mt-3 rounded-md border border-gray-200 bg-white/80 p-3 max-h-64 overflow-y-auto">
                  <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
                    Tool output
                  </p>
                  <InsightMarkdown>
                    {normalizeInsightText(insight.result)}
                  </InsightMarkdown>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}

export default InsightItem
