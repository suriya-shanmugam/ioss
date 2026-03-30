import React from 'react'

const InsightItem = ({ insight, index }) => {
  const typeColors = {
    metric: 'bg-blue-50 border-blue-200',
    pattern: 'bg-purple-50 border-purple-200',
    trend: 'bg-green-50 border-green-200',
  }

  return (
    <div
      className={`p-4 rounded-lg border-2 ${typeColors[insight.type] || 'bg-gray-50 border-gray-200'}`}
    >
      <div className="flex items-start gap-3">
        <div className="flex-shrink-0 w-8 h-8 rounded-full bg-white border-2 border-current flex items-center justify-center font-bold text-sm">
          {index + 1}
        </div>
        <div className="flex-1">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold uppercase text-gray-500">
              {insight.type}
            </span>
            <span className="text-xs text-gray-400">•</span>
            <span className="text-xs font-mono text-gray-600">
              {insight.key}
            </span>
          </div>
          <p className="font-semibold text-gray-900 mb-1">{insight.value}</p>
          <p className="text-sm text-gray-600">{insight.description}</p>
        </div>
      </div>
    </div>
  )
}

export default InsightItem
