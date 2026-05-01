const STAGE_CONFIG = [
  {
    key: 'diagnosis',
    label: 'Diagnosis',
    kind: 'analysis',
    incidentStatus: 'analyzing',
  },
  {
    key: 'execution',
    label: 'Execution',
    kind: 'execution',
    incidentStatus: 'executing',
  },
  {
    key: 'verification',
    label: 'Verification',
    kind: 'verification',
    incidentStatus: 'verifying',
  },
]

const ACTIVE_STEP_STATES = new Set(['pending', 'queued', 'in_progress'])
const FAILURE_STEP_STATES = new Set(['failed', 'lease_expired', 'cancelled'])

const DECISION_LABELS = {
  execute: 'Move to execution',
  resolve: 'Resolved',
  escalate: 'Escalated',
  verify: 'Move to verification',
  reanalyze: 'Requested reanalysis',
}

const STAGE_INDEX = Object.fromEntries(
  STAGE_CONFIG.map((stage, index) => [stage.key, index])
)

const safeTimestamp = (value) => {
  const parsed = Date.parse(value || '')
  return Number.isNaN(parsed) ? 0 : parsed
}

const stepTimestamp = (step) =>
  Math.max(safeTimestamp(step?.updated_at), safeTimestamp(step?.created_at))

const attemptTimestamp = (attempt) =>
  Math.max(
    safeTimestamp(attempt?.updated_at),
    safeTimestamp(attempt?.finished_at),
    safeTimestamp(attempt?.started_at),
    safeTimestamp(attempt?.created_at)
  )

const stageActivityTimestamp = (stage) =>
  Math.max(
    stepTimestamp(stage?.latestStep),
    attemptTimestamp(stage?.latestAttempt)
  )

const kindToStageKey = (kind) => {
  if (kind === 'analysis') return 'diagnosis'
  if (kind === 'execution') return 'execution'
  if (kind === 'verification') return 'verification'
  return null
}

const statusToStageKey = (status) => {
  if (status === 'analyzing') return 'diagnosis'
  if (status === 'executing') return 'execution'
  if (status === 'verifying') return 'verification'
  return null
}

const titleCase = (value) =>
  String(value || '')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (character) => character.toUpperCase())

const summarizeDecision = (decision) => DECISION_LABELS[decision] || null

const buildAttemptSummary = (stage, attempt) => {
  const resultSummary = attempt?.result_payload?.summary
  const decisionSummary = summarizeDecision(attempt?.result_payload?.decision)
  const errorMessage = attempt?.error_payload?.message

  if (attempt?.step_state === 'completed') {
    return resultSummary || decisionSummary || `${stage.label} completed`
  }

  if (attempt?.step_state === 'retry_scheduled') {
    return errorMessage || `${stage.label} retry scheduled`
  }

  if (attempt?.step_state === 'failed') {
    return errorMessage || `${stage.label} failed`
  }

  if (attempt?.step_state === 'lease_expired') {
    return errorMessage || `${stage.label} lease expired`
  }

  if (attempt?.step_state === 'in_progress') {
    return `${stage.label} attempt ${attempt.attempt} is in progress`
  }

  if (attempt?.step_state === 'queued' || attempt?.step_state === 'pending') {
    return `${stage.label} is queued`
  }

  return resultSummary || errorMessage || `${stage.label} updated`
}

const buildTimelineEventForAttempt = (stage, attempt) => {
  const decision = attempt?.result_payload?.decision
  const summary =
    attempt?.result_payload?.summary || attempt?.error_payload?.message
  let title = `${stage.label} attempt ${attempt.attempt}`

  if (attempt?.step_state === 'completed') {
    if (decision === 'execute') {
      title = 'Diagnosis completed, moved to execution'
    } else if (decision === 'verify') {
      title = 'Execution completed, moved to verification'
    } else if (decision === 'resolve') {
      title = `${stage.label} resolved the incident`
    } else if (decision === 'reanalyze') {
      title = 'Verification requested reanalysis'
    } else if (decision === 'escalate') {
      title = `${stage.label} escalated the incident`
    } else {
      title = `${stage.label} attempt ${attempt.attempt} completed`
    }
  } else if (attempt?.step_state === 'retry_scheduled') {
    title = `${stage.label} retry scheduled`
  } else if (attempt?.step_state === 'failed') {
    title = `${stage.label} attempt ${attempt.attempt} failed`
  } else if (attempt?.step_state === 'lease_expired') {
    title = `${stage.label} attempt ${attempt.attempt} lease expired`
  } else if (attempt?.step_state === 'in_progress') {
    title = `${stage.label} attempt ${attempt.attempt} started`
  } else if (
    attempt?.step_state === 'queued' ||
    attempt?.step_state === 'pending'
  ) {
    title = `${stage.label} queued`
  }

  return {
    id: `${stage.key}-attempt-${attempt.step_id}-${attempt.attempt}`,
    kind: 'attempt',
    stageKey: stage.key,
    stageLabel: stage.label,
    state: attempt?.step_state || 'pending',
    title,
    description: summary || null,
    timestamp:
      attempt?.finished_at ||
      attempt?.started_at ||
      attempt?.updated_at ||
      attempt?.created_at,
    attempt,
  }
}

