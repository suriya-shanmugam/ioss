import { useCallback, useEffect, useState } from 'react'
import apiService from '../services/api'

export const useTeams = (search = '') => {
  const [teams, setTeams] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [creating, setCreating] = useState(false)
  const [actionMessage, setActionMessage] = useState('')

  const fetchTeams = useCallback(async () => {
    try {
      setLoading(true)
      setError(null)
      const data = await apiService.getTeams(search)
      setTeams(data.items || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [search])

  const createTeam = useCallback(
    async (payload) => {
      try {
        setCreating(true)
        setError(null)
        setActionMessage('')
        const team = await apiService.createTeam(payload)
        await fetchTeams()
        setActionMessage(`Created ${team.name}.`)
        return team
      } catch (err) {
        setError(err.message)
        throw err
      } finally {
        setCreating(false)
      }
    },
    [fetchTeams]
  )

  const updateTeamInList = useCallback((updatedTeam) => {
    if (!updatedTeam?.team_id) {
      return
    }

    setTeams((currentTeams) =>
      currentTeams.map((team) =>
        team.team_id === updatedTeam.team_id
          ? {
              ...team,
              name: updatedTeam.name ?? team.name,
              slug: updatedTeam.slug ?? team.slug,
              description: updatedTeam.description ?? team.description,
              member_count: updatedTeam.member_count ?? team.member_count,
              is_member: updatedTeam.is_member ?? team.is_member,
              membership_role:
                updatedTeam.membership_role ?? team.membership_role,
              membership_state:
                updatedTeam.membership_state ?? team.membership_state,
            }
          : team
      )
    )
  }, [])

  const removeTeamFromList = useCallback((teamId) => {
    if (!teamId) {
      return
    }

    setTeams((currentTeams) =>
      currentTeams.filter((team) => team.team_id !== teamId)
    )
  }, [])

  useEffect(() => {
    fetchTeams()
  }, [fetchTeams])

  return {
    teams,
    loading,
    error,
    creating,
    actionMessage,
    createTeam,
    removeTeamFromList,
    updateTeamInList,
    reloadTeams: fetchTeams,
  }
}

export const useTeamDetail = (teamId) => {
  const [team, setTeam] = useState(null)
  const [teamAlerts, setTeamAlerts] = useState({
    team_id: teamId,
    owned_alerts: [],
    missing_alerts: [],
  })
  const [unownedAlerts, setUnownedAlerts] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [joining, setJoining] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const [savingOnCall, setSavingOnCall] = useState(false)
  const [savingNotifications, setSavingNotifications] = useState(false)
  const [loadingAlerts, setLoadingAlerts] = useState(true)
  const [syncingAlerts, setSyncingAlerts] = useState(false)
  const [claimingAlertKey, setClaimingAlertKey] = useState('')
  const [unclaimingAlertKey, setUnclaimingAlertKey] = useState('')

  const fetchTeam = useCallback(async () => {
    if (!teamId) {
      setTeam(null)
      setLoading(false)
      return
    }

    try {
      setLoading(true)
      setError(null)
      const data = await apiService.getTeamById(teamId)
      setTeam(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [teamId])

  const fetchAlertOwnership = useCallback(async () => {
    if (!teamId) {
      setTeamAlerts({ team_id: teamId, owned_alerts: [], missing_alerts: [] })
      setUnownedAlerts([])
      setLoadingAlerts(false)
      return
    }

    try {
      setLoadingAlerts(true)
      setError(null)
      const [teamAlertResponse, unownedResponse] = await Promise.all([
        apiService.getTeamAlerts(teamId),
        apiService.getUnownedAlerts(),
      ])
      setTeamAlerts(teamAlertResponse)
      setUnownedAlerts(unownedResponse.items || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoadingAlerts(false)
    }
  }, [teamId])

  const joinTeam = useCallback(async () => {
    if (!teamId) {
      return null
    }

    try {
      setJoining(true)
      setError(null)
      const data = await apiService.joinTeam(teamId)
      setTeam(data)
      return data
    } catch (err) {
      setError(err.message)
      throw err
    } finally {
      setJoining(false)
    }
  }, [teamId])

  const deleteTeam = useCallback(async () => {
    if (!teamId) {
      return
    }

    try {
      setDeleting(true)
      setError(null)
      await apiService.deleteTeam(teamId)
    } catch (err) {
      setError(err.message)
      throw err
    } finally {
      setDeleting(false)
    }
  }, [teamId])

  const leaveTeam = useCallback(async () => {
    if (!teamId) {
      return
    }

    try {
      setLeaving(true)
      setError(null)
      await apiService.leaveTeam(teamId)
    } catch (err) {
      setError(err.message)
      throw err
    } finally {
      setLeaving(false)
    }
  }, [teamId])

  const updateOnCall = useCallback(
    async (userId) => {
      if (!teamId) {
        return null
      }

      try {
        setSavingOnCall(true)
        setError(null)
        const data = await apiService.updateTeamOnCall(teamId, {
          user_id: userId,
        })
        setTeam(data)
        return data
      } catch (err) {
        setError(err.message)
        throw err
      } finally {
        setSavingOnCall(false)
      }
    },
    [teamId]
  )

  const updateNotifications = useCallback(
    async (payload) => {
      if (!teamId) {
        return null
      }

      try {
        setSavingNotifications(true)
        setError(null)
        const data = await apiService.updateTeamNotifications(teamId, payload)
        setTeam(data)
        return data
      } catch (err) {
        setError(err.message)
        throw err
      } finally {
        setSavingNotifications(false)
      }
    },
    [teamId]
  )

  const syncAlertCatalog = useCallback(async () => {
    try {
      setSyncingAlerts(true)
      setError(null)
      await apiService.syncAlertCatalog()
      await fetchAlertOwnership()
    } catch (err) {
      setError(err.message)
      throw err
    } finally {
      setSyncingAlerts(false)
    }
  }, [fetchAlertOwnership])

  const claimAlert = useCallback(
    async (alertKey) => {
      if (!teamId) {
        return null
      }

      try {
        setClaimingAlertKey(alertKey)
        setError(null)
        const data = await apiService.claimTeamAlert(teamId, alertKey)
        setTeamAlerts(data)
        const unownedResponse = await apiService.getUnownedAlerts()
        setUnownedAlerts(unownedResponse.items || [])
        return data
      } catch (err) {
        setError(err.message)
        throw err
      } finally {
        setClaimingAlertKey('')
      }
    },
    [teamId]
  )

  const unclaimAlert = useCallback(
    async (alertKey) => {
      if (!teamId) {
        return null
      }

      try {
        setUnclaimingAlertKey(alertKey)
        setError(null)
        const data = await apiService.unclaimTeamAlert(teamId, alertKey)
        setTeamAlerts(data)
        const unownedResponse = await apiService.getUnownedAlerts()
        setUnownedAlerts(unownedResponse.items || [])
        return data
      } catch (err) {
        setError(err.message)
        throw err
      } finally {
        setUnclaimingAlertKey('')
      }
    },
    [teamId]
  )

  useEffect(() => {
    fetchTeam()
  }, [fetchTeam])

  useEffect(() => {
    fetchAlertOwnership()
  }, [fetchAlertOwnership])

  const refetch = useCallback(async () => {
    await Promise.all([fetchTeam(), fetchAlertOwnership()])
  }, [fetchAlertOwnership, fetchTeam])

  return {
    team,
    teamAlerts,
    unownedAlerts,
    loading,
    loadingAlerts,
    error,
    joining,
    deleting,
    leaving,
    savingOnCall,
    savingNotifications,
    syncingAlerts,
    claimingAlertKey,
    unclaimingAlertKey,
    deleteTeam,
    joinTeam,
    leaveTeam,
    updateOnCall,
    updateNotifications,
    syncAlertCatalog,
    claimAlert,
    unclaimAlert,
    refetch,
    setTeam,
  }
}
