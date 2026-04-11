import React, { useState } from 'react'
import { X, Users, ShieldCheck } from 'lucide-react'
import LoadingSpinner from '../UI/LoadingSpinner'
import ErrorMessage from '../UI/ErrorMessage'
import { useTeamDetail } from '../../hooks/useTeams'

const TeamDetailModal = ({
  teamId,
  onClose,
  onTeamDeleted,
  onTeamLeft,
  onTeamUpdated,
}) => {
  const [selectedOwnedAlertKey, setSelectedOwnedAlertKey] = useState('')
  const [selectedUnownedAlertKey, setSelectedUnownedAlertKey] = useState('')
  const [selectedMissingAlertKey, setSelectedMissingAlertKey] = useState('')
  const [slackChannelDraft, setSlackChannelDraft] = useState(null)
  const {
    team,
    teamAlerts,
    unownedAlerts,
    loading,
    loadingAlerts,
    error,
    joining,
    deleting,
    leaving,
    savingOnCall,
    savingNotifications,
    syncingAlerts,
    claimingAlertKey,
    unclaimingAlertKey,
    deleteTeam,
    joinTeam,
    leaveTeam,
    updateOnCall,
    updateNotifications,
    syncAlertCatalog,
    claimAlert,
    unclaimAlert,
    refetch,
  } = useTeamDetail(teamId)

  const handleJoin = async () => {
    const updatedTeam = await joinTeam()
    if (updatedTeam && onTeamUpdated) {
      await onTeamUpdated(updatedTeam)
    }
  }

  const handleDelete = async () => {
    const confirmed = window.confirm(
      `Delete team "${team.name}" and remove all memberships?`
    )
    if (!confirmed) {
      return
    }

    await deleteTeam()
    if (onTeamDeleted) {
      await onTeamDeleted(team.team_id)
    }
  }

  const handleLeave = async () => {
    const confirmed = window.confirm(`Leave team "${team.name}"?`)
    if (!confirmed) {
      return
    }

    await leaveTeam()
    if (onTeamLeft) {
      await onTeamLeft(team.team_id)
    }
  }

  const handleOnCallChange = async (event) => {
    await updateOnCall(event.target.value || null)
  }

  const handleSaveNotifications = async (event) => {
    event.preventDefault()
    const updatedTeam = await updateNotifications({
      slack_channel_id: (
        slackChannelDraft ??
        team?.slack_channel_id ??
        ''
      ).trim(),
    })
    if (updatedTeam) {
      setSlackChannelDraft(null)
    }
  }

  const handleSyncAlerts = async () => {
    await syncAlertCatalog()
    setSelectedOwnedAlertKey('')
    setSelectedUnownedAlertKey('')
    setSelectedMissingAlertKey('')
  }

  const handleClaimSelectedAlert = async () => {
    if (!selectedUnownedAlertKey) {
      return
    }

    await claimAlert(selectedUnownedAlertKey)
    setSelectedUnownedAlertKey('')
  }

  const handleUnclaimOwnedAlert = async () => {
    if (!selectedOwnedAlertKey) {
      return
    }

    await unclaimAlert(selectedOwnedAlertKey)
    setSelectedOwnedAlertKey('')
  }

  const handleUnclaimMissingAlert = async () => {
    if (!selectedMissingAlertKey) {
      return
    }

    await unclaimAlert(selectedMissingAlertKey)
    setSelectedMissingAlertKey('')
  }

  const renderAlertList = (items, emptyMessage, selectedAlertKey, onSelect) => {
    if (loadingAlerts) {
      return (
        <div className="rounded-xl border border-dashed border-slate-300 px-4 py-5 text-sm text-slate-500">
          Loading alert ownership...
        </div>
      )
    }

    if (items.length === 0) {
      return (
        <div className="rounded-xl border border-dashed border-slate-300 px-4 py-5 text-sm text-slate-500">
          {emptyMessage}
        </div>
      )
    }

    return (
      <div className="space-y-3">
        {items.map((alert) => {
          return (
            <button
              type="button"
              key={alert.alert_key}
              onClick={() =>
                onSelect(
                  selectedAlertKey === alert.alert_key ? '' : alert.alert_key
                )
              }
              className={`w-full rounded-xl border px-4 py-3 text-left transition-colors ${
                selectedAlertKey === alert.alert_key
                  ? 'border-blue-400 bg-blue-50'
                  : 'border-slate-200 hover:border-slate-300 hover:bg-slate-50'
              }`}
            >
              <div>
                <div className="flex items-start justify-between gap-3">
                  <p className="font-medium text-slate-900">{alert.title}</p>
                  {selectedAlertKey === alert.alert_key && (
                    <span className="rounded-full bg-blue-100 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide text-blue-700">
                      Selected
                    </span>
                  )}
                </div>
                <p className="mt-1 text-sm text-slate-500">
                  Alert name: {alert.alert_name}
                </p>
                {(alert.folder_title || alert.group_name) && (
                  <p className="mt-1 text-xs uppercase tracking-wide text-slate-400">
                    {[alert.folder_title, alert.group_name]
                      .filter(Boolean)
                      .join(' / ')}
                  </p>
                )}
              </div>
            </button>
          )
        })}
      </div>
    )
  }

  if (loading) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black bg-opacity-50 p-4">
        <div className="rounded-xl bg-white p-8 shadow-2xl">
          <LoadingSpinner />
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black bg-opacity-50 p-4">
        <div className="max-w-md rounded-xl bg-white p-8 shadow-2xl">
          <ErrorMessage message={error} onRetry={refetch} />
          <button
            onClick={onClose}
            className="mt-4 w-full rounded-lg bg-gray-600 px-4 py-2 text-white transition-colors hover:bg-gray-700"
          >
            Close
          </button>
        </div>
      </div>
    )
  }

  if (!team) {
    return null
  }

  const slackChannelId = slackChannelDraft ?? team.slack_channel_id ?? ''

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black bg-opacity-50 p-4">
      <div className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl bg-slate-50 shadow-2xl">
        <div className="border-b border-slate-200 bg-white p-6">
          <div className="flex items-start justify-between gap-4">
            <div>
              <div className="flex items-center gap-3">
                <h2 className="text-2xl font-bold text-slate-900">
                  {team.name}
                </h2>
                <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium uppercase tracking-wide text-slate-600">
                  {team.is_member ? 'Member' : 'Read only'}
                </span>
              </div>
              <p className="mt-2 text-sm text-slate-600">
                {team.description || 'No description yet.'}
              </p>
              <div className="mt-4 flex flex-wrap gap-4 text-sm text-slate-500">
                <span>Slug: {team.slug}</span>
                <span>{team.member_count} members</span>
                {team.membership_role && (
                  <span>Role: {team.membership_role}</span>
                )}
              </div>
            </div>
            <button
              onClick={onClose}
              className="rounded-lg p-2 transition-colors hover:bg-slate-100"
            >
              <X size={24} className="text-slate-500" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-6">
          {!team.is_member && (
            <div className="mb-6 rounded-2xl border border-blue-200 bg-blue-50 px-5 py-4">
              <div className="flex items-start gap-3">
                <ShieldCheck className="mt-0.5 text-blue-600" size={18} />
                <div>
                  <p className="text-sm font-semibold text-blue-900">
                    You can view this team now and join it to manage future
                    on-call settings.
                  </p>
                  <p className="mt-1 text-sm text-blue-700">
                    You can inspect members and alert ownership now. Join the
                    team to manage ownership and future team settings.
                  </p>
                </div>
              </div>
            </div>
          )}

          <section className="rounded-2xl border border-slate-200 bg-white p-5">
            <div className="mb-5 rounded-xl border border-slate-200 bg-slate-50 px-4 py-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <h3 className="text-lg font-semibold text-slate-900">
                    Current On-Call
                  </h3>
                  <p className="mt-1 text-sm text-slate-600">
                    {team.current_on_call_member
                      ? team.current_on_call_member.display_name ||
                        team.current_on_call_member.email ||
                        team.current_on_call_member.user_id
                      : 'No on-call member assigned yet.'}
                  </p>
                </div>
                {team.membership_role === 'owner' && (
                  <label className="block min-w-64">
                    <span className="mb-2 block text-sm font-medium text-slate-700">
                      Set current on-call
                    </span>
                    <select
                      aria-label="Set current on-call"
                      value={team.current_on_call_user_id || ''}
                      onChange={handleOnCallChange}
                      disabled={savingOnCall}
                      className="w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 outline-none transition-colors focus:border-blue-500 disabled:cursor-not-allowed disabled:bg-slate-100"
                    >
                      <option value="">Unassigned</option>
                      {team.members.map((member) => (
                        <option key={member.user_id} value={member.user_id}>
                          {member.display_name ||
                            member.email ||
                            member.user_id}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
            </div>

            <div className="mb-5 rounded-xl border border-slate-200 bg-slate-50 px-4 py-4">
              <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
                <div className="flex-1">
                  <h3 className="text-lg font-semibold text-slate-900">
                    Team Slack Notifications
                  </h3>
                  <p className="mt-1 text-sm text-slate-600">
                    Post incident notifications to a Slack channel for this
                    team. The current on-call user will be mentioned when they
                    have Slack mentions enabled in their profile.
                  </p>
                </div>
                {team.membership_role === 'owner' && (
                  <form
                    onSubmit={handleSaveNotifications}
                    className="w-full max-w-md space-y-3"
                  >
                    <label className="block">
                      <span className="mb-2 block text-sm font-medium text-slate-700">
                        Slack channel ID
                      </span>
                      <input
                        type="text"
                        value={slackChannelId}
                        onChange={(event) =>
                          setSlackChannelDraft(event.target.value)
                        }
                        placeholder="C0123456789"
                        className="w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 outline-none transition-colors focus:border-blue-500"
                      />
                    </label>
                    <div className="flex items-center justify-between gap-3">
                      <p className="text-sm text-slate-500">
                        Leave blank to disable Slack posts for this team.
                      </p>
                      <button
                        type="submit"
                        disabled={savingNotifications}
                        className="rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-slate-800 disabled:cursor-not-allowed disabled:bg-slate-400"
                      >
                        {savingNotifications ? 'Saving...' : 'Save Slack'}
                      </button>
                    </div>
                  </form>
                )}
              </div>
              {team.membership_role !== 'owner' && (
                <p className="mt-4 text-sm text-slate-600">
                  {team.slack_channel_id
                    ? `Slack channel configured: ${team.slack_channel_id}`
                    : 'No Slack channel configured for this team.'}
                </p>
              )}
            </div>
            <div className="mb-4 flex items-center gap-2">
              <Users size={18} className="text-slate-600" />
              <h3 className="text-lg font-semibold text-slate-900">Members</h3>
            </div>
            <div className="space-y-3">
              {team.members.map((member) => (
                <div
                  key={member.user_id}
                  className="flex flex-col gap-1 rounded-xl border border-slate-200 px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div>
                    <p className="font-medium text-slate-900">
                      {member.display_name || member.email || member.user_id}
                    </p>
                    <p className="text-sm text-slate-500">
                      {member.email || member.user_id}
                    </p>
                  </div>
                  <div className="flex gap-2 text-xs uppercase tracking-wide text-slate-500">
                    <span className="rounded-full bg-slate-100 px-3 py-1">
                      {member.role}
                    </span>
                    <span className="rounded-full bg-slate-100 px-3 py-1">
                      {member.state}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="mt-6 rounded-2xl border border-slate-200 bg-white p-5">
            <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <h3 className="text-lg font-semibold text-slate-900">
                  Alert Ownership
                </h3>
                <p className="mt-1 text-sm text-slate-600">
                  Grafana remains the source of truth for which alerts exist.
                  Teams claim ownership here.
                </p>
              </div>
              <button
                type="button"
                onClick={handleSyncAlerts}
                disabled={syncingAlerts}
                className="rounded-xl border border-slate-300 px-4 py-2.5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {syncingAlerts ? 'Syncing...' : 'Sync Grafana Alerts'}
              </button>
            </div>

            <div className="grid gap-4 lg:grid-cols-3">
              <div>
                <div className="mb-3 flex items-center justify-between gap-3">
                  <h4 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
                    Owned By This Team
                  </h4>
                  {team.membership_role === 'owner' && (
                    <button
                      type="button"
                      onClick={handleUnclaimOwnedAlert}
                      disabled={
                        !selectedOwnedAlertKey ||
                        unclaimingAlertKey === selectedOwnedAlertKey
                      }
                      className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {unclaimingAlertKey === selectedOwnedAlertKey
                        ? 'Saving...'
                        : 'Remove Ownership'}
                    </button>
                  )}
                </div>
                {renderAlertList(
                  teamAlerts.owned_alerts || [],
                  'This team does not own any active Grafana alerts yet.',
                  selectedOwnedAlertKey,
                  setSelectedOwnedAlertKey
                )}
              </div>

              <div>
                <div className="mb-3 flex items-center justify-between gap-3">
                  <h4 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
                    Unowned Alerts
                  </h4>
                  {team.membership_role === 'owner' && (
                    <button
                      type="button"
                      onClick={handleClaimSelectedAlert}
                      disabled={
                        !selectedUnownedAlertKey ||
                        claimingAlertKey === selectedUnownedAlertKey
                      }
                      className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {claimingAlertKey === selectedUnownedAlertKey
                        ? 'Saving...'
                        : 'Claim Alert'}
                    </button>
                  )}
                </div>
                {renderAlertList(
                  unownedAlerts,
                  'All active Grafana alerts currently have an owner.',
                  selectedUnownedAlertKey,
                  setSelectedUnownedAlertKey
                )}
              </div>

              <div>
                <div className="mb-3 flex items-center justify-between gap-3">
                  <h4 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
                    Missing From Grafana
                  </h4>
                  {team.membership_role === 'owner' && (
                    <button
                      type="button"
                      onClick={handleUnclaimMissingAlert}
                      disabled={
                        !selectedMissingAlertKey ||
                        unclaimingAlertKey === selectedMissingAlertKey
                      }
                      className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {unclaimingAlertKey === selectedMissingAlertKey
                        ? 'Saving...'
                        : 'Remove Ownership'}
                    </button>
                  )}
                </div>
                {renderAlertList(
                  teamAlerts.missing_alerts || [],
                  'No stale team-owned alerts were found.',
                  selectedMissingAlertKey,
                  setSelectedMissingAlertKey
                )}
              </div>
            </div>
          </section>
        </div>

        <div className="border-t border-slate-200 bg-white px-6 py-4">
          <div className="flex justify-between gap-3">
            <div>
              {team.membership_role === 'owner' && (
                <button
                  onClick={handleDelete}
                  disabled={deleting}
                  className="rounded-xl border border-rose-300 bg-rose-50 px-4 py-2.5 text-sm font-semibold text-rose-700 transition-colors hover:bg-rose-100 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {deleting ? 'Deleting...' : 'Delete Team'}
                </button>
              )}
              {team.is_member && team.membership_role !== 'owner' && (
                <button
                  onClick={handleLeave}
                  disabled={leaving}
                  className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm font-semibold text-amber-800 transition-colors hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {leaving ? 'Leaving...' : 'Leave Team'}
                </button>
              )}
            </div>
            <div className="flex gap-3">
              <button
                onClick={onClose}
                className="rounded-xl border border-slate-300 px-4 py-2.5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50"
              >
                Close
              </button>
              {!team.is_member && (
                <button
                  onClick={handleJoin}
                  disabled={joining}
                  className="rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-slate-800 disabled:cursor-not-allowed disabled:bg-slate-400"
                >
                  {joining ? 'Joining...' : 'Join Team'}
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default TeamDetailModal
