import { act, renderHook, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiService from '../services/api'
import { useProfile } from './useProfile'

vi.mock('../services/api', () => ({
  default: {
    getMyProfile: vi.fn(),
    updateMyProfile: vi.fn(),
  },
}))

describe('useProfile', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('loads the profile on mount', async () => {
    apiService.getMyProfile.mockResolvedValue({
      email: 'dev@example.com',
      display_name: 'Dev User',
    })

    const { result } = renderHook(() => useProfile())

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(apiService.getMyProfile).toHaveBeenCalledTimes(1)
    expect(result.current.profile).toEqual({
      email: 'dev@example.com',
      display_name: 'Dev User',
    })
  })

  it('saves the profile and exposes the success message', async () => {
    apiService.getMyProfile.mockResolvedValue({
      email: 'dev@example.com',
      display_name: 'Dev User',
    })
    apiService.updateMyProfile.mockResolvedValue({
      email: 'dev@example.com',
      display_name: 'Updated User',
      sms_opt_in: true,
    })

    const { result } = renderHook(() => useProfile())

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    await act(async () => {
      await result.current.saveProfile({ sms_opt_in: true })
    })

    expect(apiService.updateMyProfile).toHaveBeenCalledWith({
      sms_opt_in: true,
    })
    expect(result.current.profile).toEqual({
      email: 'dev@example.com',
      display_name: 'Updated User',
      sms_opt_in: true,
    })
    expect(result.current.saveMessage).toBe('Profile settings saved.')
    expect(result.current.saving).toBe(false)
  })

  it('surfaces save failures and rethrows them', async () => {
    apiService.getMyProfile.mockResolvedValue({
      email: 'dev@example.com',
    })
    apiService.updateMyProfile.mockRejectedValue(new Error('Save failed'))

    const { result } = renderHook(() => useProfile())

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    let caughtError = null

    await act(async () => {
      try {
        await result.current.saveProfile({ sms_opt_in: true })
      } catch (error) {
        caughtError = error
      }
    })

    expect(caughtError).toBeInstanceOf(Error)
    expect(caughtError.message).toBe('Save failed')

    await waitFor(() => {
      expect(result.current.error).toBe('Save failed')
      expect(result.current.saving).toBe(false)
    })
  })
})
