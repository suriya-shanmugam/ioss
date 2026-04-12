import { useEffect, useRef } from 'react'
import apiService from '../services/api'

const LAST_EVENT_ID_STORAGE_KEY = 'ioss_incident_event_stream_id'
const RECONNECT_DELAY_MS = 2000

const getStoredLastEventId = () => {
  try {
    return window.localStorage.getItem(LAST_EVENT_ID_STORAGE_KEY)
  } catch {
    return null
  }
}

const setStoredLastEventId = (eventId) => {
  try {
    if (eventId) {
      window.localStorage.setItem(LAST_EVENT_ID_STORAGE_KEY, eventId)
    }
  } catch {
    // Ignore storage failures and continue streaming without durable cursor state.
  }
}

const clearStoredLastEventId = () => {
  try {
    window.localStorage.removeItem(LAST_EVENT_ID_STORAGE_KEY)
  } catch {
    // Ignore storage failures.
  }
}

export const useIncidentEventStream = ({
  enabled,
  onIncidentEvent,
  onResetRequired,
}) => {
  const onIncidentEventRef = useRef(onIncidentEvent)
  const onResetRequiredRef = useRef(onResetRequired)

  useEffect(() => {
    onIncidentEventRef.current = onIncidentEvent
  }, [onIncidentEvent])

  useEffect(() => {
    onResetRequiredRef.current = onResetRequired
  }, [onResetRequired])

  useEffect(() => {
    if (!enabled) {
      return undefined
    }

    let isActive = true
    let reconnectTimeoutId = null
    let controller = null

    const connect = async () => {
      controller = new AbortController()
      const lastEventId = getStoredLastEventId()

      try {
        await apiService.streamIncidentEvents({
          signal: controller.signal,
          lastEventId,
          onEvent: async (event) => {
            if (!isActive) {
              return
            }

            if (event.id) {
              setStoredLastEventId(event.id)
            }

            if (event.type === 'stream.reset_required') {
              clearStoredLastEventId()
              await onResetRequiredRef.current?.(event)
              return
            }

            await onIncidentEventRef.current?.(event)
          },
        })
      } catch (error) {
        if (!isActive || error?.name === 'AbortError') {
          return
        }

        console.error('Incident event stream disconnected:', error)
      }

      if (!isActive) {
        return
      }

      reconnectTimeoutId = window.setTimeout(connect, RECONNECT_DELAY_MS)
    }

    connect()

    return () => {
      isActive = false
      if (reconnectTimeoutId !== null) {
        window.clearTimeout(reconnectTimeoutId)
      }
      if (controller) {
        controller.abort()
      }
    }
  }, [enabled])
}
