import React, { useState } from 'react'
import { AlertCircle, Database, Trash2 } from 'lucide-react'
import { useAuth } from '../../auth/useAuth'
import apiService from '../../services/api'

const INCIDENTS_PATH = '/incidents'
const TEAMS_PATH = '/teams'
const SETTINGS_PATH = '/settings'

const Header = ({ activeView, onViewChange, onSeedSuccess }) => {
  const { logout, user } = useAuth()
  const [isSeeding, setIsSeeding] = useState(false)
  const [isClearing, setIsClearing] = useState(false)

  const displayName = user?.name || user?.email || user?.username || 'Signed in'

  const handleSeed = async () => {
    try {
      setIsSeeding(true)
      await apiService.seedIncidents()
      if (onSeedSuccess) {
        await onSeedSuccess()
      }
    } finally {
      setIsSeeding(false)
    }
  }

  const handleClear = async () => {
    const confirmed = window.confirm(
      'Clear all incident, step, and attempt records from the database?'
    )
    if (!confirmed) {
      return
    }

    try {
      setIsClearing(true)
      await apiService.clearIncidents()
      if (onSeedSuccess) {
        await onSeedSuccess()
      }
    } finally {
      setIsClearing(false)
    }
  }

  return (
    <header className="bg-white border-b border-gray-200 sticky top-0 z-10 shadow-sm">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4">
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <AlertCircle className="text-blue-600" size={32} />
            <div>
              <h1 className="text-2xl font-bold text-gray-900">
                Incident Management
              </h1>
              <p className="text-sm text-gray-500">
                Monitor and manage system incidents
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {activeView === 'incidents' && (
              <>
                <button
                  onClick={handleSeed}
                  disabled={isSeeding || isClearing}
                  className="inline-flex items-center gap-2 rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-2 text-sm font-medium text-emerald-800 transition-colors hover:bg-emerald-100 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  <Database size={16} />
                  {isSeeding ? 'Seeding...' : 'Seed Data'}
                </button>
                <button
                  onClick={handleClear}
                  disabled={isSeeding || isClearing}
                  className="inline-flex items-center gap-2 rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-sm font-medium text-rose-800 transition-colors hover:bg-rose-100 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  <Trash2 size={16} />
                  {isClearing ? 'Clearing...' : 'Clear Data'}
                </button>
              </>
            )}
            <button
              onClick={() => onViewChange(INCIDENTS_PATH)}
              className={`rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                activeView === 'incidents'
                  ? 'bg-slate-900 text-white'
                  : 'border border-gray-300 text-gray-700 hover:bg-gray-50'
              }`}
            >
              Incidents
            </button>
            <button
              onClick={() => onViewChange(TEAMS_PATH)}
              className={`rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                activeView === 'teams'
                  ? 'bg-slate-900 text-white'
                  : 'border border-gray-300 text-gray-700 hover:bg-gray-50'
              }`}
            >
              Teams
            </button>
            <button
              onClick={() => onViewChange(SETTINGS_PATH)}
              className={`rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                activeView === 'settings'
                  ? 'bg-slate-900 text-white'
                  : 'border border-gray-300 text-gray-700 hover:bg-gray-50'
              }`}
            >
              Settings
            </button>
            <div className="text-right">
              <p className="text-sm font-medium text-gray-900">{displayName}</p>
              {user?.email && (
                <p className="text-xs text-gray-500">{user.email}</p>
              )}
            </div>
            <button
              onClick={logout}
              className="rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 transition-colors hover:bg-gray-50"
            >
              Sign Out
            </button>
          </div>
        </div>
      </div>
    </header>
  )
}

export default Header
