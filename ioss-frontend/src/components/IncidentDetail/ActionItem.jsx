import React from 'react'
import { Terminal } from 'lucide-react'

const ActionItem = ({ action, index, isLast }) => {
  return (
    <div className="relative">
      <div className="flex gap-4">
        {/* Timeline */}
        <div className="flex flex-col items-center">
          <div className="w-10 h-10 rounded-full bg-blue-600 text-white flex items-center justify-center font-bold shadow-md z-10">
            {index + 1}
          </div>
          {!isLast && <div className="w-0.5 h-full bg-blue-300 mt-2"></div>}
        </div>

        {/* Content */}
        <div className="flex-1 pb-8">
          <div className="bg-white border-2 border-gray-200 rounded-lg p-4 shadow-sm">
            <div className="mb-3">
              <div className="flex items-center gap-2 mb-2">
                <Terminal size={16} className="text-blue-600" />
                <span className="text-xs font-semibold text-gray-500 uppercase">
                  Command
                </span>
              </div>
              <code className="block bg-gray-900 text-green-400 px-3 py-2 rounded text-sm font-mono overflow-x-auto">
                {action.command}
              </code>
            </div>

            <div className="mb-3">
              <p className="text-sm text-gray-600 italic">
                {action.explanation}
              </p>
            </div>

            <div className="bg-blue-50 border-l-4 border-blue-600 p-3 rounded">
              <div className="flex items-center gap-2 mb-1">
                <span className="text-xs font-semibold text-blue-900 uppercase">
                  Result
                </span>
              </div>
              <p className="text-sm text-blue-900 font-medium">
                {action.result}
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default ActionItem
