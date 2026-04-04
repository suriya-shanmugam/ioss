import time

from app.config import settings
from app.services.agent_scheduler_service import process_due_steps_once


def run_worker() -> None:
    print("[Agent Scheduler Worker] Starting poll loop")

    while True:
        try:
            process_due_steps_once(config=settings)
        except Exception as exc:
            print(f"[Agent Scheduler Worker] Poll loop error: {exc}")
        time.sleep(settings.AGENT_SCHEDULER_POLL_SECONDS)


if __name__ == "__main__":
    run_worker()