const buildTimelineEventForStep = (step) => {
  const stepLabel = titleCase(step.kind)
  const payload = step.payload || {}
  return {
    id: `event-${step.step_id}`,
    kind: step.kind,
    stageKey: kindToStageKey(step.kind),
    stageLabel: stepLabel,
    state: step.state || 'completed',
    title: `${stepLabel} event`,
    description: payload.detail || payload.reason || null,
    timestamp: step.updated_at || step.created_at,
    step,
  }
}

const inferEscalationStageKey = (stages, steps) => {
  const escalationSteps = (steps || [])
    .filter((step) => step.kind === 'escalation')
    .sort((left, right) => stepTimestamp(right) - stepTimestamp(left))

  const latestEscalation = escalationSteps[0]
  if (!latestEscalation) {
    return null
  }

  const escalationTimestamp = stepTimestamp(latestEscalation)
  const priorStage = [...stages]
    .filter((stage) => stage.latestStep)
    .map((stage) => ({
      stageKey: stage.key,
      timestamp: stageActivityTimestamp(stage),
    }))
    .filter(
      (item) => item.timestamp > 0 && item.timestamp <= escalationTimestamp
    )
    .sort((left, right) => right.timestamp - left.timestamp)[0]

  return priorStage?.stageKey || null
}

const getFailureStageKey = (stages, incidentStatus, steps) => {
  if (!['escalated', 'failed'].includes(incidentStatus)) {
    return null
  }

  if (incidentStatus === 'escalated') {
    const escalationStageKey = inferEscalationStageKey(stages, steps)
    if (escalationStageKey) {
      return escalationStageKey
    }
  }

  const candidates = []

  for (const stage of stages) {
    const { latestStep, attempts } = stage

    if (latestStep?.result_payload?.decision === 'escalate') {
      candidates.push({
        stageKey: stage.key,
        timestamp: stepTimestamp(latestStep),
      })
    }

    if (
      latestStep?.error_payload ||
      FAILURE_STEP_STATES.has(latestStep?.state)
    ) {
      candidates.push({
        stageKey: stage.key,
        timestamp: stepTimestamp(latestStep),
      })
    }

    attempts.forEach((attempt) => {
      if (
        attempt?.result_payload?.decision === 'escalate' ||
        attempt?.error_payload ||
        FAILURE_STEP_STATES.has(attempt?.step_state)
      ) {
        candidates.push({
          stageKey: stage.key,
          timestamp: attemptTimestamp(attempt),
        })
      }
    })
  }

  if (candidates.length === 0) {
    const lastStageWithData = [...stages]
      .filter((stage) => stage.latestStep)
      .sort(
        (left, right) =>
          stepTimestamp(right.latestStep) - stepTimestamp(left.latestStep)
      )[0]

    return lastStageWithData?.key || null
  }

  return candidates.sort((left, right) => right.timestamp - left.timestamp)[0]
    .stageKey
}

const buildStageStatus = ({
  stage,
  incidentStatus,
  currentStageKey,
  failureStageKey,
  latestStep,
}) => {
  if (failureStageKey === stage.key) {
    return 'failed'
  }

  if (currentStageKey === stage.key) {
    if (latestStep?.state === 'retry_scheduled') {
      return 'retry'
    }
    return 'active'
  }

  if (latestStep?.state === 'completed') {
    if (latestStep?.result_payload?.decision === 'reanalyze') {
      return 'attention'
    }
    return 'completed'
  }

  if (latestStep?.state === 'retry_scheduled') {
    return 'retry'
  }

  if (latestStep?.state && ACTIVE_STEP_STATES.has(latestStep.state)) {
    return 'attention'
  }

  if (latestStep?.state && FAILURE_STEP_STATES.has(latestStep.state)) {
    return 'failed'
  }

  if (incidentStatus === 'resolved' && latestStep) {
    return 'completed'
  }

  if (currentStageKey) {
    return STAGE_INDEX[stage.key] > STAGE_INDEX[currentStageKey]
      ? 'pending'
      : 'completed'
  }

  if (failureStageKey) {
    return STAGE_INDEX[stage.key] > STAGE_INDEX[failureStageKey]
      ? 'pending'
      : 'completed'
  }

  return 'pending'
}

