import { useEffect, useState } from 'react'
import apiService from '../services/api'

export const useProfile = () => {
  const [profile, setProfile] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [saving, setSaving] = useState(false)
  const [saveMessage, setSaveMessage] = useState('')

  const loadProfile = async () => {
    try {
      setLoading(true)
      setError(null)
      const data = await apiService.getMyProfile()
      setProfile(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const saveProfile = async (payload) => {
    try {
      setSaving(true)
      setError(null)
      setSaveMessage('')
      const data = await apiService.updateMyProfile(payload)
      setProfile(data)
      setSaveMessage('Profile settings saved.')
      return data
    } catch (err) {
      setError(err.message)
      throw err
    } finally {
      setSaving(false)
    }
  }

  useEffect(() => {
    loadProfile()
  }, [])

  return {
    error,
    loading,
    profile,
    saveMessage,
    saveProfile,
    saving,
    reloadProfile: loadProfile,
  }
}
