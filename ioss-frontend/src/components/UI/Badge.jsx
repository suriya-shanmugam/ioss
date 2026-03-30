import React from 'react'

const Badge = ({ children, variant = 'default' }) => {
  const variants = {
    critical: 'bg-red-100 text-red-800 border-red-200',
    warning: 'bg-yellow-100 text-yellow-800 border-yellow-200',
    resolved: 'bg-green-100 text-green-800 border-green-200',
    unresolved: 'bg-red-100 text-red-800 border-red-200',
    inprogress: 'bg-blue-100 text-blue-800 border-blue-200',
    default: 'bg-gray-100 text-gray-800 border-gray-200',
  }

  return (
    <span
      className={`px-2 py-1 text-xs font-medium rounded-full border ${variants[variant] || variants.default}`}
    >
      {children}
    </span>
  )
}

export default Badge