const buildStageSummary = ({
  stage,
  incident,
  latestStep,
  latestAttempt,
  stageStatus,
}) => {
  const resultSummary = latestStep?.result_payload?.summary
  const latestDecision = latestStep?.result_payload?.decision
  const latestError =
    latestStep?.error_payload?.message || latestAttempt?.error_payload?.message

  if (stage.key === 'diagnosis') {
    return (
      resultSummary ||
      incident?.diagnosis_context?.incident_summary ||
      latestError ||
      (stageStatus === 'active'
        ? 'Diagnosis is actively evaluating the incident.'
        : 'Diagnosis has not started yet.')
    )
  }

  if (stage.key === 'execution') {
    return (
      resultSummary ||
      latestError ||
      (stageStatus === 'active'
        ? 'Execution is actively applying remediation.'
        : stageStatus === 'pending'
          ? 'Execution has not started yet.'
          : 'Execution is waiting for more data.')
    )
  }

  return (
    incident?.resolution_summary ||
    resultSummary ||
    latestError ||
    (latestDecision === 'reanalyze'
      ? 'Verification requested another diagnosis cycle.'
      : stageStatus === 'active'
        ? 'Verification is currently checking the outcome.'
        : 'Verification has not started yet.')
  )
}

const buildStageHighlights = ({
  stage,
  incident,
  latestStep,
  latestAttempt,
  attemptCount,
}) => {
  const highlights = []
  const decision = latestStep?.result_payload?.decision
  const errorMessage =
    latestStep?.error_payload?.message || latestAttempt?.error_payload?.message

  if (decision) {
    highlights.push({
      label: 'Decision',
      value: titleCase(decision),
    })
  }

  if (latestStep?.attempt != null && latestStep?.max_attempts != null) {
    highlights.push({
      label: 'Attempts',
      value: `${latestStep.attempt} / ${latestStep.max_attempts}`,
    })
  } else if (attemptCount > 0) {
    highlights.push({
      label: 'Attempts',
      value: String(attemptCount),
    })
  }

  if (latestStep?.next_run_at) {
    highlights.push({
      label: 'Next run',
      value: latestStep.next_run_at,
    })
  }

  if (errorMessage) {
    highlights.push({
      label: 'Error',
      value: errorMessage,
    })
  }

  if (
    stage.key === 'diagnosis' &&
    incident?.diagnosis_context?.hypothesis?.confidence
  ) {
    highlights.push({
      label: 'Confidence',
      value: titleCase(incident.diagnosis_context.hypothesis.confidence),
    })
  }

  if (stage.key === 'verification' && incident?.workflow_cycle_count) {
    highlights.push({
      label: 'Workflow cycle',
      value: String(incident.workflow_cycle_count),
    })
  }

  return highlights
}

const getRecommendedStageKey = ({
  incidentStatus,
  currentStageKey,
  failureStageKey,
  stages,
}) => {
  if (failureStageKey) {
    return failureStageKey
  }

  if (currentStageKey) {
    return currentStageKey
  }

  if (incidentStatus === 'resolved') {
    return 'verification'
  }

  const lastStageWithData = [...stages]
    .filter((stage) => stage.latestStep)
    .sort(
      (left, right) =>
        stepTimestamp(right.latestStep) - stepTimestamp(left.latestStep)
    )[0]

  return lastStageWithData?.key || 'diagnosis'
}

