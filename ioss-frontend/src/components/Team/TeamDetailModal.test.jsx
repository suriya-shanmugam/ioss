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
        current_on_call_user_id: null,
        current_on_call_member: null,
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
      teamAlerts: { team_id: 'team-1', owned_alerts: [], missing_alerts: [] },
      unownedAlerts: [],
      loading: false,
      loadingAlerts: false,
      error: null,
      joining: false,
      deleting: false,
      leaving: false,
      savingOnCall: false,
      syncingAlerts: false,
      claimingAlertKey: '',
      unclaimingAlertKey: '',
      deleteTeam: vi.fn(),
      joinTeam,
      leaveTeam: vi.fn(),
      updateOnCall: vi.fn(),
      syncAlertCatalog: vi.fn(),
      claimAlert: vi.fn(),
      unclaimAlert: vi.fn(),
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
        current_on_call_user_id: null,
        current_on_call_member: null,
        member_count: 1,
        members: [],
      },
      teamAlerts: { team_id: 'team-1', owned_alerts: [], missing_alerts: [] },
      unownedAlerts: [],
      loading: false,
      loadingAlerts: false,
      error: null,
      joining: false,
      deleting: false,
      leaving: false,
      savingOnCall: false,
      syncingAlerts: false,
      claimingAlertKey: '',
      unclaimingAlertKey: '',
      deleteTeam,
      joinTeam: vi.fn(),
      leaveTeam: vi.fn(),
      updateOnCall: vi.fn(),
      syncAlertCatalog: vi.fn(),
      claimAlert: vi.fn(),
      unclaimAlert: vi.fn(),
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
        current_on_call_user_id: null,
        current_on_call_member: null,
        member_count: 2,
        members: [],
      },
      teamAlerts: { team_id: 'team-1', owned_alerts: [], missing_alerts: [] },
      unownedAlerts: [],
      loading: false,
      loadingAlerts: false,
      error: null,
      joining: false,
      deleting: false,
      leaving: false,
      savingOnCall: false,
      syncingAlerts: false,
      claimingAlertKey: '',
      unclaimingAlertKey: '',
      deleteTeam: vi.fn(),
      joinTeam: vi.fn(),
      leaveTeam,
      updateOnCall: vi.fn(),
      syncAlertCatalog: vi.fn(),
      claimAlert: vi.fn(),
      unclaimAlert: vi.fn(),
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

  it('lets an owner update the current on-call member', async () => {
    const updateOnCall = vi.fn().mockResolvedValue({ team_id: 'team-1' })

    mockUseTeamDetail.mockReturnValue({
      team: {
        team_id: 'team-1',
        name: 'Payments',
        slug: 'payments',
        description: 'Owns payment APIs',
        is_member: true,
        membership_role: 'owner',
        current_on_call_user_id: 'user-1',
        current_on_call_member: {
          user_id: 'user-1',
          display_name: 'Example User',
          email: 'user@example.com',
        },
        member_count: 2,
        members: [
          {
            user_id: 'user-1',
            display_name: 'Example User',
            email: 'user@example.com',
            role: 'owner',
            state: 'active',
          },
          {
            user_id: 'user-2',
            display_name: 'Second User',
            email: 'second@example.com',
            role: 'member',
            state: 'active',
          },
        ],
      },
      teamAlerts: { team_id: 'team-1', owned_alerts: [], missing_alerts: [] },
      unownedAlerts: [],
      loading: false,
      loadingAlerts: false,
      error: null,
      joining: false,
      deleting: false,
      leaving: false,
      savingOnCall: false,
      syncingAlerts: false,
      claimingAlertKey: '',
      unclaimingAlertKey: '',
      deleteTeam: vi.fn(),
      joinTeam: vi.fn(),
      leaveTeam: vi.fn(),
      updateOnCall,
      syncAlertCatalog: vi.fn(),
      claimAlert: vi.fn(),
      unclaimAlert: vi.fn(),
      refetch: vi.fn(),
    })

    render(
      <TeamDetailModal
        teamId="team-1"
        onClose={vi.fn()}
        onTeamDeleted={vi.fn()}
        onTeamLeft={vi.fn()}
        onTeamUpdated={vi.fn()}
      />
    )

    fireEvent.change(screen.getByLabelText(/set current on-call/i), {
      target: { value: 'user-2' },
    })

    await waitFor(() => {
      expect(updateOnCall).toHaveBeenCalledWith('user-2')
    })
  })

  it('lets an owner claim an unowned alert', async () => {
    const claimAlert = vi.fn().mockResolvedValue({})

    mockUseTeamDetail.mockReturnValue({
      team: {
        team_id: 'team-1',
        name: 'Payments',
        slug: 'payments',
        description: 'Owns payment APIs',
        is_member: true,
        membership_role: 'owner',
        current_on_call_user_id: null,
        current_on_call_member: null,
        member_count: 1,
        members: [],
      },
      teamAlerts: { team_id: 'team-1', owned_alerts: [], missing_alerts: [] },
      unownedAlerts: [
        {
          alert_key: 'rule-1',
          title: 'PodCrashLoopBackOff',
          alert_name: 'PodCrashLoopBackOff',
          folder_title: 'Platform',
          group_name: 'Kubernetes',
        },
      ],
      loading: false,
      loadingAlerts: false,
      error: null,
      joining: false,
      deleting: false,
      leaving: false,
      savingOnCall: false,
      syncingAlerts: false,
      claimingAlertKey: '',
      unclaimingAlertKey: '',
      deleteTeam: vi.fn(),
      joinTeam: vi.fn(),
      leaveTeam: vi.fn(),
      updateOnCall: vi.fn(),
      syncAlertCatalog: vi.fn(),
      claimAlert,
      unclaimAlert: vi.fn(),
      refetch: vi.fn(),
    })

    render(
      <TeamDetailModal
        teamId="team-1"
        onClose={vi.fn()}
        onTeamDeleted={vi.fn()}
        onTeamLeft={vi.fn()}
        onTeamUpdated={vi.fn()}
      />
    )

    fireEvent.click(
      screen.getByRole('button', { name: /podcrashloopbackoff/i })
    )
    fireEvent.click(screen.getByRole('button', { name: /claim alert/i }))

    await waitFor(() => {
      expect(claimAlert).toHaveBeenCalledWith('rule-1')
    })
  })

  it('clears the selected alert state after claiming', async () => {
    const claimAlert = vi.fn().mockImplementation(async () => {
      rerenderModal({
        team: {
          team_id: 'team-1',
          name: 'Payments',
          slug: 'payments',
          description: 'Owns payment APIs',
          is_member: true,
          membership_role: 'owner',
          current_on_call_user_id: null,
          current_on_call_member: null,
          member_count: 1,
          members: [],
        },
        teamAlerts: {
          team_id: 'team-1',
          owned_alerts: [
            {
              alert_key: 'rule-1',
              title: 'PodCrashLoopBackOff',
              alert_name: 'PodCrashLoopBackOff',
            },
          ],
          missing_alerts: [],
        },
        unownedAlerts: [],
        loading: false,
        loadingAlerts: false,
        error: null,
        joining: false,
        deleting: false,
        leaving: false,
        savingOnCall: false,
        syncingAlerts: false,
        claimingAlertKey: '',
        unclaimingAlertKey: '',
        deleteTeam: vi.fn(),
        joinTeam: vi.fn(),
        leaveTeam: vi.fn(),
        updateOnCall: vi.fn(),
        syncAlertCatalog: vi.fn(),
        claimAlert,
        unclaimAlert: vi.fn(),
        refetch: vi.fn(),
      })
    })

    let rerender
    const baseState = {
      team: {
        team_id: 'team-1',
        name: 'Payments',
        slug: 'payments',
        description: 'Owns payment APIs',
        is_member: true,
        membership_role: 'owner',
        current_on_call_user_id: null,
        current_on_call_member: null,
        member_count: 1,
        members: [],
      },
      teamAlerts: { team_id: 'team-1', owned_alerts: [], missing_alerts: [] },
      unownedAlerts: [
        {
          alert_key: 'rule-1',
          title: 'PodCrashLoopBackOff',
          alert_name: 'PodCrashLoopBackOff',
        },
      ],
      loading: false,
      loadingAlerts: false,
      error: null,
      joining: false,
      deleting: false,
      leaving: false,
      savingOnCall: false,
      syncingAlerts: false,
      claimingAlertKey: '',
      unclaimingAlertKey: '',
      deleteTeam: vi.fn(),
      joinTeam: vi.fn(),
      leaveTeam: vi.fn(),
      updateOnCall: vi.fn(),
      syncAlertCatalog: vi.fn(),
      claimAlert,
      unclaimAlert: vi.fn(),
      refetch: vi.fn(),
    }

    const rerenderModal = (state) => {
      mockUseTeamDetail.mockReturnValue(state)
      rerender(
        <TeamDetailModal
          teamId="team-1"
          onClose={vi.fn()}
          onTeamDeleted={vi.fn()}
          onTeamLeft={vi.fn()}
          onTeamUpdated={vi.fn()}
        />
      )
    }

    mockUseTeamDetail.mockReturnValue(baseState)
    ;({ rerender } = render(
      <TeamDetailModal
        teamId="team-1"
        onClose={vi.fn()}
        onTeamDeleted={vi.fn()}
        onTeamLeft={vi.fn()}
        onTeamUpdated={vi.fn()}
      />
    ))

    fireEvent.click(
      screen.getByRole('button', { name: /podcrashloopbackoff/i })
    )
    expect(screen.getByText(/selected/i)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /claim alert/i }))

    await waitFor(() => {
      expect(claimAlert).toHaveBeenCalledWith('rule-1')
    })

    await waitFor(() => {
      expect(screen.queryByText(/selected/i)).not.toBeInTheDocument()
    })
  })

  it('lets a user sync the grafana alert catalog', async () => {
    const syncAlertCatalog = vi.fn().mockResolvedValue({})

    mockUseTeamDetail.mockReturnValue({
      team: {
        team_id: 'team-1',
        name: 'Payments',
        slug: 'payments',
        description: 'Owns payment APIs',
        is_member: true,
        membership_role: 'member',
        current_on_call_user_id: null,
        current_on_call_member: null,
        member_count: 1,
        members: [],
      },
      teamAlerts: { team_id: 'team-1', owned_alerts: [], missing_alerts: [] },
      unownedAlerts: [],
      loading: false,
      loadingAlerts: false,
      error: null,
      joining: false,
      deleting: false,
      leaving: false,
      savingOnCall: false,
      syncingAlerts: false,
      claimingAlertKey: '',
      unclaimingAlertKey: '',
      deleteTeam: vi.fn(),
      joinTeam: vi.fn(),
      leaveTeam: vi.fn(),
      updateOnCall: vi.fn(),
      syncAlertCatalog,
      claimAlert: vi.fn(),
      unclaimAlert: vi.fn(),
      refetch: vi.fn(),
    })

    render(
      <TeamDetailModal
        teamId="team-1"
        onClose={vi.fn()}
        onTeamDeleted={vi.fn()}
        onTeamLeft={vi.fn()}
        onTeamUpdated={vi.fn()}
      />
    )

    fireEvent.click(
      screen.getByRole('button', { name: /sync grafana alerts/i })
    )

    await waitFor(() => {
      expect(syncAlertCatalog).toHaveBeenCalledTimes(1)
    })
  })
})
