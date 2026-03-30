import React from 'react'
import { X, Lightbulb, Terminal, Loader2 } from 'lucide-react'
import Badge from '../UI/Badge'
import InsightItem from './InsightItem'
import ActionItem from './ActionItem'
import ResolutionSummary from './ResolutionSummary'
import LoadingSpinner from '../UI/LoadingSpinner'
import ErrorMessage from '../UI/ErrorMessage'
import { formatDate } from '../../utils/dateFormatter'
import { useIncidentDetail } from '../../hooks/useIncidents'

const IncidentDetailModal = ({ incidentId, onClose }) => {
  const { incident, loading, error } = useIncidentDetail(incidentId)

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
    grafana_metadata,
    insights,
    actions,
    resolution_summary,
    created_at,
    updated_at,
  } = incident
  const { annotations, labels } = grafana_metadata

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
                  App: <span className="font-semibold">{labels.app}</span>
                </span>
                <span>
                  Team: <span className="font-semibold">{labels.team}</span>
                </span>
                <span>
                  Environment:{' '}
                  <span className="font-semibold">{labels.environment}</span>
                </span>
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
        </div>
      </div>
    </div>
  )
}

export default IncidentDetailModal
