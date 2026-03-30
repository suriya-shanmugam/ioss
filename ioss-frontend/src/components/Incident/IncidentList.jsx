import React, { useMemo } from 'react'
import { AlertCircle } from 'lucide-react'
import IncidentCard from './IncidentCard'

const IncidentList = ({ incidents, filter, onIncidentClick }) => {
  const filteredIncidents = useMemo(() => {
    if (filter === 'all') return incidents
    return incidents.filter((incident) => incident.status === filter)
  }, [incidents, filter])

  return (
    <div>
      <div className="mb-4">
        <h2 className="text-xl font-semibold text-gray-900">
          {filter === 'all'
            ? 'All Incidents'
            : `${filter.charAt(0).toUpperCase() + filter.slice(1)} Incidents`}
        </h2>
        <p className="text-sm text-gray-500 mt-1">
          Showing {filteredIncidents.length} of {incidents.length} incidents
        </p>
      </div>

      <div className="space-y-3">
        {filteredIncidents.length > 0 ? (
          filteredIncidents.map((incident) => (
            <IncidentCard
              key={incident.incident_id}
              incident={incident}
              onClick={() => onIncidentClick(incident)}
            />
          ))
        ) : (
          <div className="text-center py-12 bg-white rounded-lg border border-gray-200">
            <AlertCircle className="mx-auto text-gray-400 mb-3" size={48} />
            <p className="text-gray-600 font-medium">No incidents found</p>
            <p className="text-sm text-gray-500 mt-1">
              Try changing your filter selection
            </p>
          </div>
        )}
      </div>
    </div>
  )
}

export default IncidentList
