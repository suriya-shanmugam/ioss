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

  it('adds auth headers and query params when fetching alerts', async () => {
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
      'https://api.example.test/alerts?limit=25&status=resolved&next_token=cursor-1',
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
      'https://api.example.test/alerts/inc-1',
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
})
