import React, { useState } from 'react'
import {
  ChevronDown,
  ChevronRight,
  FileCode2,
  History,
  Info,
} from 'lucide-react'
import Badge from '../UI/Badge'
import InsightItem from './InsightItem'
import ActionItem from './ActionItem'
import DiagnosisContext from './DiagnosisContext'
import {
  formatWorkflowLabel,
  getStageStatusLabel,
  getStageTone,
  summarizeAttempt,
} from './workflowModel'
import { formatDate } from '../../utils/dateFormatter'

const formatPayload = (payload) => JSON.stringify(payload, null, 2)

const AttemptPayloads = ({ attempt }) => (
  <div className="mt-3 space-y-3">
    {attempt.input_payload && (
      <div>
        <h5 className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
          Input
        </h5>
        <pre className="overflow-x-auto rounded-md bg-gray-50 p-3 text-xs text-gray-700">
          {formatPayload(attempt.input_payload)}
        </pre>
      </div>
    )}
    {attempt.result_payload && (
      <div>
        <h5 className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
          Result
        </h5>
        <pre className="overflow-x-auto rounded-md bg-green-50 p-3 text-xs text-gray-700">
          {formatPayload(attempt.result_payload)}
        </pre>
      </div>
    )}
    {attempt.error_payload && (
      <div>
        <h5 className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
          Error
        </h5>
        <pre className="overflow-x-auto rounded-md bg-red-50 p-3 text-xs text-gray-700">
          {formatPayload(attempt.error_payload)}
        </pre>
      </div>
    )}
  </div>
)

