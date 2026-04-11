import { fetchAuthSession } from 'aws-amplify/auth'
import { API_BASE_URL } from '../config/runtimeConfig'

const formatApiErrorDetail = (detail) => {
  if (!detail) {
    return null
  }

  if (typeof detail === 'string') {
    return detail
  }

  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (typeof item === 'string') {
          return item
        }
        if (item?.msg) {
          return item.msg
        }
        return null
      })
      .filter(Boolean)

    return messages.length > 0 ? messages.join('; ') : null
  }

  if (typeof detail === 'object' && detail.msg) {
    return detail.msg
  }

  return null
}

class ApiService {
  async createHeaders(extraHeaders = {}) {
    const headers = { ...extraHeaders }

    try {
      const session = await fetchAuthSession()
      const idToken = session.tokens?.idToken?.toString()
      const accessToken = session.tokens?.accessToken?.toString()
      const bearerToken = idToken || accessToken

      if (bearerToken) {
        headers.Authorization = `Bearer ${bearerToken}`
      }
    } catch (error) {
      console.warn('No authenticated session available for API request.', error)
    }

    return headers
  }

  /**
   * Fetch all incidents with optional filters
   * @param {Object} params - Query parameters
   * @param {number} params.limit - Number of items to fetch
   * @param {string} params.status - Filter by status (optional)
   * @param {string} params.next_token - Pagination token (optional)
   * @returns {Promise<Object>} Response with items and next_token
   */
  async getAlerts(params = {}) {
    const { limit = 10, status, next_token } = params

    const queryParams = new URLSearchParams()
    queryParams.append('limit', limit)

    if (status && status !== 'all') {
      queryParams.append('status', status)
    }

    if (next_token) {
      queryParams.append('next_token', next_token)
    }

    try {
      const headers = await this.createHeaders()
      const response = await fetch(
        `${API_BASE_URL}/incidents?${queryParams.toString()}`,
        { headers }
      )

      if (!response.ok) {
        throw new Error(`API Error: ${response.status} ${response.statusText}`)
      }

      const data = await response.json()
      return data
    } catch (error) {
      console.error('Error fetching alerts:', error)
      throw error
    }
  }

  /**
   * Fetch a single incident by ID
   * @param {string} incidentId - The incident ID
   * @returns {Promise<Object>} Incident details
   */
  async getIncidentById(incidentId) {
    try {
      const headers = await this.createHeaders()
      const response = await fetch(`${API_BASE_URL}/incidents/${incidentId}`, {
        headers,
      })

      if (!response.ok) {
        throw new Error(`API Error: ${response.status} ${response.statusText}`)
      }

      const data = await response.json()
      return data
    } catch (error) {
      console.error('Error fetching incident:', error)
      throw error
    }
  }

