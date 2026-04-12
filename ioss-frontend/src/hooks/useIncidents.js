import { useState, useEffect, useCallback } from 'react'
import apiService from '../services/api'

const sortIncidentsByMostRecent = (items) =>
  [...items].sort((left, right) => {
    const leftTimestamp = Date.parse(left.updated_at || left.created_at || 0)
    const rightTimestamp = Date.parse(right.updated_at || right.created_at || 0)

    return rightTimestamp - leftTimestamp
  })

export const useIncidents = (
  statusFilter = 'all',
  limit = 10,
  refreshKey = 0
) => {
  const [incidents, setIncidents] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [nextToken, setNextToken] = useState(null)

  const fetchIncidents = useCallback(
    async ({ isLoadMore = false, token = null } = {}) => {
      try {
        setLoading(true)
        setError(null)

        const params = {
          limit,
          status: statusFilter,
          ...(isLoadMore && token ? { next_token: token } : {}),
        }

        const data = await apiService.getAlerts(params)

        if (isLoadMore) {
          setIncidents((prev) =>
            sortIncidentsByMostRecent([...prev, ...data.items])
          )
        } else {
          setIncidents(sortIncidentsByMostRecent(data.items))
        }

        setNextToken(data.next_token)
      } catch (err) {
        setError(err.message)
        console.error('Failed to fetch incidents:', err)
      } finally {
        setLoading(false)
      }
    },
    [statusFilter, limit]
  )

  const loadMore = useCallback(() => {
    if (nextToken && !loading) {
      fetchIncidents({ isLoadMore: true, token: nextToken })
    }
  }, [nextToken, loading, fetchIncidents])

  const refetch = useCallback(() => {
    setNextToken(null)
    fetchIncidents()
  }, [fetchIncidents])

  useEffect(() => {
    fetchIncidents()
  }, [fetchIncidents, refreshKey])

  return {
    incidents,
    loading,
    error,
    hasMore: !!nextToken,
    loadMore,
    refetch,
  }
}

// This hook fetches detailed incident data
export const useIncidentDetail = (incidentId, refreshKey = 0) => {
  const [incident, setIncident] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const fetchIncident = useCallback(async () => {
    if (!incidentId) {
      setIncident(null)
      setLoading(false)
      return
    }

    try {
      setLoading(true)
      setError(null)
      const data = await apiService.getIncidentById(incidentId)
      setIncident(data)
    } catch (err) {
      setError(err.message)
      console.error('Failed to fetch incident details:', err)
    } finally {
      setLoading(false)
    }
  }, [incidentId])

  useEffect(() => {
    fetchIncident()
  }, [fetchIncident, refreshKey])

  return { incident, loading, error, refetch: fetchIncident, setIncident }
}
