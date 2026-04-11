import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import ProfileSettingsPage from './ProfileSettingsPage'

const mockUseAuth = vi.fn()
const mockUseProfile = vi.fn()

vi.mock('../../auth/useAuth', () => ({
  useAuth: () => mockUseAuth(),
}))

vi.mock('../../hooks/useProfile', () => ({
  useProfile: () => mockUseProfile(),
}))

describe('ProfileSettingsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockUseAuth.mockReturnValue({
      user: {
        username: 'devuser',
        name: 'Dev User',
        email: 'dev@example.com',
      },
    })
  })

  it('renders profile data and submits updated settings', async () => {
    const saveProfile = vi.fn().mockResolvedValue({})

    mockUseProfile.mockReturnValue({
      error: null,
      loading: false,
      profile: {
        display_name: 'Dev User',
        email: 'dev@example.com',
        phone_number: '+15551234567',
        slack_user_id: 'U000000001',
        sms_opt_in: false,
        email_opt_in: true,
        slack_opt_in: false,
      },
      saveMessage: '',
      saveProfile,
      saving: false,
      reloadProfile: vi.fn(),
    })

    render(<ProfileSettingsPage />)

    fireEvent.change(screen.getByPlaceholderText('+15551234567'), {
      target: { value: '+15557654321' },
    })
    fireEvent.change(screen.getByPlaceholderText('U0123456789'), {
      target: { value: 'U999999999' },
    })
    fireEvent.click(screen.getByLabelText(/enable sms notifications/i))
    fireEvent.click(screen.getByLabelText(/enable slack mentions/i))
    fireEvent.click(screen.getByRole('button', { name: /save settings/i }))

    await waitFor(() => {
      expect(saveProfile).toHaveBeenCalledWith({
        email: 'dev@example.com',
        display_name: 'Dev User',
        phone_number: '+15557654321',
        slack_user_id: 'U999999999',
        sms_opt_in: true,
        email_opt_in: true,
        slack_opt_in: true,
      })
    })
  })

  it('shows an error state with retry support', () => {
    const reloadProfile = vi.fn()

    mockUseProfile.mockReturnValue({
      error: 'Unable to load settings',
      loading: false,
      profile: {
        display_name: 'Dev User',
        email: 'dev@example.com',
        phone_number: '',
        slack_user_id: '',
        sms_opt_in: false,
        email_opt_in: false,
        slack_opt_in: false,
      },
      saveMessage: '',
      saveProfile: vi.fn(),
      saving: false,
      reloadProfile,
    })

    render(<ProfileSettingsPage />)

    fireEvent.click(screen.getByRole('button', { name: /retry/i }))

    expect(screen.getByText('Unable to load settings')).toBeInTheDocument()
    expect(reloadProfile).toHaveBeenCalledTimes(1)
  })
})
