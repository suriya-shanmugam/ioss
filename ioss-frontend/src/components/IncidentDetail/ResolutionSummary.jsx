import React from 'react';
import { FileText } from 'lucide-react';

const ResolutionSummary = ({ summary }) => {
  if (!summary) return null;

  return (
    <section className="mb-4">
      <div className="flex items-center gap-2 mb-4">
        <FileText className="text-green-600" size={24} />
        <h3 className="text-xl font-bold text-gray-900">Resolution Summary</h3>
      </div>
      <div className="bg-green-50 border-2 border-green-200 rounded-lg p-4">
        <p className="text-gray-900">{summary}</p>
      </div>
    </section>
  );
};

export default ResolutionSummary;