import { describe, expect, it } from 'vitest'
import { buildWorkflowModel } from './workflowModel'

const baseIncident = {
  incident_id: 'inc-1',
  status: 'analyzing',
  workflow_cycle_count: 1,
  diagnosis_context: null,
  resolution_summary: '',
  steps: [],
}

describe('buildWorkflowModel', () => {
  it('recommends verification for resolved incidents', () => {
    const model = buildWorkflowModel({
      ...baseIncident,
      status: 'resolved',
      resolution_summary: 'Service healthy after restart.',
      steps: [
        {
          step_id: 'analysis-1',
          kind: 'analysis',
          state: 'completed',
          created_at: '2026-04-09T04:00:00Z',
          updated_at: '2026-04-09T04:01:00Z',
          result_payload: {
            summary: 'Image issue confirmed.',
            decision: 'execute',
          },
          attempts: [],
        },
        {
          step_id: 'execution-1',
          kind: 'execution',
          state: 'completed',
          created_at: '2026-04-09T04:02:00Z',
          updated_at: '2026-04-09T04:03:00Z',
          result_payload: { summary: 'Restart completed.', decision: 'verify' },
          attempts: [],
        },
        {
          step_id: 'verification-1',
          kind: 'verification',
          state: 'completed',
          created_at: '2026-04-09T04:04:00Z',
          updated_at: '2026-04-09T04:05:00Z',
          result_payload: {
            summary: 'Recovery confirmed.',
            decision: 'resolve',
          },
          attempts: [],
        },
      ],
    })

    expect(model.recommendedStageKey).toBe('verification')
    expect(
      model.stages.find((stage) => stage.key === 'verification')?.stageStatus
    ).toBe('completed')
  })

  it('marks the escalated stage based on the latest stage before escalation, not an older retry error', () => {
    const model = buildWorkflowModel({
      ...baseIncident,
      status: 'escalated',
      last_error: 'Requires manual review',
      steps: [
        {
          step_id: 'analysis-1',
          kind: 'analysis',
          state: 'completed',
          created_at: '2026-04-09T04:00:00Z',
          updated_at: '2026-04-09T04:03:00Z',
          result_payload: {
            summary: 'Diagnosis complete.',
            decision: 'execute',
          },
          attempts: [
            {
              step_id: 'analysis-1',
              attempt: 1,
              step_state: 'retry_scheduled',
              error_payload: {
                message: 'Transient timeout.',
                retryable: true,
              },
              created_at: '2026-04-09T04:01:00Z',
              updated_at: '2026-04-09T04:01:30Z',
            },
            {
              step_id: 'analysis-1',
              attempt: 2,
              step_state: 'completed',
              result_payload: {
                summary: 'Diagnosis complete.',
                decision: 'execute',
              },
              created_at: '2026-04-09T04:02:00Z',
              updated_at: '2026-04-09T04:03:00Z',
            },
          ],
        },
        {
          step_id: 'execution-1',
          kind: 'execution',
          state: 'in_progress',
          created_at: '2026-04-09T04:04:00Z',
          updated_at: '2026-04-09T04:06:00Z',
          attempts: [
            {
              step_id: 'execution-1',
              attempt: 1,
              step_state: 'in_progress',
              created_at: '2026-04-09T04:04:30Z',
              updated_at: '2026-04-09T04:06:00Z',
            },
          ],
        },
        {
          step_id: 'escalation-1',
          kind: 'escalation',
          state: 'completed',
          actor_type: 'system',
          payload: {
            reason: 'automation_escalated',
            detail: 'Requires manual review',
          },
          created_at: '2026-04-09T04:07:00Z',
          updated_at: '2026-04-09T04:07:00Z',
        },
      ],
    })

    expect(model.failureStageKey).toBe('execution')
    expect(model.recommendedStageKey).toBe('execution')
    expect(
      model.stages.find((stage) => stage.key === 'execution')?.stageStatus
    ).toBe('failed')
    expect(
      model.stages.find((stage) => stage.key === 'verification')?.stageStatus
    ).toBe('pending')
  })

  it('surfaces verification reanalysis as the active focus when verification is the current stage', () => {
    const model = buildWorkflowModel({
      ...baseIncident,
      status: 'verifying',
      workflow_cycle_count: 2,
      steps: [
        {
          step_id: 'analysis-1',
          kind: 'analysis',
          state: 'completed',
          created_at: '2026-04-09T04:00:00Z',
          updated_at: '2026-04-09T04:01:00Z',
          result_payload: {
            summary: 'Diagnosis complete.',
            decision: 'execute',
          },
          attempts: [],
        },
        {
          step_id: 'execution-1',
          kind: 'execution',
          state: 'completed',
          created_at: '2026-04-09T04:02:00Z',
          updated_at: '2026-04-09T04:03:00Z',
          result_payload: { summary: 'Restart complete.', decision: 'verify' },
          attempts: [],
        },
        {
          step_id: 'verification-1',
          kind: 'verification',
          state: 'completed',
          created_at: '2026-04-09T04:04:00Z',
          updated_at: '2026-04-09T04:05:00Z',
          result_payload: {
            summary: 'Issue persists after restart.',
            decision: 'reanalyze',
          },
          attempts: [],
        },
      ],
    })

    expect(model.currentStageKey).toBe('verification')
    expect(model.recommendedStageKey).toBe('verification')
    expect(
      model.stages.find((stage) => stage.key === 'verification')?.summary
    ).toContain('Issue persists after restart.')
  })
})
