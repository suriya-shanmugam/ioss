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
      const accessToken = session.tokens?.accessToken?.toString()

      if (accessToken) {
        headers.Authorization = `Bearer ${accessToken}`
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

  async approveRemediation(incidentId, planStepId) {
    try {
      const headers = await this.createHeaders({
        'Content-Type': 'application/json',
      })
      const response = await fetch(
        `${API_BASE_URL}/incidents/${incidentId}/remediation/approve`,
        {
          method: 'POST',
          headers,
          body: JSON.stringify({ plan_step_id: planStepId }),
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
      console.error('Error approving remediation:', error)
      throw error
    }
  }

  async rejectRemediation(incidentId, planStepId, reason) {
    try {
      const headers = await this.createHeaders({
        'Content-Type': 'application/json',
      })
      const response = await fetch(
        `${API_BASE_URL}/incidents/${incidentId}/remediation/reject`,
        {
          method: 'POST',
          headers,
          body: JSON.stringify({ plan_step_id: planStepId, reason }),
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
      console.error('Error rejecting remediation:', error)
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
}

export default new ApiService()
