import React from 'react'
import { AlertTriangle } from 'lucide-react'

const ErrorMessage = ({ message, onRetry }) => {
  return (
    <div className="bg-red-50 border-2 border-red-200 rounded-lg p-6 mb-6">
      <div className="flex items-start gap-3">
        <AlertTriangle className="text-red-600 flex-shrink-0" size={24} />
        <div className="flex-1">
          <h3 className="text-red-900 font-semibold mb-1">
            Error Loading Incidents
          </h3>
          <p className="text-red-700 text-sm mb-3">{message}</p>
          {onRetry && (
            <button
              onClick={onRetry}
              className="px-4 py-2 bg-red-600 text-white rounded-lg text-sm font-medium hover:bg-red-700 transition-colors"
            >
              Retry
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

export default ErrorMessage