  async createAlert(payload) {
    try {
      const headers = await this.createHeaders({
        'Content-Type': 'application/json',
      })
      const response = await fetch(`${API_BASE_URL}/alerts`, {
        method: 'POST',
        headers,
        body: JSON.stringify(payload),
      })

      if (!response.ok) {
        throw new Error(`API Error: ${response.status} ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error creating alert:', error)
      throw error
    }
  }

  async seedIncidents() {
    try {
      const headers = await this.createHeaders({
        'Content-Type': 'application/json',
      })
      const response = await fetch(`${API_BASE_URL}/seed/incidents`, {
        method: 'POST',
        headers,
      })

      if (!response.ok) {
        const errorBody = await response.json().catch(() => null)
        const detail = formatApiErrorDetail(errorBody?.detail)
        throw new Error(
          detail
            ? `API Error: ${response.status} ${detail}`
            : `API Error: ${response.status} ${response.statusText}`
        )
      }

      return await response.json()
    } catch (error) {
      console.error('Error seeding incidents:', error)
      throw error
    }
  }

  async clearIncidents() {
    try {
      const headers = await this.createHeaders({
        'Content-Type': 'application/json',
      })
      const response = await fetch(`${API_BASE_URL}/seed/incidents`, {
        method: 'DELETE',
        headers,
      })

      if (!response.ok) {
        const errorBody = await response.json().catch(() => null)
        const detail = formatApiErrorDetail(errorBody?.detail)
        throw new Error(
          detail
            ? `API Error: ${response.status} ${detail}`
            : `API Error: ${response.status} ${response.statusText}`
        )
      }

      return await response.json()
    } catch (error) {
      console.error('Error clearing incidents:', error)
      throw error
    }
  }

  async getMyProfile() {
    try {
      const headers = await this.createHeaders()
      const response = await fetch(`${API_BASE_URL}/users/me`, { headers })

      if (!response.ok) {
        throw new Error(`API Error: ${response.status} ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error fetching profile:', error)
      throw error
    }
  }

  async updateMyProfile(payload) {
    try {
      const headers = await this.createHeaders({
        'Content-Type': 'application/json',
      })
      const response = await fetch(`${API_BASE_URL}/users/me`, {
        method: 'PUT',
        headers,
        body: JSON.stringify(payload),
      })

      if (!response.ok) {
        const errorBody = await response.json().catch(() => null)
        const detail = formatApiErrorDetail(errorBody?.detail)
        throw new Error(
          detail
            ? `API Error: ${response.status} ${detail}`
            : `API Error: ${response.status} ${response.statusText}`
        )
      }

      return await response.json()
    } catch (error) {
      console.error('Error updating profile:', error)
      throw error
    }
  }

  async getTeams(search = '') {
    try {
      const headers = await this.createHeaders()
      const queryParams = new URLSearchParams()
      if (search.trim()) {
        queryParams.append('search', search.trim())
      }
      const url = queryParams.toString()
        ? `${API_BASE_URL}/teams?${queryParams.toString()}`
        : `${API_BASE_URL}/teams`
      const response = await fetch(url, { headers })

      if (!response.ok) {
        throw new Error(`API Error: ${response.status} ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error fetching teams:', error)
      throw error
    }
  }

  async createTeam(payload) {
    try {
      const headers = await this.createHeaders({
        'Content-Type': 'application/json',
      })
      const response = await fetch(`${API_BASE_URL}/teams`, {
        method: 'POST',
        headers,
        body: JSON.stringify(payload),
      })

      if (!response.ok) {
        const errorBody = await response.json().catch(() => null)
        const detail = formatApiErrorDetail(errorBody?.detail)
        throw new Error(
          detail
            ? `API Error: ${response.status} ${detail}`
            : `API Error: ${response.status} ${response.statusText}`
        )
      }

      return await response.json()
    } catch (error) {
      console.error('Error creating team:', error)
      throw error
    }
  }

  async getTeamById(teamId) {
    try {
      const headers = await this.createHeaders()
      const response = await fetch(`${API_BASE_URL}/teams/${teamId}`, {
        headers,
      })

      if (!response.ok) {
        throw new Error(`API Error: ${response.status} ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error fetching team:', error)
      throw error
    }
  }

  async joinTeam(teamId) {
    try {
      const headers = await this.createHeaders({
        'Content-Type': 'application/json',
      })
      const response = await fetch(`${API_BASE_URL}/teams/${teamId}/join`, {
        method: 'POST',
        headers,
      })

      if (!response.ok) {
        const errorBody = await response.json().catch(() => null)
        const detail = formatApiErrorDetail(errorBody?.detail)
        throw new Error(
          detail
            ? `API Error: ${response.status} ${detail}`
            : `API Error: ${response.status} ${response.statusText}`
        )
      }

      return await response.json()
    } catch (error) {
      console.error('Error joining team:', error)
      throw error
    }
  }

  async deleteTeam(teamId) {
    try {
      const headers = await this.createHeaders()
      const response = await fetch(`${API_BASE_URL}/teams/${teamId}`, {
        method: 'DELETE',
        headers,
      })

      if (!response.ok) {
        const errorBody = await response.json().catch(() => null)
        const detail = formatApiErrorDetail(errorBody?.detail)
        throw new Error(
          detail
            ? `API Error: ${response.status} ${detail}`
            : `API Error: ${response.status} ${response.statusText}`
        )
      }
    } catch (error) {
      console.error('Error deleting team:', error)
      throw error
    }
  }

  async leaveTeam(teamId) {
    try {
      const headers = await this.createHeaders({
        'Content-Type': 'application/json',
      })
      const response = await fetch(`${API_BASE_URL}/teams/${teamId}/leave`, {
        method: 'POST',
        headers,
      })

      if (!response.ok) {
        const errorBody = await response.json().catch(() => null)
        const detail = formatApiErrorDetail(errorBody?.detail)
        throw new Error(
          detail
            ? `API Error: ${response.status} ${detail}`
            : `API Error: ${response.status} ${response.statusText}`
        )
      }
    } catch (error) {
      console.error('Error leaving team:', error)
      throw error
    }
  }

  async updateTeamOnCall(teamId, payload) {
    try {
      const headers = await this.createHeaders({
        'Content-Type': 'application/json',
      })
      const response = await fetch(`${API_BASE_URL}/teams/${teamId}/on-call`, {
        method: 'PUT',
        headers,
        body: JSON.stringify(payload),
      })

      if (!response.ok) {
        const errorBody = await response.json().catch(() => null)
        const detail = formatApiErrorDetail(errorBody?.detail)
        throw new Error(
          detail
            ? `API Error: ${response.status} ${detail}`
            : `API Error: ${response.status} ${response.statusText}`
        )
      }

      return await response.json()
    } catch (error) {
      console.error('Error updating team on-call:', error)
      throw error
    }
  }

  async updateTeamNotifications(teamId, payload) {
    try {
      const headers = await this.createHeaders({
        'Content-Type': 'application/json',
      })
      const response = await fetch(
        `${API_BASE_URL}/teams/${teamId}/notifications`,
        {
          method: 'PUT',
          headers,
          body: JSON.stringify(payload),
        }
      )

      if (!response.ok) {
        const errorBody = await response.json().catch(() => null)
        const detail = formatApiErrorDetail(errorBody?.detail)
        throw new Error(
          detail
            ? `API Error: ${response.status} ${detail}`
            : `API Error: ${response.status} ${response.statusText}`
        )
      }

      return await response.json()
    } catch (error) {
      console.error('Error updating team notifications:', error)
      throw error
    }
  }

  async getTeamAlerts(teamId) {
    try {
      const headers = await this.createHeaders()
      const response = await fetch(`${API_BASE_URL}/teams/${teamId}/alerts`, {
        headers,
      })

      if (!response.ok) {
        throw new Error(`API Error: ${response.status} ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error fetching team alerts:', error)
      throw error
    }
  }

  async getUnownedAlerts() {
    try {
      const headers = await this.createHeaders()
      const response = await fetch(`${API_BASE_URL}/alerts/unowned`, {
        headers,
      })

      if (!response.ok) {
        throw new Error(`API Error: ${response.status} ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error fetching unowned alerts:', error)
      throw error
    }
  }

  async syncAlertCatalog() {
    try {
      const headers = await this.createHeaders({
        'Content-Type': 'application/json',
      })
      const response = await fetch(`${API_BASE_URL}/alerts/catalog/sync`, {
        method: 'POST',
        headers,
      })

      if (!response.ok) {
        const errorBody = await response.json().catch(() => null)
        const detail = formatApiErrorDetail(errorBody?.detail)
        throw new Error(
          detail
            ? `API Error: ${response.status} ${detail}`
            : `API Error: ${response.status} ${response.statusText}`
        )
      }

      return await response.json()
    } catch (error) {
      console.error('Error syncing alert catalog:', error)
      throw error
    }
  }

  async claimTeamAlert(teamId, alertKey) {
    try {
      const headers = await this.createHeaders()
      const encodedAlertKey = encodeURIComponent(alertKey)
      const response = await fetch(
        `${API_BASE_URL}/teams/${teamId}/alerts/${encodedAlertKey}`,
        {
          method: 'PUT',
          headers,
        }
      )

      if (!response.ok) {
        const errorBody = await response.json().catch(() => null)
        const detail = formatApiErrorDetail(errorBody?.detail)
        throw new Error(
          detail
            ? `API Error: ${response.status} ${detail}`
            : `API Error: ${response.status} ${response.statusText}`
        )
      }

      return await response.json()
    } catch (error) {
      console.error('Error claiming team alert:', error)
      throw error
    }
  }

  async unclaimTeamAlert(teamId, alertKey) {
    try {
      const headers = await this.createHeaders()
      const encodedAlertKey = encodeURIComponent(alertKey)
      const response = await fetch(
        `${API_BASE_URL}/teams/${teamId}/alerts/${encodedAlertKey}`,
        {
          method: 'DELETE',
          headers,
        }
      )

      if (!response.ok) {
        const errorBody = await response.json().catch(() => null)
        const detail = formatApiErrorDetail(errorBody?.detail)
        throw new Error(
          detail
            ? `API Error: ${response.status} ${detail}`
            : `API Error: ${response.status} ${response.statusText}`
        )
      }

      return await response.json()
    } catch (error) {
      console.error('Error removing team alert ownership:', error)
      throw error
    }
  }
}

export default new ApiService()
