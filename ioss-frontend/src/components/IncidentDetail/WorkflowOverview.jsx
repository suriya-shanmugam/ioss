import React from 'react'
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  CircleDotDashed,
  CircleX,
  RotateCw,
} from 'lucide-react'
import {
  formatWorkflowLabel,
  getStageStatusLabel,
  getStageTone,
} from './workflowModel'

const StageIcon = ({ stageStatus }) => {
  const tone = getStageTone(stageStatus)

  if (stageStatus === 'completed') {
    return <CheckCircle2 size={18} className={tone.icon} />
  }

  if (stageStatus === 'failed') {
    return <CircleX size={18} className={tone.icon} />
  }

  if (stageStatus === 'active') {
    return <RotateCw size={18} className={`${tone.icon} animate-spin`} />
  }

  if (stageStatus === 'retry' || stageStatus === 'attention') {
    return <Activity size={18} className={tone.icon} />
  }

  return <CircleDotDashed size={18} className={tone.icon} />
}

const WorkflowOverview = ({ stages, selectedStageKey, onStageSelect }) => {
  return (
    <section className="mb-6">
      <div className="mb-3 flex items-center justify-between">
        <div>
          <h3 className="text-lg font-bold text-gray-900">Workflow Overview</h3>
          <p className="text-sm text-gray-500">
            Select a stage to inspect its current state, latest payloads, and
            full attempt history.
          </p>
        </div>
      </div>

      <div className="flex flex-col gap-3 lg:flex-row lg:items-stretch">
        {stages.map((stage, index) => {
          const tone = getStageTone(stage.stageStatus)
          const isSelected = selectedStageKey === stage.key

          return (
            <React.Fragment key={stage.key}>
              <button
                type="button"
                onClick={() => onStageSelect(stage.key)}
                className={`flex-1 rounded-xl border p-4 text-left transition-all ${tone.card} ${
                  isSelected
                    ? 'ring-2 ring-offset-2 ring-blue-400 shadow-md'
                    : 'hover:shadow-sm'
                }`}
              >
                <div className="mb-3 flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <StageIcon stageStatus={stage.stageStatus} />
                    <span className="text-base font-semibold text-gray-900">
                      {stage.label}
                    </span>
                  </div>
                  <span
                    className={`rounded-full border px-2 py-1 text-xs font-semibold ${tone.badge}`}
                  >
                    {getStageStatusLabel(stage.stageStatus)}
                  </span>
                </div>

                <p className="mb-3 text-sm font-medium text-gray-900">
                  {stage.summary}
                </p>

                <div className="flex flex-wrap gap-2 text-xs text-gray-600">
                  {stage.highlights.slice(0, 2).map((highlight) => (
                    <span
                      key={`${stage.key}-${highlight.label}`}
                      className="rounded-full bg-white/80 px-2 py-1"
                    >
                      <span className="font-semibold">
                        {formatWorkflowLabel(highlight.label)}:
                      </span>{' '}
                      {highlight.value}
                    </span>
                  ))}
                </div>
              </button>

              {index < stages.length - 1 && (
                <div className="hidden items-center justify-center lg:flex">
                  <div className={`rounded-full p-2 ${tone.arrow}`}>
                    <ArrowRight size={18} className="text-gray-600" />
                  </div>
                </div>
              )}
            </React.Fragment>
          )
        })}
      </div>
    </section>
  )
}

export default WorkflowOverview
