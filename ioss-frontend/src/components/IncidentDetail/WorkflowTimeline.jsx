import React, { useState } from 'react'
import { ChevronDown, ChevronRight, Clock3, Workflow } from 'lucide-react'
import Badge from '../UI/Badge'
import { formatDate } from '../../utils/dateFormatter'
import { formatWorkflowLabel } from './workflowModel'

const WorkflowTimeline = ({ events }) => {
  const [expanded, setExpanded] = useState(false)

  return (
    <section className="mb-6 rounded-xl border border-gray-200 bg-white">
      <button
        type="button"
        onClick={() => setExpanded((open) => !open)}
        className="flex w-full items-center justify-between px-4 py-3 text-left"
      >
        <div className="flex items-center gap-2">
          <Workflow size={18} className="text-slate-600" />
          <span className="font-semibold text-gray-900">Workflow timeline</span>
          <span className="text-sm text-gray-500">({events.length})</span>
        </div>
        {expanded ? (
          <ChevronDown size={16} className="text-gray-500" />
        ) : (
          <ChevronRight size={16} className="text-gray-500" />
        )}
      </button>

      {expanded && (
        <div className="border-t border-gray-200 px-4 py-4">
          {events.length > 0 ? (
            <div className="space-y-3">
              {events.map((event, index) => (
                <div key={event.id} className="flex gap-3">
                  <div className="flex flex-col items-center">
                    <div className="flex h-8 w-8 items-center justify-center rounded-full bg-slate-100 text-slate-700">
                      <Clock3 size={14} />
                    </div>
                    {index < events.length - 1 && (
                      <div className="mt-2 h-full w-px bg-gray-200" />
                    )}
                  </div>

                  <div className="flex-1 rounded-lg border border-gray-200 bg-gray-50 p-3">
                    <div className="mb-2 flex flex-wrap items-center gap-2">
                      <p className="font-semibold text-gray-900">
                        {event.title}
                      </p>
                      <Badge variant={event.state}>
                        {formatWorkflowLabel(event.state)}
                      </Badge>
                      {event.stageLabel && (
                        <Badge variant="default">{event.stageLabel}</Badge>
                      )}
                    </div>
                    {event.description && (
                      <p className="mb-2 text-sm text-gray-700">
                        {event.description}
                      </p>
                    )}
                    {event.timestamp && (
                      <p className="text-xs text-gray-500">
                        {formatDate(event.timestamp)}
                      </p>
                    )}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-gray-500">
              No workflow events have been recorded yet.
            </p>
          )}
        </div>
      )}
    </section>
  )
}

export default WorkflowTimeline
