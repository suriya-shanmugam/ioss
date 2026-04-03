import json
import re

from hitl import ApprovalDecision, ApprovalRequest, request_approval
from llm_factory import make_llm
from models import AgentState, Task
from tools import dispatch_tool, get_effective_criticality

from prompts import ANALYZER_PROMPT, PLANNER_PROMPT, REPORT_PROMPT


def plan_tasks(state: AgentState) -> AgentState:
    llm = make_llm()

    reg = state["tool_registry"]
    tool_list = "\n".join(
        f"- {name}: {meta.description} (base criticality: {meta.criticality})"
        for name, meta in sorted(reg.items(), key=lambda kv: kv[0])
    )

    prompt = PLANNER_PROMPT.format(
        tool_list=tool_list,
        platform_context=state["platform_context"],
        alert=json.dumps(state["alert"], indent=2),
    )

    print("\n[planner] Asking Gemini to plan tasks...")
    response = llm.invoke(prompt)
    raw = response.content.strip()

    # Strip markdown code fences if present
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    try:
        task_dicts = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"[planner] JSON parse error: {e}\nRaw:\n{raw}")
        raise

    # Resolve effective criticality (deterministic override — LLM cannot lower it)
    tasks: list[Task] = []
    for t in task_dicts:
        effective = get_effective_criticality(t["tool_name"], t["params"], state["tool_registry"])
        level_order = {"SAFE": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
        llm_level = t.get("criticality", "MEDIUM")
        resolved = effective if level_order.get(effective, 1) >= level_order.get(llm_level, 1) else llm_level
        tasks.append({**t, "criticality": resolved, "status": "pending"})

    state["tasks"] = tasks
    state["current_task_index"] = 0
    state["results"] = {}
    state["diagnostic_summary"] = ""
    state["destructive_history"] = []
    state["replanning_notes"] = ""

    print(f"[planner] {len(tasks)} tasks planned:")
    for t in tasks:
        icon = "🔒" if t["criticality"] in ("HIGH", "CRITICAL") else "✅"
        print(f"  {icon} [{t['criticality']:8}] {t['id']}: {t['description']}")

    return state


def execute_next_task(state: AgentState) -> AgentState:
    idx = state["current_task_index"]
    task = state["tasks"][idx]

    print(f"\n[executor] Task {task['id']}: {task['description']}")
    print(f"           Tool: {task['tool_name']} | Criticality: {task['criticality']}")

    # Check dependency resolution
    for dep_id in task.get("depends_on", []):
        dep_task = next((t for t in state["tasks"] if t["id"] == dep_id), None)
        if dep_task and dep_task.get("status") not in ("done", "skipped"):
            print(f"[executor] Dependency {dep_id} not yet resolved — skipping {task['id']}")
            task["status"] = "skipped"
            state["current_task_index"] += 1
            return state

    needs_approval = task["criticality"] in ("MEDIUM", "HIGH", "CRITICAL")

    if needs_approval:
        meta = state["tool_registry"].get(task["tool_name"])
        req = ApprovalRequest(
            task_id=task["id"],
            tool_name=task["tool_name"],
            params=task["params"],
            criticality=task["criticality"],
            criticality_note=task.get("criticality_note", meta.criticality_note if meta else ""),
            reasoning=task["reasoning"],
            diagnostic_summary=state["diagnostic_summary"] or "(No observations yet)",
            consequence_if_rejected=task.get("consequence_if_rejected", "Task will be skipped."),
        )

        response = request_approval(req)

        if response.decision == ApprovalDecision.APPROVE:
            task["status"] = "approved"
        elif response.decision == ApprovalDecision.MODIFY:
            task["params"] = response.modified_params
            task["status"] = "approved"
        else:
            task["status"] = "rejected"
            state["results"][task["id"]] = {
                "skipped": True,
                "reason": response.rejection_reason,
            }
            # Move on; analyzer node will see rejection and may add revert / follow-up tasks
            state["current_task_index"] += 1
            return state
    else:
        task["status"] = "approved"

    # Run tool
    print(f"[executor] Running {task['tool_name']}({task['params']})...")
    result = dispatch_tool(task["tool_name"], task["params"])
    state["results"][task["id"]] = result
    task["status"] = "done"

    # Update diagnostic summary with SAFE task findings
    if task["criticality"] == "SAFE":
        state["diagnostic_summary"] += (
            f"\n[{task['id']}] {task['description']}: "
            f"{json.dumps(result, indent=2)[:400]}..."
        )

    # Track destructive actions that actually executed
    if task["criticality"] in ("MEDIUM", "HIGH", "CRITICAL"):
        if not (isinstance(result, dict) and result.get("error")):
            state.setdefault("destructive_history", []).append(task["id"])

    state["current_task_index"] += 1
    return state


def analyze_and_replan(state: AgentState) -> AgentState:
    """
    Ask the LLM to analyse the latest tool results and update the remaining task list.
    This runs after every task execution or rejection so the plan can adapt.
    """
    llm = make_llm()

    tasks_json = json.dumps(state["tasks"], indent=2)
    results_json = json.dumps(state["results"], indent=2)[:4000]
    destructive_ids = json.dumps(state.get("destructive_history", []), indent=2)

    prompt = ANALYZER_PROMPT.format(
        platform_context=state["platform_context"],
        alert=json.dumps(state["alert"], indent=2),
        tasks=tasks_json,
        results=results_json,
        destructive_history=destructive_ids,
        replanning_notes=state.get("replanning_notes", ""),
    )

    print("\n[analyzer] Asking Gemini to review results and update tasks...")
    response = llm.invoke(prompt)
    raw = response.content.strip()

    # Strip markdown fences if present
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"[analyzer] JSON parse error: {e}\nRaw:\n{raw}")
        return state

    new_tasks = parsed.get("tasks", [])
    replanning_notes = parsed.get("replanning_notes", "")

    # Merge: preserve immutable status for finished tasks; allow LLM to adjust pending ones or add new ones.
    existing_by_id = {t["id"]: t for t in state["tasks"]}
    merged_tasks: list[Task] = []

    for t in new_tasks:
        tid = t["id"]
        existing = existing_by_id.get(tid)
        if existing:
            existing_status = existing.get("status", "pending")
            if existing_status in ("done", "skipped", "rejected", "approved"):
                merged = {**t, "status": existing_status}
            else:
                merged = {**t}
                if merged.get("status") not in ("pending", "approved"):
                    merged["status"] = "pending"
            merged_tasks.append(merged)  # type: ignore[arg-type]
        else:
            if t.get("status") not in ("pending", "approved"):
                t["status"] = "pending"
            merged_tasks.append(t)  # type: ignore[arg-type]

    state["tasks"] = merged_tasks
    state["replanning_notes"] = replanning_notes

    reg = state["tool_registry"]
    level_order = {"SAFE": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
    for t in state["tasks"]:
        if t.get("status") in ("done", "skipped", "rejected"):
            continue
        eff = get_effective_criticality(t["tool_name"], t.get("params") or {}, reg)
        llm_level = t.get("criticality", "MEDIUM")
        t["criticality"] = (
            eff if level_order.get(eff, 1) >= level_order.get(llm_level, 1) else llm_level
        )

    # Advance index to next unfinished task
    idx = state.get("current_task_index", 0)
    while idx < len(state["tasks"]) and state["tasks"][idx].get("status") in ("done", "skipped", "rejected"):
        idx += 1
    state["current_task_index"] = idx

    return state


def synthesize_report(state: AgentState) -> AgentState:
    llm = make_llm()

    tasks_summary = "\n".join(
        f"[{t['status'].upper()}] {t['id']} ({t['criticality']}): {t['description']}" for t in state["tasks"]
    )
    results_text = json.dumps(state["results"], indent=2)[:3000]

    prompt = REPORT_PROMPT.format(
        alert=json.dumps(state["alert"], indent=2),
        tasks_summary=tasks_summary,
        results=results_text,
    )

    print("\n[reporter] Generating incident report...")
    response = llm.invoke(prompt)
    state["final_report"] = response.content
    return state

