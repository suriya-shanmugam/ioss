REPORT_PROMPT = """
You are a senior DevOps engineer. Diagnosis was completed upstream and the remediation agent has now finished its execution loop. Produce a concise incident report.

Alert:
{alert}

Diagnosis context:
{diagnosis_context}

Tasks executed:
{tasks_summary}

Tool results:
{results}

Write a structured report with:
1. Incident summary (2-3 sentences)
2. Diagnosis received
3. Actions taken (approved/rejected by human where HITL applied)
4. Current remediation status
5. Recommendations / follow-up
"""
