import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import TeamsPage from './TeamsPage'

const mockUseTeams = vi.fn()
const mockTeamDetailModal = vi.fn()

vi.mock('../../hooks/useTeams', () => ({
  useTeams: (...args) => mockUseTeams(...args),
}))

vi.mock('./TeamDetailModal', () => ({
  default: (props) => mockTeamDetailModal(props),
}))

describe('TeamsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockUseTeams.mockReturnValue({
      teams: [
        {
          team_id: 'team-1',
          name: 'Payments',
          description: 'Owns payment APIs',
          member_count: 3,
          is_member: false,
        },
      ],
      loading: false,
      error: null,
      creating: false,
      actionMessage: '',
      createTeam: vi
        .fn()
        .mockResolvedValue({ team_id: 'team-2', name: 'Platform' }),
      removeTeamFromList: vi.fn(),
      updateTeamInList: vi.fn(),
      reloadTeams: vi.fn(),
    })
    mockTeamDetailModal.mockReturnValue(null)
  })

  it('creates a team and opens it', async () => {
    const onTeamSelectionChange = vi.fn()
    const createTeam = vi
      .fn()
      .mockResolvedValue({ team_id: 'team-2', name: 'Platform' })
    mockUseTeams.mockReturnValue({
      teams: [],
      loading: false,
      error: null,
      creating: false,
      actionMessage: '',
      createTeam,
      removeTeamFromList: vi.fn(),
      updateTeamInList: vi.fn(),
      reloadTeams: vi.fn(),
    })

    render(<TeamsPage onTeamSelectionChange={onTeamSelectionChange} />)

    fireEvent.change(screen.getByPlaceholderText('Payments'), {
      target: { value: 'Platform' },
    })
    fireEvent.change(
      screen.getByPlaceholderText('Handles payment APIs and escalations.'),
      {
        target: { value: 'Shared infrastructure' },
      }
    )
    fireEvent.click(screen.getByRole('button', { name: /create team/i }))

    await waitFor(() => {
      expect(createTeam).toHaveBeenCalledWith({
        name: 'Platform',
        description: 'Shared infrastructure',
      })
      expect(onTeamSelectionChange).toHaveBeenCalledWith('team-2')
    })
  })

  it('opens a team detail modal from the list', () => {
    const onTeamSelectionChange = vi.fn()

    render(<TeamsPage onTeamSelectionChange={onTeamSelectionChange} />)

    fireEvent.click(screen.getByRole('button', { name: /payments/i }))

    expect(onTeamSelectionChange).toHaveBeenCalledWith('team-1')
  })

  it('passes team updates from the modal back into the list hook', async () => {
    const updateTeamInList = vi.fn()
    const removeTeamFromList = vi.fn()
    mockUseTeams.mockReturnValue({
      teams: [
        {
          team_id: 'team-1',
          name: 'Payments',
          description: 'Owns payment APIs',
          member_count: 3,
          is_member: false,
        },
      ],
      loading: false,
      error: null,
      creating: false,
      actionMessage: '',
      createTeam: vi.fn(),
      removeTeamFromList,
      updateTeamInList,
      reloadTeams: vi.fn(),
    })

    render(<TeamsPage initialTeamId="team-1" onTeamSelectionChange={vi.fn()} />)

    const modalProps = mockTeamDetailModal.mock.calls[0][0]

    await modalProps.onTeamUpdated({
      team_id: 'team-1',
      is_member: true,
      member_count: 4,
      membership_role: 'member',
      membership_state: 'active',
    })

    expect(updateTeamInList).toHaveBeenCalledWith({
      team_id: 'team-1',
      is_member: true,
      member_count: 4,
      membership_role: 'member',
      membership_state: 'active',
    })
  })

  it('passes team leave events from the modal back into the list hook', async () => {
    const updateTeamInList = vi.fn()
    mockUseTeams.mockReturnValue({
      teams: [
        {
          team_id: 'team-1',
          name: 'Payments',
          description: 'Owns payment APIs',
          member_count: 3,
          is_member: true,
        },
      ],
      loading: false,
      error: null,
      creating: false,
      actionMessage: '',
      createTeam: vi.fn(),
      removeTeamFromList: vi.fn(),
      updateTeamInList,
      reloadTeams: vi.fn(),
    })

    render(<TeamsPage initialTeamId="team-1" onTeamSelectionChange={vi.fn()} />)

    const modalProps = mockTeamDetailModal.mock.calls[0][0]

    await modalProps.onTeamLeft('team-1')

    expect(updateTeamInList).toHaveBeenCalledWith({
      team_id: 'team-1',
      is_member: false,
      member_count: 2,
      membership_role: null,
      membership_state: null,
    })
  })

  it('passes team deletions from the modal back into the list hook', async () => {
    const removeTeamFromList = vi.fn()
    mockUseTeams.mockReturnValue({
      teams: [
        {
          team_id: 'team-1',
          name: 'Payments',
          description: 'Owns payment APIs',
          member_count: 3,
          is_member: true,
        },
      ],
      loading: false,
      error: null,
      creating: false,
      actionMessage: '',
      createTeam: vi.fn(),
      removeTeamFromList,
      updateTeamInList: vi.fn(),
      reloadTeams: vi.fn(),
    })

    render(<TeamsPage initialTeamId="team-1" onTeamSelectionChange={vi.fn()} />)

    const modalProps = mockTeamDetailModal.mock.calls[0][0]

    await modalProps.onTeamDeleted('team-1')

    expect(removeTeamFromList).toHaveBeenCalledWith('team-1')
  })
})
