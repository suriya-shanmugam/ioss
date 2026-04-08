import React, { useState } from 'react'
import { Search, Users, Plus } from 'lucide-react'
import LoadingSpinner from '../UI/LoadingSpinner'
import ErrorMessage from '../UI/ErrorMessage'
import TeamDetailModal from './TeamDetailModal'
import { useTeams } from '../../hooks/useTeams'

const TeamsPage = ({ initialTeamId = null, onTeamSelectionChange }) => {
  const [searchDraft, setSearchDraft] = useState('')
  const [search, setSearch] = useState('')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [selectedTeamId, setSelectedTeamId] = useState(initialTeamId)
  const {
    teams,
    loading,
    error,
    creating,
    actionMessage,
    createTeam,
    removeTeamFromList,
    reloadTeams,
    updateTeamInList,
  } = useTeams(search)

  const selectTeam = (teamId) => {
    setSelectedTeamId(teamId)
    if (onTeamSelectionChange) {
      onTeamSelectionChange(teamId)
    }
  }

  const handleSearchSubmit = (event) => {
    event.preventDefault()
    setSearch(searchDraft)
  }

  const handleCreateTeam = async (event) => {
    event.preventDefault()
    const team = await createTeam({ name, description })
    setName('')
    setDescription('')
    if (team?.team_id) {
      selectTeam(team.team_id)
    }
  }

  const handleModalClose = () => {
    selectTeam(null)
  }

  const handleTeamUpdated = async (team) => {
    updateTeamInList(team)
    selectTeam(null)
  }

  const handleTeamDeleted = async (teamId) => {
    removeTeamFromList(teamId)
    selectTeam(null)
  }

  const handleTeamLeft = async (teamId) => {
    updateTeamInList({
      team_id: teamId,
      is_member: false,
      member_count:
        (teams.find((team) => team.team_id === teamId)?.member_count ?? 1) - 1,
      membership_role: null,
      membership_state: null,
    })
    selectTeam(null)
  }

  return (
    <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <div className="grid gap-6 lg:grid-cols-[1.15fr_1.85fr]">
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-3">
            <div className="rounded-2xl bg-slate-900 p-3 text-white">
              <Plus size={20} />
            </div>
            <div>
              <h2 className="text-xl font-semibold text-slate-900">
                Create Team
              </h2>
              <p className="text-sm text-slate-500">
                Start a team and become its first owner.
              </p>
            </div>
          </div>

          <form onSubmit={handleCreateTeam} className="mt-6 space-y-4">
            <label className="block">
              <span className="mb-2 block text-sm font-medium text-slate-700">
                Team Name
              </span>
              <input
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="Payments"
                required
                className="w-full rounded-xl border border-slate-300 px-4 py-3 text-slate-900 outline-none transition-colors focus:border-blue-500"
              />
            </label>

            <label className="block">
              <span className="mb-2 block text-sm font-medium text-slate-700">
                Description
              </span>
              <textarea
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                placeholder="Handles payment APIs and escalations."
                rows={4}
                className="w-full rounded-xl border border-slate-300 px-4 py-3 text-slate-900 outline-none transition-colors focus:border-blue-500"
              />
            </label>

            {actionMessage && (
              <div className="rounded-xl border border-green-200 bg-green-50 px-4 py-3 text-sm text-green-700">
                {actionMessage}
              </div>
            )}

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={creating}
                className="rounded-xl bg-slate-900 px-5 py-3 text-sm font-semibold text-white transition-colors hover:bg-slate-800 disabled:cursor-not-allowed disabled:bg-slate-400"
              >
                {creating ? 'Creating...' : 'Create Team'}
              </button>
            </div>
          </form>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <h2 className="text-xl font-semibold text-slate-900">
                Browse Teams
              </h2>
              <p className="text-sm text-slate-500">
                Search existing teams and inspect their members.
              </p>
            </div>

            <form
              onSubmit={handleSearchSubmit}
              className="flex w-full gap-3 sm:max-w-md"
            >
              <div className="relative flex-1">
                <Search
                  size={16}
                  className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                />
                <input
                  value={searchDraft}
                  onChange={(event) => setSearchDraft(event.target.value)}
                  placeholder="Search by name or description"
                  className="w-full rounded-xl border border-slate-300 py-3 pl-10 pr-4 text-sm text-slate-900 outline-none transition-colors focus:border-blue-500"
                />
              </div>
              <button
                type="submit"
                className="rounded-xl border border-slate-300 px-4 py-3 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50"
              >
                Search
              </button>
            </form>
          </div>

          <div className="mt-6">
            {error && (
              <ErrorMessage
                title="Unable To Load Teams"
                message={error}
                onRetry={reloadTeams}
              />
            )}

            {loading ? (
              <LoadingSpinner />
            ) : (
              <div className="space-y-4">
                {teams.map((team) => (
                  <button
                    key={team.team_id}
                    type="button"
                    onClick={() => selectTeam(team.team_id)}
                    className="w-full rounded-2xl border border-slate-200 px-5 py-4 text-left transition-colors hover:border-blue-300 hover:bg-blue-50/40"
                  >
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                      <div>
                        <div className="flex items-center gap-3">
                          <h3 className="text-lg font-semibold text-slate-900">
                            {team.name}
                          </h3>
                          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium uppercase tracking-wide text-slate-600">
                            {team.is_member ? 'Member' : 'Open'}
                          </span>
                        </div>
                        <p className="mt-2 text-sm text-slate-600">
                          {team.description || 'No description yet.'}
                        </p>
                      </div>
                      <div className="flex items-center gap-2 text-sm text-slate-500">
                        <Users size={16} />
                        <span>{team.member_count} members</span>
                      </div>
                    </div>
                  </button>
                ))}

                {teams.length === 0 && (
                  <div className="rounded-2xl border border-dashed border-slate-300 px-6 py-10 text-center text-sm text-slate-500">
                    No teams match that search yet.
                  </div>
                )}
              </div>
            )}
          </div>
        </section>
      </div>

      {selectedTeamId && (
        <TeamDetailModal
          teamId={selectedTeamId}
          onClose={handleModalClose}
          onTeamDeleted={handleTeamDeleted}
          onTeamLeft={handleTeamLeft}
          onTeamUpdated={handleTeamUpdated}
        />
      )}
    </main>
  )
}

export default TeamsPage
