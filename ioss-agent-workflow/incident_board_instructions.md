# IncidentBoard — Coding Agent Instructions

## Goal

Build a Python module that implements the `IncidentBoard` memory system for an LLM-based incident resolution agent. The board tracks all tool executions, stores raw results, compresses them into LLM-readable insights, and constructs prompt payloads for each agent turn.

---

## Deliverables

```
incident_agent/
├── models.py          # All dataclasses and enums
├── board.py           # IncidentBoard class
├── executor.py        # AgentExecutor loop
├── prompts.py         # System prompt and input formatting
└── tests/
    ├── test_board.py
    └── test_executor.py
```

---

## Step 1 — models.py

Define all data structures. No logic here, only types.

### TaskStatus

```python
from enum import Enum

class TaskStatus(Enum):
    PENDING   = "pending"
    RUNNING   = "running"
    DONE      = "done"
    SKIPPED   = "skipped"
    FAILED    = "failed"
```

### Task

```python
from dataclasses import dataclass, field
from typing import Optional, Any
import time, uuid

@dataclass
class Task:
    tool:            str
    args:            dict[str, Any]
    id:              str              = field(default_factory=lambda: str(uuid.uuid4())[:8])
    status:          TaskStatus       = TaskStatus.PENDING
    result:          Optional[Any]    = None   # raw — never sent to LLM in history
    insight:         Optional[str]    = None   # compressed summary — what LLM sees
    recall_hint:     Optional[str]    = None   # LLM breadcrumb: "recall me if you need X"
    created_at:      float            = field(default_factory=time.time)
    completed_at:    Optional[float]  = None
```

### IncidentContext

```python
@dataclass
class IncidentContext:
    incident_id:  str
    title:        str
    description:  str
    severity:     str                        # "P1" | "P2" | "P3"
    metadata:     dict[str, Any] = field(default_factory=dict)
```

### LLMResponse

```python
@dataclass
class LLMResponse:
    new_queue:    list[Task]
    insight:      str                        # summary of last_executed
    recall_hint:  Optional[str]  = None     # hint for future recall decisions
    resolved:     bool           = False    # True = agent signals done
```

---

## Step 2 — board.py

Implement `IncidentBoard`. This class owns all state for one incident session.

### Internal state

```python
class IncidentBoard:
    def __init__(self, context: IncidentContext):
        self.context  = context
        self.history:  list[Task]      = []   # completed tasks, append-only
        self.queue:    list[str]       = []   # ordered pending task ids
        self._index:   dict[str, Task] = {}   # id → Task, all tasks ever created
```

### Methods to implement

#### `enqueue(tasks: list[Task]) -> None`

Replaces the entire pending queue with a new plan.

- Remove all currently pending task ids from `_index`
- Set `self.queue` to `[t.id for t in tasks]`
- Add each new task to `_index`
- Do not touch history — only replace pending tasks

#### `start_next() -> Optional[Task]`

Pops the head of the queue and marks it RUNNING.

- If queue is empty, return `None`
- Pop `queue[0]`
- Set `task.status = TaskStatus.RUNNING`
- Return the task (still in `_index`)

#### `complete(task: Task, result: Any) -> None`

Called by the executor after a tool returns.

- Set `task.result = result`
- Set `task.status = TaskStatus.DONE`
- Set `task.completed_at = time.time()`
- Append task to `self.history`
- Do NOT remove from `_index` — `$ref` resolution needs it

#### `update_insight(task_id: str, insight: str, recall_hint: Optional[str] = None) -> None`

Called after the LLM responds. Writes the compressed insight back to the task in history.

- Look up task in `_index`
- Set `task.insight = insight`
- Set `task.recall_hint = recall_hint`
- Raise `KeyError` if task_id not found

#### `build_llm_input(last_task: Task) -> dict`

Constructs the full prompt payload. This is the critical method — get the data boundaries exactly right.

Return this structure:

```python
{
    "incident_context": {
        "id":          self.context.incident_id,
        "title":       self.context.title,
        "description": self.context.description,
        "severity":    self.context.severity,
    },
    "history": [
        {
            "seq":         i + 1,
            "task_id":     t.id,
            "tool":        t.tool,
            "args":        t.args,
            "status":      t.status.value,
            "insight":     t.insight or "(insight pending)",
            "recall_hint": t.recall_hint,
        }
        for i, t in enumerate(self.history)
    ],
    "last_executed": {
        "task_id": last_task.id,
        "tool":    last_task.tool,
        "args":    last_task.args,
        "result":  last_task.result,    # raw result included HERE ONLY
    },
    "current_queue": [
        {
            "task_id": self._index[tid].id,
            "tool":    self._index[tid].tool,
            "args":    self._index[tid].args,
        }
        for tid in self.queue
    ],
}
```

**Critical rule:** `result` appears only in `last_executed`. History entries NEVER include raw results — only `insight`. This is the key token-budget decision.

#### `recall(task_id: str) -> Any`

Fetches the raw result of a completed task from `_index`.

- Raise `KeyError` if not found
- Raise `ValueError` if `task.result is None`
- Return `task.result`

#### `resolve_ref(value: Any) -> Any`

Resolves `$ref:task_id` strings in task args before tool execution.

- If value is a string starting with `"$ref:"`, extract the task_id and call `self.recall(task_id)`
- Otherwise return value unchanged
- Called per-arg by the executor at execution time

---

## Step 3 — executor.py

Implement `AgentExecutor`. This is the main loop.

```python
class AgentExecutor:
    def __init__(self, board: IncidentBoard, llm, tools: dict[str, callable]):
        self.board = board
        self.llm   = llm      # has method: replan(llm_input: dict) -> LLMResponse
        self.tools = tools    # tool_name -> callable(**args) -> Any
```

