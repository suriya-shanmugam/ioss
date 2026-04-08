import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import TeamDetailModal from './TeamDetailModal'

const mockUseTeamDetail = vi.fn()

vi.mock('../../hooks/useTeams', () => ({
  useTeamDetail: (...args) => mockUseTeamDetail(...args),
}))

describe('TeamDetailModal', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('shows members and lets a viewer join the team', async () => {
    const joinTeam = vi.fn().mockResolvedValue({ team_id: 'team-1' })
    const onTeamUpdated = vi.fn()

    mockUseTeamDetail.mockReturnValue({
      team: {
        team_id: 'team-1',
        name: 'Payments',
        slug: 'payments',
        description: 'Owns payment APIs',
        is_member: false,
        member_count: 1,
        members: [
          {
            user_id: 'user-1',
            display_name: 'Example User',
            email: 'user@example.com',
            role: 'owner',
            state: 'active',
          },
        ],
      },
      loading: false,
      error: null,
      joining: false,
      deleting: false,
      leaving: false,
      deleteTeam: vi.fn(),
      joinTeam,
      leaveTeam: vi.fn(),
      refetch: vi.fn(),
    })

    render(
      <TeamDetailModal
        teamId="team-1"
        onClose={vi.fn()}
        onTeamDeleted={vi.fn()}
        onTeamLeft={vi.fn()}
        onTeamUpdated={onTeamUpdated}
      />
    )

    fireEvent.click(screen.getByRole('button', { name: /join team/i }))

    await waitFor(() => {
      expect(joinTeam).toHaveBeenCalledTimes(1)
      expect(onTeamUpdated).toHaveBeenCalledWith({ team_id: 'team-1' })
    })
  })

  it('lets an owner delete the team', async () => {
    const deleteTeam = vi.fn().mockResolvedValue(undefined)
    const onTeamDeleted = vi.fn()
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)

    mockUseTeamDetail.mockReturnValue({
      team: {
        team_id: 'team-1',
        name: 'Payments',
        slug: 'payments',
        description: 'Owns payment APIs',
        is_member: true,
        membership_role: 'owner',
        member_count: 1,
        members: [],
      },
      loading: false,
      error: null,
      joining: false,
      deleting: false,
      leaving: false,
      deleteTeam,
      joinTeam: vi.fn(),
      leaveTeam: vi.fn(),
      refetch: vi.fn(),
    })

    render(
      <TeamDetailModal
        teamId="team-1"
        onClose={vi.fn()}
        onTeamDeleted={onTeamDeleted}
        onTeamLeft={vi.fn()}
        onTeamUpdated={vi.fn()}
      />
    )

    fireEvent.click(screen.getByRole('button', { name: /delete team/i }))

    await waitFor(() => {
      expect(deleteTeam).toHaveBeenCalledTimes(1)
      expect(onTeamDeleted).toHaveBeenCalledWith('team-1')
    })

    confirmSpy.mockRestore()
  })

  it('lets a non-owner leave the team', async () => {
    const leaveTeam = vi.fn().mockResolvedValue(undefined)
    const onTeamLeft = vi.fn()
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)

    mockUseTeamDetail.mockReturnValue({
      team: {
        team_id: 'team-1',
        name: 'Payments',
        slug: 'payments',
        description: 'Owns payment APIs',
        is_member: true,
        membership_role: 'member',
        member_count: 2,
        members: [],
      },
      loading: false,
      error: null,
      joining: false,
      deleting: false,
      leaving: false,
      deleteTeam: vi.fn(),
      joinTeam: vi.fn(),
      leaveTeam,
      refetch: vi.fn(),
    })

    render(
      <TeamDetailModal
        teamId="team-1"
        onClose={vi.fn()}
        onTeamDeleted={vi.fn()}
        onTeamLeft={onTeamLeft}
        onTeamUpdated={vi.fn()}
      />
    )

    fireEvent.click(screen.getByRole('button', { name: /leave team/i }))

    await waitFor(() => {
      expect(leaveTeam).toHaveBeenCalledTimes(1)
      expect(onTeamLeft).toHaveBeenCalledWith('team-1')
    })

    confirmSpy.mockRestore()
  })
})
