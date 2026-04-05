import logging
import time

from app.config import settings
from app.logging_setup import configure_logging
from app.services.agent_scheduler_service import process_due_steps_once

logger = logging.getLogger(__name__)


def run_worker() -> None:
    configure_logging()
    logger.info(
        "Starting agent scheduler poll loop poll_seconds=%s",
        settings.AGENT_SCHEDULER_POLL_SECONDS,
    )

    while True:
        try:
            logger.info("Running agent scheduler poll iteration")
            process_due_steps_once(config=settings)
            logger.info("Completed agent scheduler poll iteration")
        except Exception as exc:
            logger.exception("Agent scheduler poll loop error: %s", exc)
        time.sleep(settings.AGENT_SCHEDULER_POLL_SECONDS)


if __name__ == "__main__":
    run_worker()
