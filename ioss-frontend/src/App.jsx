import React, { useState } from 'react'
import { useAuth } from './auth/useAuth'
import AuthGate from './components/Auth/AuthGate'
import Header from './components/Layout/Header'
import StatusFilter from './components/Incident/StatusFilter'
import IncidentList from './components/Incident/IncidentList'
import IncidentDetailModal from './components/IncidentDetail/IncidentDetailModal'
import LoadingSpinner from './components/UI/LoadingSpinner'
import ErrorMessage from './components/UI/ErrorMessage'
import ProfileSettingsPage from './components/Profile/ProfileSettingsPage'
import { useIncidents } from './hooks/useIncidents'

function IncidentDashboard({ activeView, onViewChange }) {
  const [statusFilter, setStatusFilter] = useState('all')
  const [selectedIncidentId, setSelectedIncidentId] = useState(null)

  const { incidents, loading, error, hasMore, loadMore, refetch } =
    useIncidents(statusFilter)

  const handleFilterChange = (newFilter) => {
    setStatusFilter(newFilter)
  }

  const handleIncidentClick = (incident) => {
    setSelectedIncidentId(incident.incident_id)
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <Header activeView={activeView} onViewChange={onViewChange} />

      {activeView === 'settings' ? (
        <ProfileSettingsPage />
      ) : (
        <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
          <StatusFilter
            activeFilter={statusFilter}
            onFilterChange={handleFilterChange}
          />

          {error && <ErrorMessage message={error} onRetry={refetch} />}

          {loading && incidents.length === 0 ? (
            <LoadingSpinner />
          ) : (
            <>
              <IncidentList
                incidents={incidents}
                filter={statusFilter}
                onIncidentClick={handleIncidentClick}
              />

              {hasMore && (
                <div className="mt-6 text-center">
                  <button
                    onClick={loadMore}
                    disabled={loading}
                    className="px-6 py-3 bg-blue-600 text-white rounded-lg font-medium hover:bg-blue-700 disabled:bg-gray-400 disabled:cursor-not-allowed transition-colors"
                  >
                    {loading ? 'Loading...' : 'Load More'}
                  </button>
                </div>
              )}
            </>
          )}
        </main>
      )}

      {activeView === 'incidents' && selectedIncidentId && (
        <IncidentDetailModal
          incidentId={selectedIncidentId}
          onClose={() => setSelectedIncidentId(null)}
        />
      )}
    </div>
  )
}

function App() {
  const { error, isAuthenticated, isConfigError, isLoading, login } = useAuth()
  const [activeView, setActiveView] = useState('incidents')

  if (!isAuthenticated) {
    return (
      <AuthGate
        error={error}
        isConfigError={isConfigError}
        isLoading={isLoading}
        onLogin={login}
      />
    )
  }

  return (
    <IncidentDashboard activeView={activeView} onViewChange={setActiveView} />
  )
}

export default App
