import React from 'react'

const Badge = ({ children, variant = 'default' }) => {
  const variants = {
    critical: 'bg-red-100 text-red-800 border-red-200',
    warning: 'bg-yellow-100 text-yellow-800 border-yellow-200',
    resolved: 'bg-green-100 text-green-800 border-green-200',
    completed: 'bg-green-100 text-green-800 border-green-200',
    unresolved: 'bg-red-100 text-red-800 border-red-200',
    failed: 'bg-red-100 text-red-800 border-red-200',
    escalated: 'bg-orange-100 text-orange-800 border-orange-200',
    pending_approval: 'bg-violet-100 text-violet-800 border-violet-200',
    inprogress: 'bg-blue-100 text-blue-800 border-blue-200',
    analyzing: 'bg-blue-100 text-blue-800 border-blue-200',
    executing: 'bg-amber-100 text-amber-800 border-amber-200',
    verifying: 'bg-cyan-100 text-cyan-800 border-cyan-200',
    proposed: 'bg-violet-100 text-violet-800 border-violet-200',
    approved: 'bg-blue-100 text-blue-800 border-blue-200',
    dispatched: 'bg-amber-100 text-amber-800 border-amber-200',
    rejected: 'bg-red-100 text-red-800 border-red-200',
    queued: 'bg-indigo-100 text-indigo-800 border-indigo-200',
    pending: 'bg-gray-100 text-gray-800 border-gray-200',
    retry_scheduled: 'bg-yellow-100 text-yellow-800 border-yellow-200',
    lease_expired: 'bg-orange-100 text-orange-800 border-orange-200',
    cancelled: 'bg-gray-200 text-gray-700 border-gray-300',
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
