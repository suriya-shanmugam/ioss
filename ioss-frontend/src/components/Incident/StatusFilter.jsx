import React from 'react'
import { AlertCircle, CheckCircle, Clock, AlertTriangle } from 'lucide-react'

const StatusFilter = ({ activeFilter, onFilterChange }) => {
  const filters = [
    { value: 'all', label: 'All', icon: AlertCircle },
    { value: 'unresolved', label: 'Unresolved', icon: AlertTriangle },
    { value: 'inprogress', label: 'In Progress', icon: Clock },
    { value: 'resolved', label: 'Resolved', icon: CheckCircle },
  ]

  return (
    <div className="flex flex-wrap gap-2 mb-6">
      {filters.map(({ value, label, icon }) => (
        <button
          key={value}
          onClick={() => onFilterChange(value)}
          className={`flex items-center gap-2 px-4 py-2 rounded-lg font-medium transition-all ${
            activeFilter === value
              ? 'bg-blue-600 text-white shadow-md'
              : 'bg-white text-gray-700 border border-gray-300 hover:bg-gray-50'
          }`}
        >
          {React.createElement(icon, { size: 16 })}
          {label}
        </button>
      ))}
    </div>
  )
}

export default StatusFilter
