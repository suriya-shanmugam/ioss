import React from 'react'
import { Stethoscope } from 'lucide-react'
import InsightMarkdown from './InsightMarkdown'
import Badge from '../UI/Badge'

const formatLabel = (value) =>
  String(value || '')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (match) => match.toUpperCase())

const DiagnosisContext = ({ diagnosisContext }) => {
  if (!diagnosisContext) {
    return null
  }

  const { incident_summary, scope, hypothesis, evidence, candidate_targets } =
    diagnosisContext

  return (
    <section className="mb-8">
      <div className="mb-4 flex items-center gap-2">
        <Stethoscope className="text-rose-700" size={24} />
        <h3 className="text-xl font-bold text-gray-900">Diagnosis Context</h3>
      </div>

      <div className="rounded-xl border-2 border-rose-200 bg-rose-50 p-5">
        <div className="mb-5">
          <p className="text-sm font-semibold uppercase tracking-wide text-rose-900">
            Incident Summary
          </p>
          <p className="mt-1 text-gray-900">{incident_summary}</p>
        </div>

        {scope && (
          <div className="mb-5">
            <p className="text-sm font-semibold uppercase tracking-wide text-rose-900">
              Scope
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              {scope.namespace && (
                <Badge variant="default">{scope.namespace}</Badge>
              )}
              {scope.service && (
                <Badge variant="default">{scope.service}</Badge>
              )}
              {scope.workload_kind && (
                <Badge variant="default">{scope.workload_kind}</Badge>
              )}
              {scope.workload_name && (
                <Badge variant="default">{scope.workload_name}</Badge>
              )}
              {scope.cluster && (
                <Badge variant="default">{scope.cluster}</Badge>
              )}
            </div>
          </div>
        )}

        {hypothesis && (
          <div className="mb-5">
            <div className="mb-2 flex flex-wrap items-center gap-2">
              <p className="text-sm font-semibold uppercase tracking-wide text-rose-900">
                Hypothesis
              </p>
              {hypothesis.confidence && (
                <Badge variant="default">
                  {hypothesis.confidence} confidence
                </Badge>
              )}
              {hypothesis.category && (
                <Badge variant="default">
                  {formatLabel(hypothesis.category)}
                </Badge>
              )}
            </div>
            <InsightMarkdown emphasized>{hypothesis.statement}</InsightMarkdown>
          </div>
        )}

        {Array.isArray(evidence) && evidence.length > 0 && (
          <div className="mb-5">
            <p className="text-sm font-semibold uppercase tracking-wide text-rose-900">
              Evidence
            </p>
            <div className="mt-3 space-y-3">
              {evidence.map((item, index) => (
                <div
                  key={`${item.source}-${index}`}
                  className="rounded-lg border border-rose-200 bg-white/80 p-3"
                >
                  <div className="mb-1 flex items-center gap-2">
                    <Badge variant="default">{item.source}</Badge>
                  </div>
                  <InsightMarkdown>{item.summary}</InsightMarkdown>
                </div>
              ))}
            </div>
          </div>
        )}

        {candidate_targets && (
          <div>
            <p className="text-sm font-semibold uppercase tracking-wide text-rose-900">
              Candidate Targets
            </p>
            <div className="mt-2 space-y-2 text-sm text-gray-800">
              {candidate_targets.deployment_name && (
                <p>
                  <span className="font-semibold">Deployment:</span>{' '}
                  <span className="font-mono">
                    {candidate_targets.deployment_name}
                  </span>
                </p>
              )}
              {Array.isArray(candidate_targets.pod_names) &&
                candidate_targets.pod_names.length > 0 && (
                  <p>
                    <span className="font-semibold">Pods:</span>{' '}
                    <span className="font-mono break-all">
                      {candidate_targets.pod_names.join(', ')}
                    </span>
                  </p>
                )}
              {Array.isArray(candidate_targets.node_names) &&
                candidate_targets.node_names.length > 0 && (
                  <p>
                    <span className="font-semibold">Nodes:</span>{' '}
                    <span className="font-mono break-all">
                      {candidate_targets.node_names.join(', ')}
                    </span>
                  </p>
                )}
            </div>
          </div>
        )}
      </div>
    </section>
  )
}

export default DiagnosisContext