### `run(initial_queue: list[Task], max_steps: int = 50) -> str`

Returns `"resolved"`, `"queue_empty"`, or `"max_steps_reached"`.

**Loop body — execute in this exact order:**

1. `board.enqueue(initial_queue)` before the loop starts
2. `task = board.start_next()` — if None, return `"queue_empty"`
3. Resolve args: for each key in `task.args`, call `board.resolve_ref(value)`
4. Execute tool:
   - If `task.tool == "recall"`, call `board.recall(resolved_args["task_id"])`
   - Otherwise call `self.tools[task.tool](**resolved_args)`
   - On exception: call `board.complete(task, None)`, set `task.status = TaskStatus.FAILED`, continue loop
5. `board.complete(task, result)`
6. `llm_input = board.build_llm_input(last_task=task)`
7. `response = self.llm.replan(llm_input)`
8. `board.update_insight(task.id, response.insight, response.recall_hint)`
9. `board.enqueue(response.new_queue)`
10. If `response.resolved`, return `"resolved"`

---

## Step 4 — prompts.py

Define the system prompt and any prompt construction helpers.

### System prompt

```python
SYSTEM_PROMPT = """
You are an incident resolution agent. On each turn you receive a JSON object with:
  - incident_context: the incident you are resolving
  - history: all previously executed tools, each with an insight summary (no raw results)
  - last_executed: the just-completed tool with its full raw result
  - current_queue: the current pending task plan

You must respond with valid JSON only — no preamble, no markdown fences:
{
  "new_queue": [
    {
      "tool": "check_logs",
      "args": {"service": "auth", "window": "1h"}
    }
  ],
  "insight": "One sentence summary of what last_executed revealed.",
  "recall_hint": "Optional: what future turns should recall this task for. Null if nothing specific.",
  "resolved": false
}

Rules:
1. insight must summarise what last_executed revealed — written for your future self
2. If you need a specific value from a past raw result that is not in the insight,
   emit a recall task BEFORE the task that needs it:
   {"tool": "recall", "args": {"task_id": "abc123"}}
3. recall_hint should say exactly what data lives in this result worth recalling later
4. Do not guess at compressed values — emit a recall task instead
5. Set resolved: true only when root cause is confirmed and remediation is complete
6. new_queue may be empty if resolved: true
"""
```

### `parse_llm_response(raw: str, id_factory=None) -> LLMResponse`

Parse and validate the LLM's JSON output.

- Strip any accidental markdown fences before parsing
- Validate required keys: `new_queue`, `insight`, `resolved`
- Convert each item in `new_queue` to a `Task` object (generate ids)
- Return `LLMResponse`
- Raise `ValueError` with a clear message if parsing fails

---

## Step 5 — tests/test_board.py

Write tests covering the following cases. Use `pytest`.

### `enqueue`
- Replaces existing pending queue entirely
- New tasks appear in `_index`
- Old pending tasks removed from `_index`
- History is not affected by `enqueue`

### `start_next`
- Returns first pending task and marks it RUNNING
- Removes it from queue
- Returns None when queue is empty

### `complete`
- Sets result, status DONE, completed_at
- Appends to history
- Task remains in `_index` after completion

### `update_insight`
- Writes insight and recall_hint to the correct task
- Raises KeyError for unknown task_id

### `build_llm_input`
- History entries never contain `result` field
- `last_executed` always contains `result`
- `current_queue` reflects current pending tasks only
- History length matches number of completed tasks

### `recall`
- Returns raw result for a completed task
- Raises KeyError for unknown id
- Raises ValueError when result is None

### `resolve_ref`
- Resolves `"$ref:task_id"` to the task's raw result
- Returns non-ref values unchanged
- Raises KeyError when referenced task not found

---

## Step 6 — tests/test_executor.py

Use mocked LLM and tools.

### Test: normal resolution flow
- 3-task queue, LLM returns resolved=True on step 3
- Verify history has 3 entries
- Verify all insights were written
- Verify return value is `"resolved"`

### Test: queue replacement mid-run
- LLM returns a different queue on step 2
- Verify new tasks are executed, not original ones

### Test: recall tool is handled by board.recall, not tools dict
- Queue includes a recall task
- Verify `board.recall` is called, not `tools["recall"]`

### Test: tool failure does not crash loop
- One tool raises an exception
- Verify task is marked FAILED
- Verify loop continues to next task

### Test: max_steps guard
- LLM never sets resolved=True
- Verify executor stops and returns `"max_steps_reached"`

### Test: $ref resolution before tool call
- Task has `args: {"data": "$ref:t1"}`
- t1 has result `{"value": 42}`
- Verify tool is called with `{"data": {"value": 42}}`

---

## Constraints and rules

- Python 3.11+. Use `dataclasses`, `enum`, standard library only — no third-party dependencies except `pytest`.
- All dataclass fields with defaults must come after fields without defaults.
- `result` must never appear in history entries inside `build_llm_input`. Add an assertion or test to enforce this.
- `_index` must always contain every task that has ever been created (pending or done). Only exception: tasks removed by `enqueue` that were still pending.
- Task ids are generated by the `Task` dataclass default factory — never hardcoded by callers.
- The `recall` tool name is reserved. Do not allow it to be registered in the `tools` dict. Raise `ValueError` in `AgentExecutor.__init__` if `"recall"` is in `tools`.
- `parse_llm_response` must not crash on minor LLM formatting errors (extra whitespace, a stray markdown fence). It should raise `ValueError` only on structurally invalid JSON or missing required keys.
