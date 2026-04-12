import { beforeEach, describe, expect, it, vi } from 'vitest'

const fetchAuthSession = vi.fn()

vi.mock('aws-amplify/auth', () => ({
  fetchAuthSession,
}))

vi.mock('../config/runtimeConfig', () => ({
  API_BASE_URL: 'https://api.example.test',
}))

describe('apiService', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    globalThis.fetch = vi.fn()
  })

  it('adds auth headers and query params when fetching incidents', async () => {
    fetchAuthSession.mockResolvedValue({
      tokens: {
        idToken: {
          toString: () => 'id-token-123',
        },
        accessToken: {
          toString: () => 'access-token-123',
        },
      },
    })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn().mockResolvedValue({ items: [], next_token: 'next-page' }),
    })

    const { default: apiService } = await import('./api')
    const response = await apiService.getAlerts({
      limit: 25,
      status: 'resolved',
      next_token: 'cursor-1',
    })

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/incidents?limit=25&status=resolved&next_token=cursor-1',
      {
        headers: {
          Authorization: 'Bearer id-token-123',
        },
      }
    )
    expect(response).toEqual({ items: [], next_token: 'next-page' })
  })

  it('omits the auth header when there is no session', async () => {
    fetchAuthSession.mockRejectedValue(new Error('No session'))
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn().mockResolvedValue({ items: [] }),
    })

    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {})
    const { default: apiService } = await import('./api')

    await apiService.getIncidentById('inc-1')

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/incidents/inc-1',
      { headers: {} }
    )

    warnSpy.mockRestore()
  })

  it('formats detail messages for profile update failures', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: false,
      status: 400,
      statusText: 'Bad Request',
      json: vi.fn().mockResolvedValue({
        detail: [{ msg: 'Phone number is invalid' }],
      }),
    })

    const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const { default: apiService } = await import('./api')

    await expect(
      apiService.updateMyProfile({ phone_number: 'bad' })
    ).rejects.toThrow('API Error: 400 Phone number is invalid')

    errorSpy.mockRestore()
  })

  it('posts to the seed incidents endpoint', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn().mockResolvedValue({ created_count: 5, incident_ids: [] }),
    })

    const { default: apiService } = await import('./api')
    await apiService.seedIncidents()

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/seed/incidents',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
      }
    )
  })

  it('deletes seeded incidents through the seed endpoint', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn().mockResolvedValue({
        deleted_incidents: 5,
        deleted_steps: 10,
        deleted_attempts: 7,
      }),
    })

    const { default: apiService } = await import('./api')
    await apiService.clearIncidents()

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/seed/incidents',
      {
        method: 'DELETE',
        headers: {
          'Content-Type': 'application/json',
        },
      }
    )
  })

  it('fetches teams with a search filter', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn().mockResolvedValue({ items: [] }),
    })

    const { default: apiService } = await import('./api')
    await apiService.getTeams('payments')

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/teams?search=payments',
      {
        headers: {},
      }
    )
  })

  it('posts to the join team endpoint', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn().mockResolvedValue({ team_id: 'team-1' }),
    })

    const { default: apiService } = await import('./api')
    await apiService.joinTeam('team-1')

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/teams/team-1/join',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
      }
    )
  })

  it('deletes a team through the team endpoint', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn(),
    })

    const { default: apiService } = await import('./api')
    await apiService.deleteTeam('team-1')

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/teams/team-1',
      {
        method: 'DELETE',
        headers: {},
      }
    )
  })

  it('posts to the leave team endpoint', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn(),
    })

    const { default: apiService } = await import('./api')
    await apiService.leaveTeam('team-1')

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/teams/team-1/leave',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
      }
    )
  })

  it('updates the team on-call assignment', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn().mockResolvedValue({ team_id: 'team-1' }),
    })

    const { default: apiService } = await import('./api')
    await apiService.updateTeamOnCall('team-1', { user_id: 'user-2' })

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/teams/team-1/on-call',
      {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ user_id: 'user-2' }),
      }
    )
  })

  it('updates the team notification settings', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn().mockResolvedValue({ team_id: 'team-1' }),
    })

    const { default: apiService } = await import('./api')
    await apiService.updateTeamNotifications('team-1', {
      slack_channel_id: 'C1234567890',
    })

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/teams/team-1/notifications',
      {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ slack_channel_id: 'C1234567890' }),
      }
    )
  })

  it('fetches team alert ownership', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn().mockResolvedValue({
        team_id: 'team-1',
        owned_alerts: [],
        missing_alerts: [],
      }),
    })

    const { default: apiService } = await import('./api')
    await apiService.getTeamAlerts('team-1')

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/teams/team-1/alerts',
      {
        headers: {},
      }
    )
  })

  it('posts to the alert catalog sync endpoint', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn().mockResolvedValue({
        synced_at: '2026-04-07T10:00:00Z',
      }),
    })

    const { default: apiService } = await import('./api')
    await apiService.syncAlertCatalog()

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/alerts/catalog/sync',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
      }
    )
  })

  it('claims alert ownership for a team', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn().mockResolvedValue({
        team_id: 'team-1',
        owned_alerts: [],
        missing_alerts: [],
      }),
    })

    const { default: apiService } = await import('./api')
    await apiService.claimTeamAlert('team-1', 'folder/group:rule-1')

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/teams/team-1/alerts/folder%2Fgroup%3Arule-1',
      {
        method: 'PUT',
        headers: {},
      }
    )
  })

  it('removes alert ownership for a team', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi.fn().mockResolvedValue({
        team_id: 'team-1',
        owned_alerts: [],
        missing_alerts: [],
      }),
    })

    const { default: apiService } = await import('./api')
    await apiService.unclaimTeamAlert('team-1', 'rule-1')

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/teams/team-1/alerts/rule-1',
      {
        method: 'DELETE',
        headers: {},
      }
    )
  })

  it('streams incident events with auth and last-event-id headers', async () => {
    fetchAuthSession.mockResolvedValue({
      tokens: {
        idToken: {
          toString: () => 'id-token-123',
        },
      },
    })
    const reader = {
      read: vi
        .fn()
        .mockResolvedValueOnce({
          done: false,
          value: new TextEncoder().encode(
            'id: 1744400000000-0\nevent: incident.updated\ndata: {"incident_id":"inc-123"}\n\n'
          ),
        })
        .mockResolvedValueOnce({ done: true, value: undefined }),
      releaseLock: vi.fn(),
    }
    globalThis.fetch.mockResolvedValue({
      ok: true,
      body: {
        getReader: vi.fn().mockReturnValue(reader),
      },
    })

    const { default: apiService } = await import('./api')
    const onEvent = vi.fn()

    await apiService.streamIncidentEvents({
      lastEventId: '1744399999999-0',
      onEvent,
    })

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/incidents/events',
      {
        method: 'GET',
        headers: {
          Accept: 'text/event-stream',
          Authorization: 'Bearer id-token-123',
          'Last-Event-ID': '1744399999999-0',
        },
        signal: undefined,
      }
    )
    expect(onEvent).toHaveBeenCalledWith({
      type: 'incident.updated',
      id: '1744400000000-0',
      data: { incident_id: 'inc-123' },
    })
    expect(reader.releaseLock).toHaveBeenCalledOnce()
  })
})
