import React, { useEffect, useState } from 'react'
import {
  fetchAuthSession,
  getCurrentUser,
  signInWithRedirect,
  signOut as amplifySignOut,
} from 'aws-amplify/auth'
import { AuthContext } from './AuthContext'
import { configureAmplify } from './amplify'
import { hasCognitoConfig } from '../config/runtimeConfig'

async function loadAuthenticatedUser() {
  const session = await fetchAuthSession()
  const accessToken = session.tokens?.accessToken?.toString() || null
  const idToken = session.tokens?.idToken

  if (!accessToken) {
    return { accessToken: null, user: null }
  }

  const currentUser = await getCurrentUser()

  return {
    accessToken,
    user: {
      username: currentUser.username,
      email: idToken?.payload?.email || '',
      name: idToken?.payload?.name || '',
    },
  }
}

export function AuthProvider({ children }) {
  const [status, setStatus] = useState(
    hasCognitoConfig ? 'loading' : 'config_error'
  )
  const [user, setUser] = useState(null)
  const [accessToken, setAccessToken] = useState(null)
  const [error, setError] = useState(
    hasCognitoConfig ? null : 'Missing Cognito configuration in runtime config.'
  )

  useEffect(() => {
    if (!hasCognitoConfig || !configureAmplify()) {
      return
    }

    let isActive = true

    const refreshAuthState = async () => {
      try {
        const session = await loadAuthenticatedUser()

        if (!isActive) {
          return
        }

        setUser(session.user)
        setAccessToken(session.accessToken)
        setStatus(session.accessToken ? 'authenticated' : 'unauthenticated')
        setError(null)
      } catch (authError) {
        if (!isActive) {
          return
        }

        setStatus('unauthenticated')
        setUser(null)
        setAccessToken(null)
        setError(null)

        const message = authError?.message || ''
        if (
          message &&
          !message.includes('No current user') &&
          !message.includes('User needs to be authenticated')
        ) {
          setError(message)
        }
      }
    }

    refreshAuthState()

    return () => {
      isActive = false
    }
  }, [])

  const login = async () => {
    setError(null)
    await signInWithRedirect({ provider: 'Google' })
  }

  const logout = async () => {
    await amplifySignOut()
    setUser(null)
    setAccessToken(null)
    setStatus('unauthenticated')
  }

  return (
    <AuthContext.Provider
      value={{
        accessToken,
        error,
        hasCognitoConfig,
        isAuthenticated: status === 'authenticated',
        isLoading: status === 'loading',
        isConfigError: status === 'config_error',
        login,
        logout,
        user,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}
