REPORT_PROMPT = """
You are a senior DevOps engineer. An incident just occurred and the AI agent has
completed diagnosis and remediation. Produce a concise incident report.

Alert:
{alert}

Tasks executed:
{tasks_summary}

Tool results:
{results}

Write a structured report with:
1. Incident summary (2-3 sentences)
2. Root cause analysis
3. Actions taken (approved/rejected by human where HITL applied)
4. Current status
5. Recommendations to prevent recurrence
"""
