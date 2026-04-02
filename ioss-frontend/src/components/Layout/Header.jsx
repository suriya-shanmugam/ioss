import React from 'react'
import { AlertCircle } from 'lucide-react'
import { useAuth } from '../../auth/useAuth'

const INCIDENTS_PATH = '/incidents'
const SETTINGS_PATH = '/settings'

const Header = ({ activeView, onViewChange }) => {
  const { logout, user } = useAuth()

  const displayName = user?.name || user?.email || user?.username || 'Signed in'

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
