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
        accessToken: {
          toString: () => 'token-123',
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
          Authorization: 'Bearer token-123',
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

  it('posts remediation approvals to the incidents API', async () => {
    fetchAuthSession.mockResolvedValue({ tokens: {} })
    globalThis.fetch.mockResolvedValue({
      ok: true,
      json: vi
        .fn()
        .mockResolvedValue({ incident_id: 'inc-1', status: 'executing' }),
    })

    const { default: apiService } = await import('./api')
    await apiService.approveRemediation('inc-1', 'step-plan')

    expect(globalThis.fetch).toHaveBeenCalledWith(
      'https://api.example.test/incidents/inc-1/remediation/approve',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ plan_step_id: 'step-plan' }),
      }
    )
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
})
