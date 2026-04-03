import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import IncidentList from './IncidentList'

const incidents = [
  {
    incident_id: 'inc-1',
    status: 'resolved',
    severity: 'critical',
    created_at: '2023-11-25T14:30:00Z',
    grafana_metadata: {
      annotations: {
        summary: 'Resolved incident',
        description: 'Recovered successfully',
      },
      labels: {
        app: 'router-service',
      },
    },
  },
  {
    incident_id: 'inc-2',
    status: 'unresolved',
    severity: 'warning',
    created_at: '2023-11-25T15:30:00Z',
    grafana_metadata: {
      annotations: {
        summary: 'Unresolved incident',
        description: 'Still investigating',
      },
      labels: {
        app: 'payment-service',
      },
    },
  },
]

describe('IncidentList', () => {
  it('filters incidents and handles item clicks', () => {
    const onIncidentClick = vi.fn()

    render(
      <IncidentList
        incidents={incidents}
        filter="resolved"
        onIncidentClick={onIncidentClick}
      />
    )

    expect(screen.getByText('Resolved Incidents')).toBeInTheDocument()
    expect(screen.getByText('Resolved incident')).toBeInTheDocument()
    expect(screen.queryByText('Unresolved incident')).not.toBeInTheDocument()

    fireEvent.click(screen.getByText('Resolved incident'))

    expect(onIncidentClick).toHaveBeenCalledWith(incidents[0])
  })

  it('shows the empty state when no incidents match the filter', () => {
    render(
      <IncidentList
        incidents={incidents}
        filter="inprogress"
        onIncidentClick={vi.fn()}
      />
    )

    expect(screen.getByText('No incidents found')).toBeInTheDocument()
    expect(
      screen.getByText('Try changing your filter selection')
    ).toBeInTheDocument()
  })
})
