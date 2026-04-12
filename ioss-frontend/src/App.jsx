import React, { useEffect, useRef, useState } from 'react'
import { useAuth } from './auth/useAuth'
import AuthGate from './components/Auth/AuthGate'
import Header from './components/Layout/Header'
import StatusFilter from './components/Incident/StatusFilter'
import IncidentList from './components/Incident/IncidentList'
import IncidentDetailModal from './components/IncidentDetail/IncidentDetailModal'
import LoadingSpinner from './components/UI/LoadingSpinner'
import ErrorMessage from './components/UI/ErrorMessage'
import ProfileSettingsPage from './components/Profile/ProfileSettingsPage'
import TeamsPage from './components/Team/TeamsPage'
import { useIncidents } from './hooks/useIncidents'
import { useIncidentEventStream } from './hooks/useIncidentEventStream'
import apiService from './services/api'

const INCIDENTS_PATH = '/incidents'
const TEAMS_PATH = '/teams'
const SETTINGS_PATH = '/settings'
const HOME_PATH = '/'

const getRouteFromPath = (pathname) => {
  if (!pathname || pathname === HOME_PATH) {
    return { view: 'incidents', incidentId: null, pathname: HOME_PATH }
  }

  if (pathname === SETTINGS_PATH) {
    return { view: 'settings', incidentId: null, pathname: SETTINGS_PATH }
  }

  if (pathname === TEAMS_PATH) {
    return {
      view: 'teams',
      incidentId: null,
      teamId: null,
      pathname: TEAMS_PATH,
    }
  }

  if (pathname === INCIDENTS_PATH) {
    return {
      view: 'incidents',
      incidentId: null,
      teamId: null,
      pathname: INCIDENTS_PATH,
    }
  }

  if (pathname.startsWith(`${INCIDENTS_PATH}/`)) {
    const incidentId = pathname.slice(`${INCIDENTS_PATH}/`.length)
    if (incidentId) {
      return { view: 'incidents', incidentId, teamId: null, pathname }
    }
  }

  if (pathname.startsWith(`${TEAMS_PATH}/`)) {
    const teamId = pathname.slice(`${TEAMS_PATH}/`.length)
    if (teamId) {
      return { view: 'teams', incidentId: null, teamId, pathname }
    }
  }

  return {
    view: 'incidents',
    incidentId: null,
    teamId: null,
    pathname: INCIDENTS_PATH,
  }
}

const navigateTo = (pathname, { replace = false } = {}) => {
  const method = replace ? 'replaceState' : 'pushState'
  window.history[method]({}, '', pathname)
}

function IncidentDashboard({
  route,
  onNavigate,
  incidentListRefreshKey,
  incidentDetailRefreshKey,
}) {
  const [statusFilter, setStatusFilter] = useState('all')
  const { incidents, loading, error, hasMore, loadMore, refetch } =
    useIncidents(statusFilter, 10, incidentListRefreshKey)

  const handleFilterChange = (newFilter) => {
    setStatusFilter(newFilter)
  }

  const handleIncidentClick = (incident) => {
    onNavigate(`${INCIDENTS_PATH}/${incident.incident_id}`)
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <Header
        activeView={route.view}
        onViewChange={onNavigate}
        onSeedSuccess={refetch}
      />

      {route.view === 'settings' ? (
        <ProfileSettingsPage />
      ) : route.view === 'teams' ? (
        <TeamsPage
          initialTeamId={route.teamId}
          onTeamSelectionChange={(teamId) =>
            onNavigate(teamId ? `${TEAMS_PATH}/${teamId}` : TEAMS_PATH)
          }
        />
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

      {route.view === 'incidents' && route.incidentId && (
        <IncidentDetailModal
          incidentId={route.incidentId}
          refreshKey={incidentDetailRefreshKey}
          onClose={() => onNavigate(INCIDENTS_PATH)}
        />
      )}
    </div>
  )
}

function App() {
  const { error, isAuthenticated, isConfigError, isLoading, login } = useAuth()
  const [route, setRoute] = useState(() =>
    getRouteFromPath(window.location.pathname)
  )
  const [incidentListRefreshKey, setIncidentListRefreshKey] = useState(0)
  const [incidentDetailRefreshKey, setIncidentDetailRefreshKey] = useState(0)
  const listRefreshTimeoutRef = useRef(null)
  const detailRefreshTimeoutRef = useRef(null)

  useEffect(() => {
    const syncRoute = () => {
      setRoute(getRouteFromPath(window.location.pathname))
    }

    window.addEventListener('popstate', syncRoute)
    syncRoute()

    return () => {
      window.removeEventListener('popstate', syncRoute)
    }
  }, [])

  useEffect(() => {
    if (!isAuthenticated) {
      return
    }

    let isActive = true

    const ensureProfile = async () => {
      try {
        await apiService.getMyProfile()
      } catch (profileError) {
        if (isActive) {
          console.error('Failed to bootstrap user profile:', profileError)
        }
      }
    }

    ensureProfile()

    return () => {
      isActive = false
    }
  }, [isAuthenticated])

  useEffect(() => {
    return () => {
      if (listRefreshTimeoutRef.current !== null) {
        window.clearTimeout(listRefreshTimeoutRef.current)
      }
      if (detailRefreshTimeoutRef.current !== null) {
        window.clearTimeout(detailRefreshTimeoutRef.current)
      }
    }
  }, [])

  const scheduleListRefresh = () => {
    if (listRefreshTimeoutRef.current !== null) {
      return
    }

    listRefreshTimeoutRef.current = window.setTimeout(() => {
      listRefreshTimeoutRef.current = null
      setIncidentListRefreshKey((current) => current + 1)
    }, 250)
  }

  const scheduleIncidentDetailRefresh = () => {
    if (detailRefreshTimeoutRef.current !== null) {
      return
    }

    detailRefreshTimeoutRef.current = window.setTimeout(() => {
      detailRefreshTimeoutRef.current = null
      setIncidentDetailRefreshKey((current) => current + 1)
    }, 250)
  }

  useIncidentEventStream({
    enabled: isAuthenticated,
    onIncidentEvent: async (event) => {
      const incidentId = event.data?.incident_id || ''
      if (
        event.type === 'incident.created' ||
        event.type === 'incident.updated' ||
        event.type === 'incidents.seeded' ||
        event.type === 'incidents.cleared'
      ) {
        scheduleListRefresh()
      }

      if (
        route.view === 'incidents' &&
        route.incidentId &&
        (incidentId === route.incidentId ||
          event.type === 'incidents.seeded' ||
          event.type === 'incidents.cleared')
      ) {
        scheduleIncidentDetailRefresh()
      }
    },
    onResetRequired: async () => {
      scheduleListRefresh()
      if (route.view === 'incidents' && route.incidentId) {
        scheduleIncidentDetailRefresh()
      }
    },
  })

  const handleNavigate = (target) => {
    const pathname = target === 'settings' ? SETTINGS_PATH : target
    navigateTo(pathname)
    setRoute(getRouteFromPath(pathname))
  }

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
    <IncidentDashboard
      route={route}
      onNavigate={handleNavigate}
      incidentListRefreshKey={incidentListRefreshKey}
      incidentDetailRefreshKey={incidentDetailRefreshKey}
    />
  )
}

export default App
