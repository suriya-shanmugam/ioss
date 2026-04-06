import React, { useMemo, useState } from 'react'
import { ShieldAlert, CheckCircle2, XCircle } from 'lucide-react'
import apiService from '../../services/api'
import { formatDate } from '../../utils/dateFormatter'
import Badge from '../UI/Badge'
import ErrorMessage from '../UI/ErrorMessage'

const formatPayload = (payload) => JSON.stringify(payload, null, 2)

const RemediationPlan = ({ incident, onIncidentUpdate }) => {
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState(null)
  const [rejectionReason, setRejectionReason] = useState('')

  const remediation = incident?.remediation
  const planStep = useMemo(
    () =>
      incident?.steps?.find(
        (step) =>
          step.step_id === remediation?.plan_step_id &&
          step.kind === 'remediation_plan'
      ) || null,
    [incident?.steps, remediation?.plan_step_id]
  )

  if (!remediation || !planStep?.payload) {
    return null
  }

  const plan = planStep.payload
  const isPendingApproval =
    incident.status === 'pending_approval' && remediation.status === 'proposed'

  const handleApprove = async () => {
    try {
      setIsSubmitting(true)
      setError(null)
      const updated = await apiService.approveRemediation(
        incident.incident_id,
        remediation.plan_step_id
      )
      onIncidentUpdate(updated)
    } catch (err) {
      setError(err.message)
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleReject = async () => {
    if (!rejectionReason.trim()) {
      setError('A rejection reason is required.')
      return
    }

    try {
      setIsSubmitting(true)
      setError(null)
      const updated = await apiService.rejectRemediation(
        incident.incident_id,
        remediation.plan_step_id,
        rejectionReason.trim()
      )
      onIncidentUpdate(updated)
    } catch (err) {
      setError(err.message)
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <section className="mb-8">
      <div className="flex items-center gap-2 mb-4">
        <ShieldAlert className="text-violet-700" size={24} />
        <h3 className="text-xl font-bold text-gray-900">Remediation Plan</h3>
        <Badge variant={remediation.status}>{remediation.status}</Badge>
      </div>

      <div className="rounded-xl border-2 border-violet-200 bg-violet-50 p-5">
        <div className="mb-4">
          <h4 className="text-lg font-semibold text-gray-900">
            {plan.summary}
          </h4>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-gray-600">
            {remediation.approved_by && (
              <span>
                Approved by {remediation.approved_by}
                {remediation.approved_at
                  ? ` on ${formatDate(remediation.approved_at)}`
                  : ''}
              </span>
            )}
            {remediation.rejected_by && (
              <span>
                Rejected by {remediation.rejected_by}
                {remediation.rejected_at
                  ? ` on ${formatDate(remediation.rejected_at)}`
                  : ''}
              </span>
            )}
            {remediation.execution_step_id && (
              <span>Execution step {remediation.execution_step_id}</span>
            )}
          </div>
          {remediation.rejection_reason && (
            <p className="mt-2 text-sm text-red-700">
              Rejection reason: {remediation.rejection_reason}
            </p>
          )}
          {remediation.failure_reason && (
            <p className="mt-2 text-sm text-red-700">
              Failure reason: {remediation.failure_reason}
            </p>
          )}
        </div>

        {error && (
          <ErrorMessage message={error} title="Remediation Action Failed" />
        )}

        {plan.justification && (
          <div className="mb-4">
            <p className="text-sm font-semibold uppercase tracking-wide text-violet-900">
              Why This Is Recommended
            </p>
            <p className="mt-1 text-gray-800">{plan.justification}</p>
          </div>
        )}

        {plan.risk_summary && (
          <div className="mb-4">
            <p className="text-sm font-semibold uppercase tracking-wide text-violet-900">
              Risk Summary
            </p>
            <p className="mt-1 text-gray-800">{plan.risk_summary}</p>
          </div>
        )}

        {plan.consequence_if_rejected && (
          <div className="mb-4">
            <p className="text-sm font-semibold uppercase tracking-wide text-violet-900">
              Consequence If Rejected
            </p>
            <p className="mt-1 text-gray-800">{plan.consequence_if_rejected}</p>
          </div>
        )}

        {plan.execution_payload && (
          <div className="mb-4">
            <p className="text-sm font-semibold uppercase tracking-wide text-violet-900">
              Execution Payload
            </p>
            <pre className="mt-2 overflow-x-auto rounded-lg bg-white p-4 text-xs text-gray-800 border border-violet-200">
              {formatPayload(plan.execution_payload)}
            </pre>
          </div>
        )}

        {isPendingApproval && (
          <div className="border-t border-violet-200 pt-4">
            <label className="mb-2 block text-sm font-medium text-gray-700">
              Rejection reason
            </label>
            <textarea
              value={rejectionReason}
              onChange={(event) => setRejectionReason(event.target.value)}
              className="mb-4 min-h-24 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900 shadow-sm focus:border-violet-500 focus:outline-none focus:ring-2 focus:ring-violet-200"
              placeholder="Explain why this remediation should not be executed."
            />

            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                onClick={handleApprove}
                disabled={isSubmitting}
                className="inline-flex items-center gap-2 rounded-lg bg-green-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-green-700 disabled:cursor-not-allowed disabled:bg-gray-400"
              >
                <CheckCircle2 size={16} />
                {isSubmitting ? 'Submitting...' : 'Approve'}
              </button>
              <button
                type="button"
                onClick={handleReject}
                disabled={isSubmitting}
                className="inline-flex items-center gap-2 rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-red-700 disabled:cursor-not-allowed disabled:bg-gray-400"
              >
                <XCircle size={16} />
                {isSubmitting ? 'Submitting...' : 'Reject'}
              </button>
            </div>
          </div>
        )}
      </div>
    </section>
  )
}

export default RemediationPlan
