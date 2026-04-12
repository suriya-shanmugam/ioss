import { act, renderHook, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiService from '../services/api'
import { useIncidentDetail, useIncidents } from './useIncidents'

vi.mock('../services/api', () => ({
  default: {
    getAlerts: vi.fn(),
    getIncidentById: vi.fn(),
  },
}))

describe('useIncidents', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('loads incidents for the current filter', async () => {
    apiService.getAlerts.mockResolvedValue({
      items: [{ incident_id: 'inc-1', status: 'resolved' }],
      next_token: 'next-page',
    })

    const { result } = renderHook(() => useIncidents('resolved', 5))

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(apiService.getAlerts).toHaveBeenCalledWith({
      limit: 5,
      status: 'resolved',
    })
    expect(result.current.incidents).toEqual([
      { incident_id: 'inc-1', status: 'resolved' },
    ])
    expect(result.current.hasMore).toBe(true)
  })

  it('loads more incidents when pagination is available', async () => {
    apiService.getAlerts
      .mockResolvedValueOnce({
        items: [
          {
            incident_id: 'inc-1',
            status: 'resolved',
            updated_at: '2026-04-03T10:00:00Z',
          },
        ],
        next_token: 'next-page',
      })
      .mockResolvedValueOnce({
        items: [
          {
            incident_id: 'inc-2',
            status: 'resolved',
            updated_at: '2026-04-03T11:00:00Z',
          },
        ],
        next_token: null,
      })

    const { result } = renderHook(() => useIncidents('resolved'))

    await waitFor(() => {
      expect(result.current.hasMore).toBe(true)
    })

    await act(async () => {
      result.current.loadMore()
    })

    await waitFor(() => {
      expect(result.current.incidents).toHaveLength(2)
    })

    expect(result.current.incidents).toEqual([
      {
        incident_id: 'inc-2',
        status: 'resolved',
        updated_at: '2026-04-03T11:00:00Z',
      },
      {
        incident_id: 'inc-1',
        status: 'resolved',
        updated_at: '2026-04-03T10:00:00Z',
      },
    ])
    expect(apiService.getAlerts).toHaveBeenLastCalledWith({
      limit: 10,
      status: 'resolved',
      next_token: 'next-page',
    })
    expect(apiService.getAlerts).toHaveBeenCalledTimes(2)
  })

  it('sorts incidents by most recent update time', async () => {
    apiService.getAlerts.mockResolvedValue({
      items: [
        {
          incident_id: 'inc-older',
          status: 'resolved',
          updated_at: '2026-04-03T09:00:00Z',
        },
        {
          incident_id: 'inc-newer',
          status: 'resolved',
          updated_at: '2026-04-03T12:00:00Z',
        },
      ],
      next_token: null,
    })

    const { result } = renderHook(() => useIncidents('resolved'))

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(
      result.current.incidents.map((incident) => incident.incident_id)
    ).toEqual(['inc-newer', 'inc-older'])
  })

  it('exposes fetch failures as hook state', async () => {
    const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    apiService.getAlerts.mockRejectedValue(new Error('Request failed'))

    const { result } = renderHook(() => useIncidents())

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(result.current.error).toBe('Request failed')
    expect(result.current.incidents).toEqual([])

    errorSpy.mockRestore()
  })

  it('refetches incidents when the refresh key changes', async () => {
    apiService.getAlerts
      .mockResolvedValueOnce({
        items: [{ incident_id: 'inc-1', status: 'resolved' }],
        next_token: null,
      })
      .mockResolvedValueOnce({
        items: [{ incident_id: 'inc-2', status: 'resolved' }],
        next_token: null,
      })

    const { result, rerender } = renderHook(
      ({ refreshKey }) => useIncidents('resolved', 10, refreshKey),
      {
        initialProps: { refreshKey: 0 },
      }
    )

    await waitFor(() => {
      expect(result.current.incidents[0].incident_id).toBe('inc-1')
    })

    rerender({ refreshKey: 1 })

    await waitFor(() => {
      expect(result.current.incidents[0].incident_id).toBe('inc-2')
    })

    expect(apiService.getAlerts).toHaveBeenCalledTimes(2)
  })
})

describe('useIncidentDetail', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('returns null and stops loading when no incident id is provided', async () => {
    const { result } = renderHook(() => useIncidentDetail(null))

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(apiService.getIncidentById).not.toHaveBeenCalled()
    expect(result.current.incident).toBe(null)
  })

  it('loads a specific incident', async () => {
    apiService.getIncidentById.mockResolvedValue({
      incident_id: 'inc-42',
      status: 'resolved',
    })

    const { result } = renderHook(() => useIncidentDetail('inc-42'))

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(apiService.getIncidentById).toHaveBeenCalledWith('inc-42')
    expect(result.current.incident).toEqual({
      incident_id: 'inc-42',
      status: 'resolved',
    })
  })

  it('exposes a refetch function for incident detail', async () => {
    apiService.getIncidentById
      .mockResolvedValueOnce({
        incident_id: 'inc-42',
        status: 'executing',
      })
      .mockResolvedValueOnce({
        incident_id: 'inc-42',
        status: 'executing',
      })

    const { result } = renderHook(() => useIncidentDetail('inc-42'))

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    await act(async () => {
      await result.current.refetch()
    })

    expect(apiService.getIncidentById).toHaveBeenCalledTimes(2)
    expect(result.current.incident).toEqual({
      incident_id: 'inc-42',
      status: 'executing',
    })
  })

  it('refetches incident detail when the refresh key changes', async () => {
    apiService.getIncidentById
      .mockResolvedValueOnce({
        incident_id: 'inc-42',
        status: 'executing',
      })
      .mockResolvedValueOnce({
        incident_id: 'inc-42',
        status: 'resolved',
      })

    const { result, rerender } = renderHook(
      ({ refreshKey }) => useIncidentDetail('inc-42', refreshKey),
      {
        initialProps: { refreshKey: 0 },
      }
    )

    await waitFor(() => {
      expect(result.current.incident.status).toBe('executing')
    })

    rerender({ refreshKey: 1 })

    await waitFor(() => {
      expect(result.current.incident.status).toBe('resolved')
    })

    expect(apiService.getIncidentById).toHaveBeenCalledTimes(2)
  })
})
