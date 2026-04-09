import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import IncidentDetailModal from './IncidentDetailModal'

vi.mock('../../hooks/useIncidents', () => ({
  useIncidentDetail: vi.fn(),
}))

vi.mock('../UI/LoadingSpinner', () => ({
  default: () => <div>Loading</div>,
}))

vi.mock('../UI/ErrorMessage', () => ({
  default: ({ message }) => <div>{message}</div>,
}))

vi.mock('./InsightItem', () => ({
  default: () => null,
}))

vi.mock('./ActionItem', () => ({
  default: () => null,
}))

vi.mock('./ResolutionSummary', () => ({
  default: () => null,
}))

vi.mock('./DiagnosisContext', () => ({
  default: () => null,
}))

const { useIncidentDetail } = await import('../../hooks/useIncidents')

const baseIncident = {
  incident_id: 'inc-42',
  status: 'analyzing',
  severity: 'critical',
  alert_name: 'PodImagePullBackOff',
  trace_id: '',
  created_at: '2026-04-09T04:36:50Z',
  updated_at: '2026-04-09T04:37:47Z',
  insights: [],
  actions: [],
  resolution_summary: '',
  diagnosis_context: null,
  steps: [],
  email_notification_recipients: [],
  grafana_metadata: {
    generatorURL:
      'https://example.grafana.net/alerting/grafana/dfij9qevyhtz4c/view',
    annotations: {
      summary: 'Pod is failing to pull its image',
      description: 'Image pull failed',
    },
    labels: {
      app: 'frontend',
      team: 'platform',
      environment: 'dev',
    },
  },
}

describe('IncidentDetailModal', () => {
  it('renders the alert name as a link when generatorURL is present', () => {
    useIncidentDetail.mockReturnValue({
      incident: baseIncident,
      loading: false,
      error: null,
    })

    render(<IncidentDetailModal incidentId="inc-42" onClose={vi.fn()} />)

    const alertLink = screen.getByRole('link', { name: 'PodImagePullBackOff' })
    expect(alertLink).toHaveAttribute(
      'href',
      'https://example.grafana.net/alerting/grafana/dfij9qevyhtz4c/view'
    )
  })

  it('renders the alert name as plain text when generatorURL is absent', () => {
    useIncidentDetail.mockReturnValue({
      incident: {
        ...baseIncident,
        grafana_metadata: {
          ...baseIncident.grafana_metadata,
          generatorURL: undefined,
        },
      },
      loading: false,
      error: null,
    })

    render(<IncidentDetailModal incidentId="inc-42" onClose={vi.fn()} />)

    expect(screen.getByText('Alert:')).toBeInTheDocument()
    expect(screen.getByText('PodImagePullBackOff')).toBeInTheDocument()
    expect(
      screen.queryByRole('link', { name: 'PodImagePullBackOff' })
    ).not.toBeInTheDocument()
  })

  it('renders notified recipients when present', () => {
    useIncidentDetail.mockReturnValue({
      incident: {
        ...baseIncident,
        email_notification_recipients: ['oncall@example.com'],
      },
      loading: false,
      error: null,
    })

    render(<IncidentDetailModal incidentId="inc-42" onClose={vi.fn()} />)

    expect(screen.getByText('Notified:')).toBeInTheDocument()
    expect(screen.getByText('oncall@example.com')).toBeInTheDocument()
  })
})
