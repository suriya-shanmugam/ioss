export const mockData = {
  items: [
    {
      incident_id: 'inc-27ba8e7b',
      created_at: '2023-11-25T14:30:00Z',
      updated_at: '2025-11-25T20:07:44.977042Z',
      status: 'resolved',
      alert_name: 'HighMemoryUsage',
      severity: 'critical',
      grafana_metadata: {
        fingerprint: 'a1b2c3d4e5f6g7h8',
        annotations: {
          summary: 'High Memory Usage',
          description:
            'Pod router-service-7c9bf68d7c-p4k8l is using above 90% MemoryUsage',
          runbook: 'https://internal-docs/runbooks/high-memory',
          dashboard: 'https://grafana.internal/d/router-service-overview',
        },
        labels: {
          severity: 'critical',
          container: 'app',
          app: 'router-service',
          cluster: 'prod-us-east-1',
          environment: 'prod',
          pod: 'router-service-7c9bf68d7c-p4k8l',
          alertname: 'HighMemoryUsage',
          namespace: 'production',
          team: 'backend',
        },
      },
      insights: [
        {
          type: 'metric',
          key: 'memory_usage',
          value: '93%',
          description:
            'Memory leak detected in cache module after 48 hours uptime.',
        },
        {
          type: 'pattern',
          key: 'correlation',
          value: 'Increases with request volume',
          description: 'Memory usage correlates with concurrent request count.',
        },
      ],
      actions: [
        {
          command: 'kubectl top pod router-service-7c9bf68d7c-p4k8l',
          explanation: 'Checking current memory consumption',
          result: 'Memory: 7.5Gi (Limit: 8Gi)',
        },
        {
          command: 'kubectl logs router-service-7c9bf68d7c-p4k8l --tail=100',
          explanation: 'Analyzing recent logs for memory allocation patterns',
          result: 'Found excessive object creation in request handler',
        },
        {
          command: 'kubectl rollout restart deployment router-service',
          explanation: 'Restarting deployment to clear memory leak',
          result: 'Deployment restarted successfully',
        },
      ],
      resolution_summary:
        'Identified memory leak in cache module. Applied immediate fix by restarting pods. Scheduled code review for permanent fix in next sprint.',
    },
    {
      incident_id: 'inc-2698898a',
      created_at: '2023-11-25T14:30:00Z',
      updated_at: '2025-11-25T19:32:44.769078Z',
      status: 'unresolved',
      alert_name: 'HighCpuUsage',
      severity: 'critical',
      grafana_metadata: {
        fingerprint: 'a1b2c3d4e5f6g7h8',
        annotations: {
          summary: 'High CPU Usage',
          description:
            'Pod payment-service-7c9bf68d7c-p4k8l is using above 90% CPU for 5 minutes',
          runbook: 'https://internal-docs/runbooks/high-cpu',
          dashboard: 'https://grafana.internal/d/payment-service-overview',
        },
        labels: {
          severity: 'critical',
          container: 'app',
          app: 'payment-service',
          cluster: 'prod-us-east-1',
          environment: 'prod',
          pod: 'payment-service-7c9bf68d7c-p4k8l',
          alertname: 'HighCpuUsage',
          namespace: 'production',
          team: 'backend',
        },
      },
      insights: [
        {
          type: 'metric',
          key: 'cpu_usage',
          value: '94%',
          description: 'CPU spike correlated with batch-job-B start time.',
        },
      ],
      actions: [
        {
          command: 'kubectl top pod payment-service-7c9bf68d7c-p4k8l',
          explanation: 'Verifying current resource consumption',
          result: 'CPU: 1900m (Limit: 2000m)',
        },
      ],
      resolution_summary: null,
    },
    {
      incident_id: 'inc-3698898b',
      created_at: '2023-11-24T10:15:00Z',
      updated_at: '2025-11-25T18:22:33.123456Z',
      status: 'inprogress',
      alert_name: 'DatabaseConnectionPool',
      severity: 'warning',
      grafana_metadata: {
        fingerprint: 'x9y8z7w6v5u4t3s2',
        annotations: {
          summary: 'Database Connection Pool Exhausted',
          description:
            'Connection pool for postgres-primary is at 95% capacity',
          runbook: 'https://internal-docs/runbooks/db-connections',
          dashboard: 'https://grafana.internal/d/database-overview',
        },
        labels: {
          severity: 'warning',
          database: 'postgres-primary',
          app: 'user-service',
          cluster: 'prod-us-west-2',
          environment: 'prod',
          alertname: 'DatabaseConnectionPool',
          namespace: 'production',
          team: 'platform',
        },
      },
      insights: [
        {
          type: 'metric',
          key: 'active_connections',
          value: '95/100',
          description: 'Connection pool nearly exhausted during peak hours.',
        },
        {
          type: 'trend',
          key: 'growth_rate',
          value: '+15% week over week',
          description:
            'Connection usage growing consistently with user growth.',
        },
      ],
      actions: [
        {
          command:
            "SELECT count(*) FROM pg_stat_activity WHERE state = 'active'",
          explanation: 'Checking active database connections',
          result: '95 active connections',
        },
        {
          command: 'Increased pool size to 150 in application config',
          explanation: 'Temporary mitigation to prevent service disruption',
          result: 'Pool size updated, monitoring for improvement',
        },
      ],
      resolution_summary: null,
    },
    {
      incident_id: 'inc-4598898c',
      created_at: '2023-11-23T08:45:00Z',
      updated_at: '2025-11-24T16:30:12.987654Z',
      status: 'resolved',
      alert_name: 'DiskSpaceWarning',
      severity: 'warning',
      grafana_metadata: {
        fingerprint: 'm1n2o3p4q5r6s7t8',
        annotations: {
          summary: 'Low Disk Space',
          description: 'Disk usage on volume /data is above 85%',
          runbook: 'https://internal-docs/runbooks/disk-space',
          dashboard: 'https://grafana.internal/d/storage-overview',
        },
        labels: {
          severity: 'warning',
          volume: '/data',
          app: 'analytics-worker',
          cluster: 'prod-eu-west-1',
          environment: 'prod',
          alertname: 'DiskSpaceWarning',
          namespace: 'analytics',
          team: 'data',
        },
      },
      insights: [
        {
          type: 'metric',
          key: 'disk_usage',
          value: '87%',
          description: 'Old log files accumulating without rotation.',
        },
      ],
      actions: [
        {
          command: 'df -h /data',
          explanation: 'Checking disk usage details',
          result: 'Used: 870GB / Total: 1TB',
        },
        {
          command: 'find /data/logs -mtime +30 -delete',
          explanation: 'Removing logs older than 30 days',
          result: 'Freed 150GB of space',
        },
      ],
      resolution_summary:
        'Cleaned up old log files and implemented automated log rotation policy. Disk usage now at 72%.',
    },
  ],
}
