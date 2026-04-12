import React, { useState } from 'react'
import {
  X,
  Lightbulb,
  Terminal,
  Loader2,
  ChevronDown,
  ChevronRight,
} from 'lucide-react'
import Badge from '../UI/Badge'
import InsightItem from './InsightItem'
import ActionItem from './ActionItem'
import ResolutionSummary from './ResolutionSummary'
import DiagnosisContext from './DiagnosisContext'
import LoadingSpinner from '../UI/LoadingSpinner'
import ErrorMessage from '../UI/ErrorMessage'
import { formatDate } from '../../utils/dateFormatter'
import { useIncidentDetail } from '../../hooks/useIncidents'
import { GRAFANA_BASE_URL } from '../../config/runtimeConfig'

const formatPayload = (payload) => JSON.stringify(payload, null, 2)
const formatLabel = (value) => value.replaceAll('_', ' ')

const IncidentDetailModal = ({ incidentId, onClose, refreshKey = 0 }) => {
  const { incident, loading, error } = useIncidentDetail(incidentId, refreshKey)
  const [stepsExpanded, setStepsExpanded] = useState(false)
  const [expandedAttempts, setExpandedAttempts] = useState({})

  const toggleAttempts = (stepId) => {
    setExpandedAttempts((current) => ({
      ...current,
      [stepId]: !current[stepId],
    }))
  }

  if (loading) {
    return (
      <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
        <div className="bg-white rounded-xl shadow-2xl p-8">
          <LoadingSpinner />
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
        <div className="bg-white rounded-xl shadow-2xl p-8 max-w-md">
          <ErrorMessage message={error} />
          <button
            onClick={onClose}
            className="mt-4 w-full px-4 py-2 bg-gray-600 text-white rounded-lg hover:bg-gray-700 transition-colors"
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
    insights,
    actions,
    resolution_summary,
    diagnosis_context,
    steps,
    created_at,
    updated_at,
    notification_email_recipients,
  } = incident
  const { annotations, labels } = grafana_metadata
  const alertUrl = grafana_metadata?.generatorURL

  let grafanaBaseUrl = GRAFANA_BASE_URL
  if (annotations?.dashboard) {
    try {
      grafanaBaseUrl = new URL(annotations.dashboard).origin
    } catch {
      grafanaBaseUrl = GRAFANA_BASE_URL
    }
  }
  const tempoUrl = grafanaBaseUrl
    ? `${grafanaBaseUrl}/explore?left=${encodeURIComponent(`["now-1h","now","Tempo",{"query":"${trace_id}"}]`)}`
    : null

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
      <div className="bg-gray-50 rounded-xl shadow-2xl max-w-5xl w-full max-h-[90vh] overflow-hidden flex flex-col">
        {/* Header */}
        <div className="bg-white border-b border-gray-200 p-6">
          <div className="flex items-start justify-between">
            <div className="flex-1">
              <div className="flex items-center gap-3 mb-2">
                <h2 className="text-2xl font-bold text-gray-900">
                  {annotations.summary}
                </h2>
                <Badge variant={severity}>{severity}</Badge>
                <Badge variant={status}>{status}</Badge>
              </div>
              <p className="text-gray-600 mb-3">{annotations.description}</p>
              <div className="flex flex-wrap gap-4 text-sm text-gray-500">
                <span>
                  ID: <span className="font-mono">{incident_id}</span>
                </span>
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
                    <span className="font-semibold">{alert_name}</span>
                  )}
                </span>
                <span>
                  App: <span className="font-semibold">{labels.app}</span>
                </span>
                <span>
                  Team: <span className="font-semibold">{labels.team}</span>
                </span>
                <span>
                  Environment:{' '}
                  <span className="font-semibold">{labels.environment}</span>
                </span>
                {notification_email_recipients &&
                  notification_email_recipients.length > 0 && (
                    <span>
                      Notified:{' '}
                      <span className="font-semibold">
                        {notification_email_recipients.join(', ')}
                      </span>
                    </span>
                  )}
                {trace_id && tempoUrl && (
                  <span>
                    Trace:{' '}
                    <a
                      href={tempoUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="font-mono text-blue-600 hover:text-blue-800 hover:underline"
                    >
                      {trace_id}
                    </a>
                  </span>
                )}
              </div>
            </div>
            <button
              onClick={onClose}
              className="ml-4 p-2 hover:bg-gray-100 rounded-lg transition-colors"
            >
              <X size={24} className="text-gray-500" />
            </button>
          </div>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto p-6">
          {/* Insights Section */}
          <DiagnosisContext diagnosisContext={diagnosis_context} />

          {insights && insights.length > 0 && (
            <section className="mb-8">
              <div className="flex items-center gap-2 mb-4">
                <Lightbulb className="text-yellow-600" size={24} />
                <h3 className="text-xl font-bold text-gray-900">Insights</h3>
              </div>
              <div className="space-y-3">
                {insights.map((insight, index) => (
                  <InsightItem key={index} insight={insight} index={index} />
                ))}
              </div>
            </section>
          )}

          {/* Actions Section */}
          {actions && actions.length > 0 && (
            <section className="mb-8">
              <div className="flex items-center gap-2 mb-4">
                <Terminal className="text-blue-600" size={24} />
                <h3 className="text-xl font-bold text-gray-900">
                  Actions Taken
                </h3>
              </div>
              <div>
                {actions.map((action, index) => (
                  <ActionItem
                    key={index}
                    action={action}
                    index={index}
                    isLast={index === actions.length - 1}
                  />
                ))}
              </div>
            </section>
          )}

          {/* Resolution Summary */}
          <ResolutionSummary summary={resolution_summary} />

          {/* Additional Labels */}
          <section className="mb-4">
            <h3 className="text-lg font-bold text-gray-900 mb-3">Labels</h3>
            <div className="bg-white rounded-lg border border-gray-200 p-4">
              <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                {Object.entries(labels).map(([key, value]) => (
                  <div key={key} className="text-sm">
                    <span className="text-gray-500 font-medium">{key}:</span>{' '}
                    <span className="text-gray-900">{value}</span>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Links */}
          {(annotations.runbook || annotations.dashboard) && (
            <section className="mb-4">
              <h3 className="text-lg font-bold text-gray-900 mb-3">
                Resources
              </h3>
              <div className="flex gap-3">
                {annotations.runbook && (
                  <a
                    href={annotations.runbook}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors text-sm font-medium"
                  >
                    📖 View Runbook
                  </a>
                )}
                {annotations.dashboard && (
                  <a
                    href={annotations.dashboard}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 transition-colors text-sm font-medium"
                  >
                    📊 View Dashboard
                  </a>
                )}
              </div>
            </section>
          )}

          {/* Timeline */}
          <div className="flex justify-between text-sm text-gray-500 pt-4 border-t border-gray-200">
            <span>Created: {formatDate(created_at)}</span>
            <span>Updated: {formatDate(updated_at)}</span>
          </div>

          {steps && steps.length > 0 && (
            <section className="mt-6">
              <button
                type="button"
                onClick={() => setStepsExpanded((expanded) => !expanded)}
                className="flex w-full items-center justify-between rounded-lg border border-gray-200 bg-white px-4 py-3 text-left hover:bg-gray-50 transition-colors"
              >
                <div className="flex items-center gap-2">
                  <Loader2 className="text-indigo-600" size={20} />
                  <h3 className="text-lg font-bold text-gray-900">
                    Incident Steps
                  </h3>
                  <span className="text-sm text-gray-500">
                    ({steps.length})
                  </span>
                </div>
                {stepsExpanded ? (
                  <ChevronDown className="text-gray-500" size={18} />
                ) : (
                  <ChevronRight className="text-gray-500" size={18} />
                )}
              </button>

              {stepsExpanded && (
                <div className="mt-4 space-y-4">
                  {steps.map((step) => (
                    <div
                      key={step.step_id}
                      className="bg-white rounded-lg border border-gray-200 p-4"
                    >
                      <div className="flex flex-wrap items-center gap-3 mb-3">
                        <span className="font-mono text-sm text-gray-900">
                          {step.step_id}
                        </span>
                        {step.kind && (
                          <Badge variant="default">
                            {formatLabel(step.kind)}
                          </Badge>
                        )}
                        {step.actor_type && (
                          <Badge variant="default">
                            {formatLabel(step.actor_type)}
                          </Badge>
                        )}
                        <Badge variant={step.state}>{step.state}</Badge>
                        {step.attempt != null && step.max_attempts != null && (
                          <span className="text-sm text-gray-500">
                            Attempt {step.attempt} / {step.max_attempts}
                          </span>
                        )}
                      </div>
                      <div className="grid gap-2 text-sm text-gray-600 mb-3 md:grid-cols-2">
                        <span>Created: {formatDate(step.created_at)}</span>
                        {step.updated_at && (
                          <span>Updated: {formatDate(step.updated_at)}</span>
                        )}
                        {step.claimed_until && (
                          <span>
                            Claimed Until: {formatDate(step.claimed_until)}
                          </span>
                        )}
                        {step.next_run_at && (
                          <span>Next Run: {formatDate(step.next_run_at)}</span>
                        )}
                      </div>
                      {step.attempts && step.attempts.length > 0 && (
                        <div className="mb-4 rounded-lg border border-gray-200 bg-gray-50">
                          <button
                            type="button"
                            onClick={() => toggleAttempts(step.step_id)}
                            className="flex w-full items-center justify-between px-3 py-2 text-left"
                          >
                            <div className="flex items-center gap-2">
                              <span className="text-sm font-semibold text-gray-900">
                                Attempt History
                              </span>
                              <span className="text-xs text-gray-500">
                                ({step.attempts.length})
                              </span>
                            </div>
                            {expandedAttempts[step.step_id] ? (
                              <ChevronDown
                                className="text-gray-500"
                                size={16}
                              />
                            ) : (
                              <ChevronRight
                                className="text-gray-500"
                                size={16}
                              />
                            )}
                          </button>
                          {expandedAttempts[step.step_id] && (
                            <div className="border-t border-gray-200 px-3 py-3 space-y-3">
                              {step.attempts.map((attempt) => (
                                <div
                                  key={`${attempt.step_id}-${attempt.attempt}`}
                                  className="rounded-md border border-gray-200 bg-white p-3"
                                >
                                  <div className="mb-2 flex flex-wrap items-center gap-2">
                                    <span className="text-sm font-semibold text-gray-900">
                                      Attempt {attempt.attempt}
                                    </span>
                                    <Badge variant={attempt.step_state}>
                                      {formatLabel(attempt.step_state)}
                                    </Badge>
                                    {attempt.result_status && (
                                      <Badge variant={attempt.result_status}>
                                        {attempt.result_status}
                                      </Badge>
                                    )}
                                  </div>
                                  <div className="mb-3 grid gap-2 text-sm text-gray-600 md:grid-cols-2">
                                    <span>
                                      Stage:{' '}
                                      {formatLabel(attempt.workflow_status)}
                                    </span>
                                    <span>
                                      Dispatch:{' '}
                                      <span className="font-mono text-xs">
                                        {attempt.dispatch_id}
                                      </span>
                                    </span>
                                    {attempt.langfuse_trace_id && (
                                      <span>
                                        Langfuse ID:{' '}
                                        <span className="font-mono text-xs">
                                          {attempt.langfuse_trace_id}
                                        </span>
                                      </span>
                                    )}
                                    <span>
                                      Created: {formatDate(attempt.created_at)}
                                    </span>
                                    {attempt.started_at && (
                                      <span>
                                        Started:{' '}
                                        {formatDate(attempt.started_at)}
                                      </span>
                                    )}
                                    {attempt.finished_at && (
                                      <span>
                                        Finished:{' '}
                                        {formatDate(attempt.finished_at)}
                                      </span>
                                    )}
                                    {attempt.claimed_until && (
                                      <span>
                                        Lease Until:{' '}
                                        {formatDate(attempt.claimed_until)}
                                      </span>
                                    )}
                                    {attempt.langfuse_trace_url && (
                                      <span>
                                        Langfuse Trace:{' '}
                                        <a
                                          href={attempt.langfuse_trace_url}
                                          target="_blank"
                                          rel="noopener noreferrer"
                                          className="font-semibold text-blue-600 hover:text-blue-800 hover:underline"
                                        >
                                          Open trace
                                        </a>
                                      </span>
                                    )}
                                  </div>
                                  <div className="space-y-3">
                                    <div>
                                      <h4 className="mb-1 text-sm font-semibold text-gray-900">
                                        Input
                                      </h4>
                                      <pre className="overflow-x-auto rounded-md bg-gray-50 p-3 text-xs text-gray-700">
                                        {formatPayload(attempt.input_payload)}
                                      </pre>
                                    </div>
                                    {attempt.result_payload && (
                                      <div>
                                        <h4 className="mb-1 text-sm font-semibold text-gray-900">
                                          Result
                                        </h4>
                                        <pre className="overflow-x-auto rounded-md bg-green-50 p-3 text-xs text-gray-700">
                                          {formatPayload(
                                            attempt.result_payload
                                          )}
                                        </pre>
                                      </div>
                                    )}
                                    {attempt.error_payload && (
                                      <div>
                                        <h4 className="mb-1 text-sm font-semibold text-gray-900">
                                          Error
                                        </h4>
                                        <pre className="overflow-x-auto rounded-md bg-red-50 p-3 text-xs text-gray-700">
                                          {formatPayload(attempt.error_payload)}
                                        </pre>
                                      </div>
                                    )}
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                      <div className="space-y-3">
                        {step.input_payload && (
                          <div>
                            <h4 className="text-sm font-semibold text-gray-900 mb-1">
                              Input
                            </h4>
                            <pre className="bg-gray-50 rounded-md p-3 text-xs text-gray-700 overflow-x-auto">
                              {formatPayload(step.input_payload)}
                            </pre>
                          </div>
                        )}
                        {step.payload && (
                          <div>
                            <h4 className="text-sm font-semibold text-gray-900 mb-1">
                              Payload
                            </h4>
                            <pre className="bg-gray-50 rounded-md p-3 text-xs text-gray-700 overflow-x-auto">
                              {formatPayload(step.payload)}
                            </pre>
                          </div>
                        )}
                        {step.result_payload && (
                          <div>
                            <h4 className="text-sm font-semibold text-gray-900 mb-1">
                              Result
                            </h4>
                            <pre className="bg-green-50 rounded-md p-3 text-xs text-gray-700 overflow-x-auto">
                              {formatPayload(step.result_payload)}
                            </pre>
                          </div>
                        )}
                        {step.error_payload && (
                          <div>
                            <h4 className="text-sm font-semibold text-gray-900 mb-1">
                              Error
                            </h4>
                            <pre className="bg-red-50 rounded-md p-3 text-xs text-gray-700 overflow-x-auto">
                              {formatPayload(step.error_payload)}
                            </pre>
                          </div>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}
        </div>
      </div>
    </div>
  )
}

export default IncidentDetailModal
