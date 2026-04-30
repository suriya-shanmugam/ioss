import React, { useState } from 'react'
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  CheckCircle2,
  X,
} from 'lucide-react'
import Badge from '../UI/Badge'
import LoadingSpinner from '../UI/LoadingSpinner'
import ErrorMessage from '../UI/ErrorMessage'
import { formatDate } from '../../utils/dateFormatter'
import { useIncidentDetail } from '../../hooks/useIncidents'
import { GRAFANA_BASE_URL } from '../../config/runtimeConfig'
import WorkflowOverview from './WorkflowOverview'
import StageDetailPanel from './StageDetailPanel'
import WorkflowTimeline from './WorkflowTimeline'
import { buildWorkflowModel, formatWorkflowLabel } from './workflowModel'

const hasValue = (value) =>
  value !== null && value !== undefined && String(value).trim() !== ''

const MetadataPanel = ({
  labels,
  annotations,
  traceId,
  tempoUrl,
  notificationEmailRecipients,
  notificationSlackChannels,
  workflowCycleCount,
}) => {
  const [expanded, setExpanded] = useState(false)
  const filteredLabels = Object.entries(labels || {}).filter(([, value]) =>
    hasValue(value)
  )

  return (
    <section className="rounded-xl border border-gray-200 bg-white">
      <button
        type="button"
        onClick={() => setExpanded((open) => !open)}
        className="flex w-full items-center justify-between px-4 py-3 text-left"
      >
        <div>
          <h3 className="font-semibold text-gray-900">Metadata & resources</h3>
          <p className="text-sm text-gray-500">
            Labels, notifications, trace links, and supporting resources.
          </p>
        </div>
        {expanded ? (
          <ChevronDown size={16} className="text-gray-500" />
        ) : (
          <ChevronRight size={16} className="text-gray-500" />
        )}
      </button>

      {expanded && (
        <div className="space-y-5 border-t border-gray-200 px-4 py-4">
          {(annotations?.runbook || annotations?.dashboard || tempoUrl) && (
            <div>
              <h4 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-500">
                Resources
              </h4>
              <div className="flex flex-wrap gap-3">
                {annotations?.runbook && (
                  <a
                    href={annotations.runbook}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-blue-700"
                  >
                    View runbook
                  </a>
                )}
                {annotations?.dashboard && (
                  <a
                    href={annotations.dashboard}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="rounded-lg bg-green-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-green-700"
                  >
                    View dashboard
                  </a>
                )}
                {traceId && tempoUrl && (
                  <a
                    href={tempoUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="rounded-lg bg-slate-800 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-slate-900"
                  >
                    Open trace
                  </a>
                )}
              </div>
            </div>
          )}

          {(notificationEmailRecipients?.length > 0 ||
            notificationSlackChannels?.length > 0 ||
            workflowCycleCount) && (
            <div>
              <h4 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-500">
                Workflow metadata
              </h4>
              <div className="grid gap-3 md:grid-cols-2">
                {workflowCycleCount && (
                  <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
                    <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                      Workflow cycle
                    </p>
                    <p className="mt-1 text-sm font-medium text-gray-900">
                      {workflowCycleCount}
                    </p>
                  </div>
                )}
                {notificationEmailRecipients?.length > 0 && (
                  <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
                    <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                      Email notifications
                    </p>
                    <p className="mt-1 text-sm font-medium text-gray-900">
                      {notificationEmailRecipients.join(', ')}
                    </p>
                  </div>
                )}
                {notificationSlackChannels?.length > 0 && (
                  <div className="rounded-lg border border-gray-200 bg-gray-50 p-3 md:col-span-2">
                    <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                      Slack channels
                    </p>
                    <p className="mt-1 text-sm font-medium text-gray-900">
                      {notificationSlackChannels.join(', ')}
                    </p>
                  </div>
                )}
              </div>
            </div>
          )}

          {filteredLabels.length > 0 && (
            <div>
              <h4 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-500">
                Labels
              </h4>
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                {filteredLabels.map(([key, value]) => (
                  <div
                    key={key}
                    className="rounded-lg border border-gray-200 bg-gray-50 p-3 text-sm"
                  >
                    <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                      {key}
                    </p>
                    <p className="mt-1 break-words font-medium text-gray-900">
                      {String(value)}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

const buildStatusBanner = ({ incident, workflow, selectedStage }) => {
  const stageLabel = selectedStage?.label || 'Workflow'
  const failureStage = workflow.stages.find(
    (stage) => stage.key === workflow.failureStageKey
  )
  const failureLabel = failureStage?.label || stageLabel
  const fallbackMessage = selectedStage?.summary || 'Workflow status updated.'

  if (incident.status === 'resolved') {
    return {
      tone: 'border-green-200 bg-green-50 text-green-900',
      icon: <CheckCircle2 size={18} className="text-green-700" />,
      title: 'Resolved',
      message:
        incident.resolution_summary ||
        workflow.stages.find((stage) => stage.key === 'verification')
          ?.summary ||
        fallbackMessage,
    }
  }

  if (incident.status === 'escalated') {
    return {
      tone: 'border-orange-200 bg-orange-50 text-orange-900',
      icon: <AlertTriangle size={18} className="text-orange-700" />,
      title: `Escalated during ${failureLabel}`,
      message: incident.last_error || failureStage?.summary || fallbackMessage,
    }
  }

  if (incident.status === 'failed') {
    return {
      tone: 'border-red-200 bg-red-50 text-red-900',
      icon: <AlertTriangle size={18} className="text-red-700" />,
      title: `Failed during ${failureLabel}`,
      message: incident.last_error || failureStage?.summary || fallbackMessage,
    }
  }

  return {
    tone: 'border-blue-200 bg-blue-50 text-blue-900',
    icon: (
      <Badge variant={incident.status}>
        {formatWorkflowLabel(incident.status)}
      </Badge>
    ),
    title: `Currently in ${stageLabel}`,
    message:
      incident.last_step_summary || selectedStage?.summary || fallbackMessage,
  }
}

const IncidentDetailModal = ({ incidentId, onClose, refreshKey = 0 }) => {
  const { incident, loading, error } = useIncidentDetail(incidentId, refreshKey)
  const [selectedStageByIncident, setSelectedStageByIncident] = useState({})
  const workflow = buildWorkflowModel(incident)
  const selectedStageKey =
    selectedStageByIncident[incidentId] || workflow.recommendedStageKey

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
          <ErrorMessage message={error} />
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

  if (!incident) {
    return null
  }

  const {
    incident_id,
    status,
    severity,
    alert_name,
    trace_id,
    grafana_metadata,
    created_at,
    updated_at,
    notification_email_recipients,
    notification_slack_channels,
    workflow_cycle_count,
  } = incident
  const { annotations = {}, labels = {} } = grafana_metadata || {}
  const alertUrl = grafana_metadata?.generatorURL

  let grafanaBaseUrl = GRAFANA_BASE_URL
  if (annotations.dashboard) {
    try {
      grafanaBaseUrl = new URL(annotations.dashboard).origin
    } catch {
      grafanaBaseUrl = GRAFANA_BASE_URL
    }
  }

  const tempoUrl = trace_id
    ? `${grafanaBaseUrl}/explore?left=${encodeURIComponent(`["now-1h","now","Tempo",{"query":"${trace_id}"}]`)}`
    : null

  const selectedStage =
    workflow.stages.find((stage) => stage.key === selectedStageKey) ||
    workflow.stages.find(
      (stage) => stage.key === workflow.recommendedStageKey
    ) ||
    workflow.stages[0]

  const statusBanner = buildStatusBanner({
    incident,
    workflow,
    selectedStage,
  })

  const headerDetails = [
    { label: 'ID', value: incident_id, monospace: true },
    { label: 'App', value: labels.app },
    { label: 'Team', value: labels.team },
    { label: 'Environment', value: labels.environment },
  ].filter((item) => hasValue(item.value))

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black bg-opacity-50 p-4">
      <div className="flex max-h-[90vh] w-full max-w-6xl flex-col overflow-hidden rounded-xl bg-gray-50 shadow-2xl">
        <div className="border-b border-gray-200 bg-white p-6">
          <div className="flex items-start justify-between gap-4">
            <div className="flex-1">
              <div className="mb-2 flex flex-wrap items-center gap-3">
                <h2 className="text-2xl font-bold text-gray-900">
                  {annotations.summary || alert_name}
                </h2>
                <Badge variant={severity}>{severity}</Badge>
                <Badge variant={status}>{status}</Badge>
              </div>

              {hasValue(annotations.description) && (
                <p className="mb-3 text-gray-600">{annotations.description}</p>
              )}

              <div className="flex flex-wrap gap-4 text-sm text-gray-500">
                <span>
                  Alert:{' '}
                  {alertUrl ? (
                    <a
                      href={alertUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="font-semibold text-blue-600 hover:text-blue-800 hover:underline"
                    >
                      {alert_name}
                    </a>
                  ) : (
                    <span className="font-semibold text-gray-700">
                      {alert_name}
                    </span>
                  )}
                </span>

                {headerDetails.map((detail) => (
                  <span key={detail.label}>
                    {detail.label}:{' '}
                    <span
                      className={
                        detail.monospace
                          ? 'font-mono text-gray-700'
                          : 'font-semibold text-gray-700'
                      }
                    >
                      {detail.value}
                    </span>
                  </span>
                ))}

                <span>Created: {formatDate(created_at)}</span>
                <span>Updated: {formatDate(updated_at)}</span>
              </div>
            </div>

            <button
              onClick={onClose}
              className="rounded-lg p-2 transition-colors hover:bg-gray-100"
            >
              <X size={24} className="text-gray-500" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-6">
          <section
            className={`mb-6 rounded-xl border px-4 py-4 ${statusBanner.tone}`}
          >
            <div className="mb-2 flex items-center gap-2">
              {statusBanner.icon}
              <h3 className="font-semibold">{statusBanner.title}</h3>
            </div>
            <p className="text-sm">{statusBanner.message}</p>
          </section>

          <WorkflowOverview
            stages={workflow.stages}
            selectedStageKey={selectedStage.key}
            onStageSelect={(stageKey) =>
              setSelectedStageByIncident((current) => ({
                ...current,
                [incidentId]: stageKey,
              }))
            }
          />

          <StageDetailPanel incident={incident} stage={selectedStage} />

          <WorkflowTimeline events={workflow.timelineEvents} />

          <MetadataPanel
            labels={labels}
            annotations={annotations}
            traceId={trace_id}
            tempoUrl={tempoUrl}
            notificationEmailRecipients={notification_email_recipients}
            notificationSlackChannels={notification_slack_channels}
            workflowCycleCount={workflow_cycle_count}
          />
        </div>
      </div>
    </div>
  )
}

export default IncidentDetailModal