export const buildWorkflowModel = (incident) => {
  const steps = Array.isArray(incident?.steps) ? incident.steps : []
  const currentStageKey = statusToStageKey(incident?.status)

  const stages = STAGE_CONFIG.map((stage) => {
    const stageSteps = steps
      .filter((step) => kindToStageKey(step.kind) === stage.key)
      .sort((left, right) => stepTimestamp(left) - stepTimestamp(right))

    const attempts = stageSteps
      .flatMap((step) =>
        (step.attempts || []).map((attempt) => ({
          ...attempt,
          stageKey: stage.key,
          stepKind: step.kind,
          stepCreatedAt: step.created_at,
        }))
      )
      .sort((left, right) => attemptTimestamp(right) - attemptTimestamp(left))

    const latestStep = stageSteps[stageSteps.length - 1] || null
    const latestAttempt = attempts[0] || null

    return {
      ...stage,
      steps: stageSteps,
      attempts,
      latestStep,
      latestAttempt,
    }
  })

  const failureStageKey = getFailureStageKey(stages, incident?.status, steps)

  const stagesWithStatus = stages.map((stage) => {
    const stageStatus = buildStageStatus({
      stage,
      incidentStatus: incident?.status,
      currentStageKey,
      failureStageKey,
      latestStep: stage.latestStep,
    })

    return {
      ...stage,
      stageStatus,
      summary: buildStageSummary({
        stage,
        incident,
        latestStep: stage.latestStep,
        latestAttempt: stage.latestAttempt,
        stageStatus,
      }),
      highlights: buildStageHighlights({
        stage,
        incident,
        latestStep: stage.latestStep,
        latestAttempt: stage.latestAttempt,
        attemptCount: stage.attempts.length,
      }),
    }
  })

  const timelineEvents = steps
    .flatMap((step) => {
      const stageKey = kindToStageKey(step.kind)
      const stage = STAGE_CONFIG.find((item) => item.key === stageKey)

      if (!stage) {
        return [buildTimelineEventForStep(step)]
      }

      const attempts = (step.attempts || [])
        .slice()
        .sort((left, right) => attemptTimestamp(left) - attemptTimestamp(right))

      if (attempts.length === 0) {
        return [
          {
            id: `${step.step_id}-stage`,
            kind: 'step',
            stageKey: stage.key,
            stageLabel: stage.label,
            state: step.state || 'pending',
            title: `${stage.label} queued`,
            description: step.input_payload?.status
              ? `${titleCase(step.input_payload.status)} stage created`
              : null,
            timestamp: step.updated_at || step.created_at,
            step,
          },
        ]
      }

      return attempts.map((attempt) =>
        buildTimelineEventForAttempt(stage, attempt)
      )
    })
    .sort(
      (left, right) =>
        safeTimestamp(right.timestamp) - safeTimestamp(left.timestamp)
    )

  return {
    currentStageKey,
    failureStageKey,
    recommendedStageKey: getRecommendedStageKey({
      incidentStatus: incident?.status,
      currentStageKey,
      failureStageKey,
      stages: stagesWithStatus,
    }),
    stages: stagesWithStatus,
    timelineEvents,
  }
}

export const getStageTone = (stageStatus) => {
  if (stageStatus === 'completed') {
    return {
      badge: 'bg-green-100 text-green-800 border-green-200',
      card: 'border-green-300 bg-green-50',
      icon: 'text-green-600',
      arrow: 'bg-green-200',
    }
  }

  if (stageStatus === 'failed') {
    return {
      badge: 'bg-red-100 text-red-800 border-red-200',
      card: 'border-red-300 bg-red-50',
      icon: 'text-red-600',
      arrow: 'bg-red-200',
    }
  }

  if (stageStatus === 'active') {
    return {
      badge: 'bg-blue-100 text-blue-800 border-blue-200',
      card: 'border-blue-300 bg-blue-50',
      icon: 'text-blue-600',
      arrow: 'bg-blue-200',
    }
  }

  if (stageStatus === 'retry' || stageStatus === 'attention') {
    return {
      badge: 'bg-amber-100 text-amber-900 border-amber-200',
      card: 'border-amber-300 bg-amber-50',
      icon: 'text-amber-600',
      arrow: 'bg-amber-200',
    }
  }

  return {
    badge: 'bg-yellow-100 text-yellow-900 border-yellow-200',
    card: 'border-yellow-300 bg-yellow-50',
    icon: 'text-yellow-700',
    arrow: 'bg-yellow-200',
  }
}

export const getStageStatusLabel = (stageStatus) => {
  if (stageStatus === 'completed') return 'Completed'
  if (stageStatus === 'failed') return 'Failed'
  if (stageStatus === 'active') return 'In progress'
  if (stageStatus === 'retry') return 'Retry scheduled'
  if (stageStatus === 'attention') return 'Needs attention'
  return 'Not started'
}

export const formatWorkflowLabel = titleCase

export const summarizeAttempt = buildAttemptSummary
