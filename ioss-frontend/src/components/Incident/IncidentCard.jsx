import React from 'react'
import { CheckCircle, AlertTriangle, Clock, ChevronRight } from 'lucide-react'
import Badge from '../UI/Badge'
import { formatShortDate } from '../../utils/dateFormatter'

const IncidentCard = ({ incident, onClick }) => {
  const { incident_id, status, severity, grafana_metadata, created_at } =
    incident
  const { annotations, labels } = grafana_metadata

  const statusIcon = {
    resolved: <CheckCircle className="text-green-600" size={18} />,
    unresolved: <AlertTriangle className="text-red-600" size={18} />,
    inprogress: <Clock className="text-blue-600" size={18} />,
  }

  return (
    <div
      onClick={onClick}
      className="bg-white rounded-lg border border-gray-200 p-4 hover:shadow-md hover:border-blue-300 transition-all cursor-pointer"
    >
      <div className="flex items-start justify-between">
        <div className="flex items-start gap-3 flex-1">
          {statusIcon[status]}
          <div className="flex-1">
            <div className="flex items-center gap-2 mb-1">
              <h3 className="font-semibold text-gray-900">
                {annotations.summary}
              </h3>
              <ChevronRight size={16} className="text-gray-400" />
            </div>
            <p className="text-sm text-gray-600 mb-2">
              {annotations.description}
            </p>
            <div className="flex flex-wrap gap-2 text-xs text-gray-500">
              <span>ID: {incident_id}</span>
              <span>•</span>
              <span>{labels.app}</span>
              <span>•</span>
              <span>{formatShortDate(created_at)}</span>
            </div>
          </div>
        </div>
        <div className="flex gap-2 ml-4">
          <Badge variant={severity}>{severity}</Badge>
          <Badge variant={status}>{status}</Badge>
        </div>
      </div>
    </div>
  )
}

export default IncidentCard
