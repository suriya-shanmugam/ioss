import React, { useState } from 'react'
import { Settings } from 'lucide-react'
import { useAuth } from '../../auth/useAuth'
import LoadingSpinner from '../UI/LoadingSpinner'
import ErrorMessage from '../UI/ErrorMessage'
import { useProfile } from '../../hooks/useProfile'

const ProfileSettingsPage = () => {
  const { user } = useAuth()
  const {
    error,
    loading,
    profile,
    saveMessage,
    saveProfile,
    saving,
    reloadProfile,
  } = useProfile()
  const [phoneNumberDraft, setPhoneNumberDraft] = useState(null)
  const [slackUserIdDraft, setSlackUserIdDraft] = useState(null)
  const [smsOptInDraft, setSmsOptInDraft] = useState(null)
  const [emailOptInDraft, setEmailOptInDraft] = useState(null)
  const [slackOptInDraft, setSlackOptInDraft] = useState(null)
  const displayName =
    profile?.display_name || user?.name || user?.username || ''
  const email = profile?.email || user?.email || ''
  const phoneNumber = phoneNumberDraft ?? profile?.phone_number ?? ''
  const slackUserId = slackUserIdDraft ?? profile?.slack_user_id ?? ''
  const smsOptIn = smsOptInDraft ?? profile?.sms_opt_in ?? false
  const emailOptIn = emailOptInDraft ?? profile?.email_opt_in ?? false
  const slackOptIn = slackOptInDraft ?? profile?.slack_opt_in ?? false

  const handleSubmit = async (event) => {
    event.preventDefault()
    await saveProfile({
      email,
      display_name: displayName,
      phone_number: phoneNumber,
      slack_user_id: slackUserId,
      sms_opt_in: smsOptIn,
      email_opt_in: emailOptIn,
      slack_opt_in: slackOptIn,
    })
    setPhoneNumberDraft(null)
    setSlackUserIdDraft(null)
    setSmsOptInDraft(null)
    setEmailOptInDraft(null)
    setSlackOptInDraft(null)
  }

  return (
    <main className="max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <div className="rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-200 px-6 py-5">
          <div className="flex items-center gap-3">
            <div className="rounded-2xl bg-slate-900 p-3 text-white">
              <Settings size={20} />
            </div>
            <div>
              <h2 className="text-xl font-semibold text-slate-900">
                Profile Settings
              </h2>
              <p className="text-sm text-slate-500">
                Manage your contact information for incident notifications.
              </p>
            </div>
          </div>
        </div>

        <div className="p-6">
          {loading ? (
            <LoadingSpinner />
          ) : (
            <>
              {error && (
                <ErrorMessage
                  title="Error Saving Settings"
                  message={error}
                  onRetry={reloadProfile}
                />
              )}

              {profile && (
                <form onSubmit={handleSubmit} className="space-y-6">
                  <div className="grid gap-5 sm:grid-cols-2">
                    <label className="block">
                      <span className="mb-2 block text-sm font-medium text-slate-700">
                        Name
                      </span>
                      <input
                        value={displayName}
                        readOnly
                        className="w-full rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-slate-600"
                      />
                    </label>

                    <label className="block">
                      <span className="mb-2 block text-sm font-medium text-slate-700">
                        Email
                      </span>
                      <input
                        value={email}
                        readOnly
                        className="w-full rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-slate-600"
                      />
                    </label>
                  </div>

                  <label className="block">
                    <span className="mb-2 block text-sm font-medium text-slate-700">
                      Phone Number
                    </span>
                    <input
                      type="tel"
                      value={phoneNumber}
                      onChange={(event) =>
                        setPhoneNumberDraft(event.target.value)
                      }
                      placeholder="+15551234567"
                      className="w-full rounded-xl border border-slate-300 px-4 py-3 text-slate-900 outline-none transition-colors focus:border-blue-500"
                    />
                    <p className="mt-2 text-sm text-slate-500">
                      Enter an international number in E.164 format for SMS
                      notifications.
                    </p>
                  </label>

                  <label className="block">
                    <span className="mb-2 block text-sm font-medium text-slate-700">
                      Slack User ID
                    </span>
                    <input
                      type="text"
                      value={slackUserId}
                      onChange={(event) =>
                        setSlackUserIdDraft(event.target.value)
                      }
                      placeholder="U0123456789"
                      className="w-full rounded-xl border border-slate-300 px-4 py-3 text-slate-900 outline-none transition-colors focus:border-blue-500"
                    />
                    <p className="mt-2 text-sm text-slate-500">
                      Used to mention you in team Slack incident messages.
                    </p>
                  </label>

                  <label className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50 px-4 py-4">
                    <input
                      type="checkbox"
                      checked={emailOptIn}
                      onChange={(event) =>
                        setEmailOptInDraft(event.target.checked)
                      }
                      className="mt-1 h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                    />
                    <div>
                      <p className="text-sm font-medium text-slate-900">
                        Enable email notifications
                      </p>
                      <p className="text-sm text-slate-500">
                        Send unresolved incident alerts to this account email.
                      </p>
                    </div>
                  </label>

                  <label className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50 px-4 py-4">
                    <input
                      type="checkbox"
                      checked={slackOptIn}
                      onChange={(event) =>
                        setSlackOptInDraft(event.target.checked)
                      }
                      className="mt-1 h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                    />
                    <div>
                      <p className="text-sm font-medium text-slate-900">
                        Enable Slack mentions
                      </p>
                      <p className="text-sm text-slate-500">
                        Mention this Slack user ID when you are the current
                        on-call assignee.
                      </p>
                    </div>
                  </label>

                  <label className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50 px-4 py-4">
                    <input
                      type="checkbox"
                      checked={smsOptIn}
                      onChange={(event) =>
                        setSmsOptInDraft(event.target.checked)
                      }
                      className="mt-1 h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                    />
                    <div>
                      <p className="text-sm font-medium text-slate-900">
                        Enable SMS notifications
                      </p>
                      <p className="text-sm text-slate-500">
                        Use this phone number for future incident alerting
                        workflows.
                      </p>
                    </div>
                  </label>

                  {saveMessage && (
                    <div className="rounded-xl border border-green-200 bg-green-50 px-4 py-3 text-sm text-green-700">
                      {saveMessage}
                    </div>
                  )}

                  <div className="flex justify-end">
                    <button
                      type="submit"
                      disabled={saving}
                      className="rounded-xl bg-slate-900 px-5 py-3 text-sm font-semibold text-white transition-colors hover:bg-slate-800 disabled:cursor-not-allowed disabled:bg-slate-400"
                    >
                      {saving ? 'Saving...' : 'Save Settings'}
                    </button>
                  </div>
                </form>
              )}
            </>
          )}
        </div>
      </div>
    </main>
  )
}

export default ProfileSettingsPage
