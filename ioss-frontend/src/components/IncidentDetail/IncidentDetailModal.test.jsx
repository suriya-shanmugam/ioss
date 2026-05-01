import { fireEvent, render, screen } from '@testing-library/react'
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
  notification_email_recipients: [],
  notification_slack_channels: [],
  workflow_cycle_count: 1,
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

const diagnosisStepWithAttempts = {
  step_id: 'step-diagnosis',
  kind: 'analysis',
  actor_type: 'agent',
  state: 'completed',
  attempt: 2,
  max_attempts: 3,
  created_at: '2026-04-09T04:36:50Z',
  updated_at: '2026-04-09T04:37:47Z',
  input_payload: {
    status: 'analyzing',
    alert: { summary: 'Image pull failed' },
  },
  payload: null,
  result_payload: {
    summary: 'Image reference is invalid.',
    decision: 'execute',
    diagnosis_context: {
      incident_summary: 'Frontend image tag is invalid.',
      scope: {
        namespace: 'dev',
        service: 'frontend',
        workload_kind: 'Deployment',
        workload_name: 'frontend',
      },
      hypothesis: {
        category: 'image',
        statement: 'The workload is using a missing image tag.',
        confidence: 'high',
      },
      evidence: [],
      candidate_targets: {
        deployment_name: 'frontend',
        pod_names: ['frontend-123'],
        node_names: [],
      },
    },
  },
  error_payload: null,
  claimed_until: null,
  dispatch_id: 'dispatch-current',
  attempts: [
    {
      step_id: 'step-diagnosis',
      attempt: 1,
      incident_id: 'inc-42',
      dispatch_id: 'dispatch-1',
      workflow_status: 'analyzing',
      step_state: 'retry_scheduled',
      result_status: null,
      input_payload: {
        status: 'analyzing',
        alert: { summary: 'Image pull failed' },
      },
      result_payload: null,
      error_payload: {
        message: 'Timeout reading pod state.',
        retryable: true,
      },
      created_at: '2026-04-09T04:36:55Z',
      updated_at: '2026-04-09T04:37:10Z',
      started_at: '2026-04-09T04:36:56Z',
      finished_at: '2026-04-09T04:37:10Z',
    },
    {
      step_id: 'step-diagnosis',
      attempt: 2,
      incident_id: 'inc-42',
      dispatch_id: 'dispatch-2',
      workflow_status: 'analyzing',
      step_state: 'completed',
      result_status: 'completed',
      input_payload: {
        status: 'analyzing',
        alert: { summary: 'Image pull failed' },
      },
      result_payload: {
        summary: 'Image reference is invalid.',
        decision: 'execute',
      },
      error_payload: null,
      created_at: '2026-04-09T04:37:15Z',
      updated_at: '2026-04-09T04:37:35Z',
      started_at: '2026-04-09T04:37:15Z',
      finished_at: '2026-04-09T04:37:35Z',
    },
  ],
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
    expect(screen.queryByText('critical')).not.toBeInTheDocument()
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
        notification_email_recipients: ['oncall@example.com'],
      },
      loading: false,
      error: null,
    })

    render(<IncidentDetailModal incidentId="inc-42" onClose={vi.fn()} />)

    fireEvent.click(
      screen.getByRole('button', { name: /metadata & resources/i })
    )

    expect(screen.getByText('Email notifications')).toBeInTheDocument()
    expect(screen.getByText('oncall@example.com')).toBeInTheDocument()
  })

  it('keeps raw payloads hidden by default and exposes all attempts inside the stage panel', () => {
    useIncidentDetail.mockReturnValue({
      incident: {
        ...baseIncident,
        diagnosis_context:
          diagnosisStepWithAttempts.result_payload.diagnosis_context,
        steps: [diagnosisStepWithAttempts],
      },
      loading: false,
      error: null,
    })

    render(<IncidentDetailModal incidentId="inc-42" onClose={vi.fn()} />)

    expect(screen.queryByText('Technical details')).toBeInTheDocument()
    expect(
      screen.queryByText(/Timeout reading pod state/)
    ).not.toBeInTheDocument()
    expect(screen.queryByText('"decision": "execute"')).not.toBeInTheDocument()
    expect(screen.queryByText('Incident Steps')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /all attempts/i }))

    expect(screen.getByText('Attempt 1')).toBeInTheDocument()
    expect(screen.getByText('Attempt 2')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /attempt 1/i }))

    expect(
      screen.getAllByText(/Timeout reading pod state/).length
    ).toBeGreaterThan(0)
  })

  it('filters empty metadata labels when the metadata panel is expanded', () => {
    useIncidentDetail.mockReturnValue({
      incident: {
        ...baseIncident,
        grafana_metadata: {
          ...baseIncident.grafana_metadata,
          labels: {
            app: 'frontend',
            team: 'platform',
            environment: '',
            cluster: null,
          },
        },
      },
      loading: false,
      error: null,
    })

    render(<IncidentDetailModal incidentId="inc-42" onClose={vi.fn()} />)

    expect(screen.queryByText('Environment:')).not.toBeInTheDocument()

    fireEvent.click(
      screen.getByRole('button', { name: /metadata & resources/i })
    )

    expect(screen.getAllByText('frontend').length).toBeGreaterThan(0)
    expect(screen.getAllByText('platform').length).toBeGreaterThan(0)
    expect(screen.queryByText('environment')).not.toBeInTheDocument()
    expect(screen.queryByText('cluster')).not.toBeInTheDocument()
  })
})
