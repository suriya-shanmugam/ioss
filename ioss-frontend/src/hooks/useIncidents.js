import { useState, useEffect, useCallback } from 'react'
import apiService from '../services/api'

export const useIncidents = (statusFilter = 'all', limit = 10) => {
  const [incidents, setIncidents] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [nextToken, setNextToken] = useState(null)

  const fetchIncidents = useCallback(
    async (isLoadMore = false) => {
      try {
        setLoading(true)
        setError(null)

        const params = {
          limit,
          status: statusFilter,
          ...(isLoadMore && nextToken ? { next_token: nextToken } : {}),
        }

        const data = await apiService.getAlerts(params)

        if (isLoadMore) {
          setIncidents((prev) => [...prev, ...data.items])
        } else {
          setIncidents(data.items)
        }

        setNextToken(data.next_token)
      } catch (err) {
        setError(err.message)
        console.error('Failed to fetch incidents:', err)
      } finally {
        setLoading(false)
      }
    },
    [statusFilter, limit, nextToken]
  )

  const loadMore = useCallback(() => {
    if (nextToken && !loading) {
      fetchIncidents(true)
    }
  }, [nextToken, loading, fetchIncidents])

  const refetch = useCallback(() => {
    setNextToken(null)
    fetchIncidents(false)
  }, [fetchIncidents])

  useEffect(() => {
    fetchIncidents(false)
  }, [statusFilter, limit])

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
export const useIncidentDetail = (incidentId) => {
  const [incident, setIncident] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    if (!incidentId) {
      setIncident(null)
      setLoading(false)
      return
    }

    const fetchIncident = async () => {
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
    }

    fetchIncident()
  }, [incidentId])

  return { incident, loading, error }
}
