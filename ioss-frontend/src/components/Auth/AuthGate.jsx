import React from 'react'
import { Lock, LogIn } from 'lucide-react'
import LoadingSpinner from '../UI/LoadingSpinner'

const AuthGate = ({ isLoading, error, isConfigError, onLogin }) => {
  if (isLoading) {
    return (
      <div className="min-h-screen bg-gray-50 flex items-center justify-center">
        <LoadingSpinner />
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-100 via-white to-blue-100 flex items-center justify-center px-4">
      <div className="w-full max-w-md rounded-3xl border border-slate-200 bg-white/95 shadow-xl p-8">
        <div className="flex items-center gap-3 mb-6">
          <div className="rounded-2xl bg-blue-600 p-3 text-white">
            <Lock size={24} />
          </div>
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">
              Sign in to IOSS
            </h1>
            <p className="text-sm text-slate-500">
              Authenticate with your Google account to access incidents.
            </p>
          </div>
        </div>

        {error && (
          <div className="mb-4 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {isConfigError ? (
          <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
            Cognito is not configured for this frontend deployment yet.
          </div>
        ) : (
          <button
            onClick={onLogin}
            className="w-full rounded-2xl bg-slate-900 px-4 py-3 text-sm font-semibold text-white transition-colors hover:bg-slate-800 flex items-center justify-center gap-2"
          >
            <LogIn size={18} />
            Continue with Google
          </button>
        )}
      </div>
    </div>
  )
}

export default AuthGate
