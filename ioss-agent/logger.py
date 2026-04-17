"""
Logging configuration for IOSS Backend Agent.
Provides structured logging with colors for terminal output.
"""

import logging
import sys
from datetime import datetime
from typing import Optional


# ANSI color codes
class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"

    # Colors
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    WHITE = "\033[37m"

    # Bright colors
    BRIGHT_RED = "\033[91m"
    BRIGHT_GREEN = "\033[92m"
    BRIGHT_YELLOW = "\033[93m"
    BRIGHT_BLUE = "\033[94m"
    BRIGHT_MAGENTA = "\033[95m"
    BRIGHT_CYAN = "\033[96m"


class ColoredFormatter(logging.Formatter):
    """Custom formatter with colors based on log level and component."""

    LEVEL_COLORS = {
        logging.DEBUG: Colors.DIM,
        logging.INFO: Colors.CYAN,
        logging.WARNING: Colors.YELLOW,
        logging.ERROR: Colors.RED,
        logging.CRITICAL: Colors.BRIGHT_RED + Colors.BOLD,
    }

    COMPONENT_COLORS = {
        "supervisor": Colors.BRIGHT_MAGENTA,
        "log_agent": Colors.BRIGHT_GREEN,
        "metrics_agent": Colors.BRIGHT_BLUE,
        "tool": Colors.BRIGHT_YELLOW,
        "api": Colors.BRIGHT_CYAN,
        "worker": Colors.GREEN,
        "graph": Colors.WHITE,
        "config": Colors.BLUE,
        "factory": Colors.MAGENTA,
    }

    def format(self, record):
        # Add timestamp
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]

        # Color based on level
        level_color = self.LEVEL_COLORS.get(record.levelno, Colors.WHITE)

        # Check for component in record
        component = getattr(record, "component", None)
        if component:
            comp_color = self.COMPONENT_COLORS.get(component.lower(), Colors.WHITE)
            component_str = f"{comp_color}[{component}]{Colors.RESET}"
        else:
            component_str = f"[{record.name}]"

        # Format message
        msg = f"{Colors.DIM}{timestamp}{Colors.RESET} {level_color}{record.levelname:8}{Colors.RESET} {component_str} {record.getMessage()}"

        return msg


def setup_logging(level: str = "INFO") -> logging.Logger:
    """
    Setup logging with colored output.

    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR)

    Returns:
        Root logger
    """
    # Get log level
    log_level = getattr(logging, level.upper(), logging.INFO)

    # Create handler
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(ColoredFormatter())
    handler.setLevel(log_level)

    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    root_logger.handlers = []  # Remove existing handlers
    root_logger.addHandler(handler)

    # Suppress noisy loggers
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)

    return root_logger


def get_logger(name: str, component: Optional[str] = None) -> logging.Logger:
    """
    Get a logger with optional component tag.

    Args:
        name: Logger name
        component: Component name for coloring (supervisor, log_agent, metrics_agent, tool, api, graph)

    Returns:
        Logger instance
    """
    logger = logging.getLogger(name)

    # Create adapter that adds component to records
    if component:

        class ComponentAdapter(logging.LoggerAdapter):
            def process(self, msg, kwargs):
                kwargs.setdefault("extra", {})["component"] = component
                return msg, kwargs

        return ComponentAdapter(logger, {})

    return logger


# Convenience loggers for each component
supervisor_logger = get_logger("ioss.supervisor", "supervisor")
log_agent_logger = get_logger("ioss.log_agent", "log_agent")
metrics_agent_logger = get_logger("ioss.metrics_agent", "metrics_agent")
tool_logger = get_logger("ioss.tool", "tool")
api_logger = get_logger("ioss.api", "api")
worker_logger = get_logger("ioss.worker", "worker")
graph_logger = get_logger("ioss.graph", "graph")
config_logger = get_logger("ioss.config", "config")
agent_factory_logger = get_logger("ioss.agent_factory", "factory")