const TechnicalDetails = ({ stage }) => {
  const [detailsExpanded, setDetailsExpanded] = useState(false)

  const latestStep = stage.latestStep
  const latestAttempt = stage.latestAttempt

  return (
    <div className="rounded-xl border border-gray-200 bg-white">
      <button
        type="button"
        onClick={() => setDetailsExpanded((expanded) => !expanded)}
        className="flex w-full items-center justify-between px-4 py-3 text-left"
      >
        <div className="flex items-center gap-2">
          <FileCode2 size={18} className="text-slate-600" />
          <span className="font-semibold text-gray-900">Technical details</span>
        </div>
        {detailsExpanded ? (
          <ChevronDown size={16} className="text-gray-500" />
        ) : (
          <ChevronRight size={16} className="text-gray-500" />
        )}
      </button>

      {detailsExpanded && (
        <div className="border-t border-gray-200 px-4 py-4 space-y-5">
          {latestAttempt && (
            <div>
              <h4 className="mb-2 text-sm font-semibold text-gray-900">
                Latest attempt
              </h4>
              <div className="rounded-lg border border-gray-200 bg-slate-50 p-3">
                <div className="mb-3 flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-gray-900">
                    Attempt {latestAttempt.attempt}
                  </span>
                  <Badge variant={latestAttempt.step_state}>
                    {formatWorkflowLabel(latestAttempt.step_state)}
                  </Badge>
                  {latestAttempt.result_status && (
                    <Badge variant={latestAttempt.result_status}>
                      {latestAttempt.result_status}
                    </Badge>
                  )}
                </div>
                <div className="grid gap-2 text-sm text-gray-600 md:grid-cols-2">
                  <span>Dispatch: {latestAttempt.dispatch_id}</span>
                  <span>Created: {formatDate(latestAttempt.created_at)}</span>
                  {latestAttempt.started_at && (
                    <span>Started: {formatDate(latestAttempt.started_at)}</span>
                  )}
                  {latestAttempt.finished_at && (
                    <span>
                      Finished: {formatDate(latestAttempt.finished_at)}
                    </span>
                  )}
                  {latestAttempt.claimed_until && (
                    <span>
                      Lease until: {formatDate(latestAttempt.claimed_until)}
                    </span>
                  )}
                  {latestAttempt.langfuse_trace_url && (
                    <a
                      href={latestAttempt.langfuse_trace_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="font-semibold text-blue-600 hover:text-blue-800 hover:underline"
                    >
                      Open Langfuse trace
                    </a>
                  )}
                </div>
                <AttemptPayloads attempt={latestAttempt} />
              </div>
            </div>
          )}

          {latestStep && (
            <div>
              <h4 className="mb-2 text-sm font-semibold text-gray-900">
                Current step record
              </h4>
              <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
                <div className="mb-3 flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs text-gray-700">
                    {latestStep.step_id}
                  </span>
                  <Badge variant={latestStep.state}>
                    {formatWorkflowLabel(latestStep.state)}
                  </Badge>
                  {latestStep.actor_type && (
                    <Badge variant="default">
                      {formatWorkflowLabel(latestStep.actor_type)}
                    </Badge>
                  )}
                </div>
                <div className="grid gap-2 text-sm text-gray-600 md:grid-cols-2">
                  <span>Created: {formatDate(latestStep.created_at)}</span>
                  {latestStep.updated_at && (
                    <span>Updated: {formatDate(latestStep.updated_at)}</span>
                  )}
                  {latestStep.claimed_until && (
                    <span>
                      Claimed until: {formatDate(latestStep.claimed_until)}
                    </span>
                  )}
                  {latestStep.next_run_at && (
                    <span>Next run: {formatDate(latestStep.next_run_at)}</span>
                  )}
                </div>

                <div className="mt-4 space-y-3">
                  {latestStep.input_payload && (
                    <div>
                      <h5 className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
                        Input
                      </h5>
                      <pre className="overflow-x-auto rounded-md bg-white p-3 text-xs text-gray-700">
                        {formatPayload(latestStep.input_payload)}
                      </pre>
                    </div>
                  )}
                  {latestStep.payload && (
                    <div>
                      <h5 className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
                        Payload
                      </h5>
                      <pre className="overflow-x-auto rounded-md bg-white p-3 text-xs text-gray-700">
                        {formatPayload(latestStep.payload)}
                      </pre>
                    </div>
                  )}
                  {latestStep.result_payload && (
                    <div>
                      <h5 className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
                        Result
                      </h5>
                      <pre className="overflow-x-auto rounded-md bg-green-50 p-3 text-xs text-gray-700">
                        {formatPayload(latestStep.result_payload)}
                      </pre>
                    </div>
                  )}
                  {latestStep.error_payload && (
                    <div>
                      <h5 className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
                        Error
                      </h5>
                      <pre className="overflow-x-auto rounded-md bg-red-50 p-3 text-xs text-gray-700">
                        {formatPayload(latestStep.error_payload)}
                      </pre>
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

const AttemptHistory = ({ stage }) => {
  const [historyExpanded, setHistoryExpanded] = useState(false)
  const [expandedAttempts, setExpandedAttempts] = useState({})

  const toggleAttempt = (attemptKey) => {
    setExpandedAttempts((current) => ({
      ...current,
      [attemptKey]: !current[attemptKey],
    }))
  }

  return (
    <div className="rounded-xl border border-gray-200 bg-white">
      <button
        type="button"
        onClick={() => setHistoryExpanded((expanded) => !expanded)}
        className="flex w-full items-center justify-between px-4 py-3 text-left"
      >
        <div className="flex items-center gap-2">
          <History size={18} className="text-slate-600" />
          <span className="font-semibold text-gray-900">All attempts</span>
          <span className="text-sm text-gray-500">
            ({stage.attempts.length})
          </span>
        </div>
        {historyExpanded ? (
          <ChevronDown size={16} className="text-gray-500" />
        ) : (
          <ChevronRight size={16} className="text-gray-500" />
        )}
      </button>

      {historyExpanded && (
        <div className="border-t border-gray-200 px-4 py-4">
          {stage.attempts.length > 0 ? (
            <div className="space-y-3">
              {stage.attempts.map((attempt) => {
                const attemptKey = `${attempt.step_id}-${attempt.attempt}`
                const isExpanded = Boolean(expandedAttempts[attemptKey])

                return (
                  <div
                    key={attemptKey}
                    className="rounded-lg border border-gray-200 bg-gray-50"
                  >
                    <button
                      type="button"
                      onClick={() => toggleAttempt(attemptKey)}
                      className="flex w-full items-start justify-between gap-3 px-3 py-3 text-left"
                    >
                      <div>
                        <div className="mb-2 flex flex-wrap items-center gap-2">
                          <span className="font-semibold text-gray-900">
                            Attempt {attempt.attempt}
                          </span>
                          <Badge variant={attempt.step_state}>
                            {formatWorkflowLabel(attempt.step_state)}
                          </Badge>
                          {attempt.result_status && (
                            <Badge variant={attempt.result_status}>
                              {attempt.result_status}
                            </Badge>
                          )}
                        </div>
                        <p className="text-sm text-gray-800">
                          {summarizeAttempt(stage, attempt)}
                        </p>
                        <div className="mt-2 flex flex-wrap gap-3 text-xs text-gray-500">
                          <span>Dispatch: {attempt.dispatch_id}</span>
                          <span>Created: {formatDate(attempt.created_at)}</span>
                          {attempt.started_at && (
                            <span>
                              Started: {formatDate(attempt.started_at)}
                            </span>
                          )}
                          {attempt.finished_at && (
                            <span>
                              Finished: {formatDate(attempt.finished_at)}
                            </span>
                          )}
                        </div>
                      </div>
                      {isExpanded ? (
                        <ChevronDown size={16} className="mt-1 text-gray-500" />
                      ) : (
                        <ChevronRight
                          size={16}
                          className="mt-1 text-gray-500"
                        />
                      )}
                    </button>

                    {isExpanded && (
                      <div className="border-t border-gray-200 px-3 py-3">
                        <AttemptPayloads attempt={attempt} />
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          ) : (
            <p className="text-sm text-gray-500">
              No attempts have been recorded for this stage yet.
            </p>
          )}
        </div>
      )}
    </div>
  )
}

const renderHighlightValue = (highlight) => {
  if (highlight.label === 'Next run') {
    return formatDate(highlight.value)
  }
  return highlight.value
}

const renderStageSpecificContent = ({ stage, incident }) => {
  if (stage.key === 'diagnosis') {
    const hasDiagnosisContent =
      Boolean(incident.diagnosis_context) || incident.insights?.length > 0

    return (
      <>
        <section>
          <h4 className="mb-3 text-lg font-bold text-gray-900">
            Diagnosis context
          </h4>
          {hasDiagnosisContent ? (
            <>
              <DiagnosisContext diagnosisContext={incident.diagnosis_context} />

              {incident.insights?.length > 0 && (
                <div>
                  <h5 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-500">
                    Supporting insights
                  </h5>
                  <div className="space-y-3">
                    {incident.insights.map((insight, index) => (
                      <InsightItem
                        key={index}
                        insight={insight}
                        index={index}
                      />
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="rounded-lg border border-dashed border-gray-300 bg-gray-50 p-4 text-sm text-gray-500">
              Diagnosis details will appear here when analysis produces context
              or insights.
            </div>
          )}
        </section>
      </>
    )
  }

  if (stage.key === 'execution') {
    return (
      <section>
        <h4 className="mb-3 text-lg font-bold text-gray-900">Actions taken</h4>
        {incident.actions?.length > 0 ? (
          <div>
            {incident.actions.map((action, index) => (
              <ActionItem
                key={index}
                action={action}
                index={index}
                isLast={index === incident.actions.length - 1}
              />
            ))}
          </div>
        ) : (
          <div className="rounded-lg border border-dashed border-gray-300 bg-gray-50 p-4 text-sm text-gray-500">
            No execution actions have been recorded yet.
          </div>
        )}
      </section>
    )
  }

  return (
    <>
      <section>
        <h4 className="mb-3 text-lg font-bold text-gray-900">
          Verification outcome
        </h4>
        <div className="rounded-lg border border-cyan-200 bg-cyan-50 p-4">
          <div className="mb-2 flex items-center gap-2">
            <Info size={16} className="text-cyan-700" />
            <h5 className="font-semibold text-cyan-900">Latest verification</h5>
          </div>
          <p className="text-sm text-cyan-900">
            {stage.latestStep?.result_payload?.summary ||
              (stage.stageStatus === 'active'
                ? 'Verification is currently evaluating service recovery.'
                : 'Verification has not produced a summary yet.')}
          </p>
        </div>
      </section>

      <section>
        <h4 className="mb-3 text-lg font-bold text-gray-900">
          Resolution summary
        </h4>
        {incident.resolution_summary ? (
          <div className="rounded-lg border-2 border-green-200 bg-green-50 p-4">
            <p className="text-gray-900">{incident.resolution_summary}</p>
          </div>
        ) : (
          <div className="rounded-lg border border-dashed border-gray-300 bg-gray-50 p-4 text-sm text-gray-500">
            A final resolution summary will appear here when verification
            resolves the incident.
          </div>
        )}
      </section>
    </>
  )
}

const StageDetailPanel = ({ incident, stage }) => {
  const tone = getStageTone(stage.stageStatus)

  return (
    <section className="mb-6 rounded-2xl border border-gray-200 bg-white shadow-sm">
      <div className="border-b border-gray-200 px-5 py-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="mb-2 flex flex-wrap items-center gap-2">
              <h3 className="text-xl font-bold text-gray-900">
                Stage Details: {stage.label}
              </h3>
              <span
                className={`rounded-full border px-2 py-1 text-xs font-semibold ${tone.badge}`}
              >
                {getStageStatusLabel(stage.stageStatus)}
              </span>
            </div>
            <p className="text-sm text-gray-600">{stage.summary}</p>
          </div>

          <div className="flex flex-wrap gap-2 text-xs text-gray-600">
            {stage.latestStep?.attempt != null &&
              stage.latestStep?.max_attempts != null && (
                <span className="rounded-full bg-gray-100 px-2 py-1">
                  Attempt {stage.latestStep.attempt} /{' '}
                  {stage.latestStep.max_attempts}
                </span>
              )}
            {stage.latestStep?.created_at && (
              <span className="rounded-full bg-gray-100 px-2 py-1">
                Created {formatDate(stage.latestStep.created_at)}
              </span>
            )}
            {stage.latestStep?.updated_at && (
              <span className="rounded-full bg-gray-100 px-2 py-1">
                Updated {formatDate(stage.latestStep.updated_at)}
              </span>
            )}
          </div>
        </div>
      </div>

      <div className="space-y-6 px-5 py-5">
        <div className={`rounded-xl border p-4 ${tone.card}`}>
          <p className="mb-2 text-sm font-semibold uppercase tracking-wide text-gray-700">
            Current summary
          </p>
          <p className="text-sm font-medium text-gray-900">{stage.summary}</p>
        </div>

        {stage.highlights.length > 0 && (
          <div>
            <h4 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-500">
              Key details
            </h4>
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
              {stage.highlights.map((highlight) => (
                <div
                  key={`${stage.key}-${highlight.label}`}
                  className="rounded-lg border border-gray-200 bg-gray-50 p-3"
                >
                  <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                    {highlight.label}
                  </p>
                  <p className="mt-1 text-sm font-medium text-gray-900">
                    {renderHighlightValue(highlight)}
                  </p>
                </div>
              ))}
            </div>
          </div>
        )}

        {renderStageSpecificContent({ stage, incident })}

        <div className="grid gap-4 xl:grid-cols-2">
          <TechnicalDetails key={`${stage.key}-tech`} stage={stage} />
          <AttemptHistory key={`${stage.key}-attempts`} stage={stage} />
        </div>
      </div>
    </section>
  )
}

export default StageDetailPanel
