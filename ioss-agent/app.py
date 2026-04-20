"""
IOSS Backend Agent - Main Entry Point

Intelligent observability system using LLM agents.
Accepts flexible alert formats - agents interpret the data.

Usage:
    # Set environment variables
    export GRAFANA_MCP_URL='http://192.168.49.2:30080/sse'
    export LOKI_DATASOURCE_UID='your-loki-uid'
    export PROMETHEUS_DATASOURCE_UID='your-prometheus-uid'
    export GOOGLE_API_KEY='your-api-key'

    # CLI - Run query
    python app.py "Find errors in payment-service"

    # CLI - Analyze alert file (any JSON format)
    python app.py --alert alert.json

    # CLI - With debug logging
    python app.py --debug "Find errors"

    # API - Start webhook server
    python app.py --serve --port 8000
"""

import argparse
import asyncio
import json
import os
from typing import Optional

from alert_handler import parse_webhook
from budgets import DiagnosisBudgetExceededError, enforce_graph_step_limit
from config import get_config, load_agent_runtime_config
from graph import build_graph, build_static_graph, get_graph_visualization
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from logger import get_logger, setup_logging

from models import AnalysisContext

# Main app logger
logger = get_logger("ioss.app", "api")
MCP_DISCOVERY_MAX_ATTEMPTS = 3
MCP_DISCOVERY_BACKOFF_SECONDS = (0.5, 1.0, 2.0)


def _unwrap_mcp_error(exc: BaseException) -> str:
    """Unwrap TaskGroup/ExceptionGroup to show the real failure cause."""
    if isinstance(exc, BaseExceptionGroup):
        first = exc.exceptions[0] if exc.exceptions else exc
        return f"{first!r}"
    return f"{exc!r}"


async def _connect_single_server(name: str, url: str) -> list:
    """Connect to a single MCP server and return its tools. Raises on failure."""
    client = MultiServerMCPClient({name: {"transport": "sse", "url": url}})
    return await client.get_tools()


async def _connect_single_server_with_retry(name: str, url: str) -> list:
    """Connect to a single MCP server and retry transient discovery failures with backoff."""
    last_exc: BaseException | None = None

    for attempt in range(1, MCP_DISCOVERY_MAX_ATTEMPTS + 1):
        try:
            if attempt > 1:
                logger.info(
                    "Retrying MCP tool discovery server=%s attempt=%s/%s",
                    name,
                    attempt,
                    MCP_DISCOVERY_MAX_ATTEMPTS,
                )
            return await _connect_single_server(name, url)
        except BaseException as exc:
            last_exc = exc
            cause = _unwrap_mcp_error(exc)
            logger.warning(
                "MCP tool discovery failed server=%s attempt=%s/%s error=%s",
                name,
                attempt,
                MCP_DISCOVERY_MAX_ATTEMPTS,
                cause,
            )
            if attempt == MCP_DISCOVERY_MAX_ATTEMPTS:
                raise

            backoff_index = min(attempt - 1, len(MCP_DISCOVERY_BACKOFF_SECONDS) - 1)
            await asyncio.sleep(MCP_DISCOVERY_BACKOFF_SECONDS[backoff_index])

    assert last_exc is not None
    raise last_exc


async def connect_to_mcp() -> list:
    """Connect to Grafana MCP and Kubernetes MCP. Config requires both URLs; startup fails if either is missing."""
    config = get_config()
    all_tools = []
    errors = []

    if config.grafana.mcp_url:
        logger.info(f"Connecting to MCP Server: Grafana {config.grafana.mcp_url}")
        try:
            grafana_tools = await _connect_single_server_with_retry(
                "grafana", config.grafana.mcp_url
            )
            all_tools.extend(grafana_tools)
            logger.info(f"Grafana MCP: connected, {len(grafana_tools)} tools")
        except BaseExceptionGroup as e:
            cause = _unwrap_mcp_error(e)
            errors.append(f"Grafana: {cause}")
            logger.warning(f"Grafana MCP failed: {cause}")
        except Exception as e:
            errors.append(f"Grafana: {e!r}")
            logger.warning(f"Grafana MCP failed: {e}")

    if config.kubernetes.mcp_url:
        logger.info(f"Connecting to MCP Server: Kubernetes {config.kubernetes.mcp_url}")
        try:
            k8s_tools = await _connect_single_server_with_retry(
                "kubernetes", config.kubernetes.mcp_url
            )
            all_tools.extend(k8s_tools)
            logger.info(f"Kubernetes MCP: connected, {len(k8s_tools)} tools")
        except BaseExceptionGroup as e:
            cause = _unwrap_mcp_error(e)
            errors.append(f"Kubernetes: {cause}")
            logger.warning(f"Kubernetes MCP failed: {cause}")
        except Exception as e:
            errors.append(f"Kubernetes: {e!r}")
            logger.warning(f"Kubernetes MCP failed: {e}")

    if not all_tools:
        msg = (
            "All MCP servers failed. " + "; ".join(errors)
            if errors
            else "No MCP servers configured."
        )
        logger.error(msg)
        print(f" {msg}")
        raise ConnectionError(msg)

    logger.info(f"Connected! Tools available: {[t.name for t in all_tools]}")
    for tool in all_tools:
        logger.debug(f"  Tool: {tool.name}")
    if errors:
        logger.info(f"Partial connection: some servers failed: {'; '.join(errors)}")
    return all_tools


async def run_query(query: str, context: Optional[AnalysisContext] = None) -> None:
    """Run analysis with optional alert context."""
    logger.info("=" * 60)
    logger.info("STARTING ANALYSIS")
    logger.info("=" * 60)

    try:
        mcp_tools = await connect_to_mcp()
    except ConnectionError as e:
        logger.error(str(e))
        print(f" {e}")
        return

    logger.info("Building agent workflow...")

    if context:
        logger.info("Using static graph with pre-configured context")
        graph = build_static_graph(mcp_tools, context)
    else:
        logger.info("Using dynamic graph (context-aware agents)")
        graph = build_graph(mcp_tools)

    print(get_graph_visualization())

    logger.info(f"Query: {query[:100]}{'...' if len(query) > 100 else ''}")
    print(f"\n Starting: {query[:80]}{'...' if len(query) > 80 else ''}\n")
    print("=" * 60)

    inputs = {
        "messages": [HumanMessage(content=query)],
        "context": context,
        "specialist_invocation_count": 0,
    }

    logger.info("Starting graph execution...")
    step_count = 0

    try:
        async for output in graph.astream(
            inputs,
            config={"recursion_limit": get_config().diagnosis_graph_step_limit},
        ):
            step_count += 1
            enforce_graph_step_limit(step_count, get_config().diagnosis_graph_step_limit)
            logger.info(f"--- STEP {step_count} ---")

            for node_name, value in output.items():
                logger.info(f"Node executed: {node_name}")
                logger.debug(f"  Output keys: {value.keys()}")

                if "next" in value:
                    logger.info(f"  Next routing: {value['next']}")

                _print_output(node_name, value)
    except DiagnosisBudgetExceededError as e:
        logger.error(f"Analysis stopped on budget limit: {e}")
        print(f"\n Budget exceeded: {e}")
        return

    logger.info(f"Graph execution complete. Total steps: {step_count}")
    print("=" * 60)
    print("\n Analysis complete!")


async def run_alert_analysis(alert_data: dict) -> None:
    """Analyze alert - accepts any JSON format."""
    logger.info("=" * 60)
    logger.info("ALERT ANALYSIS STARTED")
    logger.info("=" * 60)

    logger.info(f"Raw alert data keys: {alert_data.keys()}")
    logger.debug(f"Raw alert data: {json.dumps(alert_data, default=str)[:500]}...")

    print("\n Parsing alert data...")

    # Parse flexibly - accepts any format
    contexts = parse_webhook(alert_data)

    logger.info(f"Parsed {len(contexts)} alert context(s)")

    if not contexts:
        logger.warning("No actionable alerts found")
        print("  No alerts found")
        return

    print(f" Found {len(contexts)} alert(s) to analyze")

    for i, context in enumerate(contexts, 1):
        logger.info(f"Processing alert {i}/{len(contexts)}")
        logger.info(f"  Extracted labels: {context.extracted_labels}")
        logger.info(f"  Suggested LogQL: {context.suggested_logql}")

        print(f"\n{'=' * 60}")
        print(f" Alert {i}/{len(contexts)}")
        print(f"   Labels extracted: {context.extracted_labels}")
        print(f"   Suggested LogQL: {context.suggested_logql}")
        print(f"{'=' * 60}")

        task = f"""Investigate this alert:

{context.alert_summary}

Find the root cause by:
1. Querying relevant logs
2. Checking metrics
3. Providing actionable recommendations
"""
        await run_query(task, context)


def _print_output(node_name: str, value: dict) -> None:
    """Pretty print node output."""
    if node_name == "Supervisor":
        next_action = value.get("next", "?")
        print(f"\n [Supervisor] → {next_action}")
        if value.get("messages"):
            msg = value["messages"][-1]
            if hasattr(msg, "content"):
                # Print full supervisor response (avoid mid-sentence truncation).
                print(f"   {msg.content}")
    else:
        if value.get("messages"):
            msg = value["messages"][-1]
            if isinstance(msg, ToolMessage):
                content = str(msg.content)
                print(
                    f"\n [{node_name}] Tool result: {content[:1500]}{'...' if len(content) > 1500 else ''}"
                )
            elif isinstance(msg, AIMessage):
                print(f"\n [{node_name}]")
                content = msg.content
                print(f"   {content[:3000]}{'...' if len(content) > 3000 else ''}")


def print_config() -> bool:
    """Print config summary."""
    try:
        config = get_config()
        print("\n" + "=" * 60)
        print(" IOSS Backend Agent")
        print("=" * 60)
        if config.grafana.mcp_url:
            print(f"   Grafana MCP: {config.grafana.mcp_url}")
            if config.grafana.loki_datasource_uid:
                print(f"   Loki: {config.grafana.loki_datasource_uid}")
            if config.grafana.prometheus_datasource_uid:
                print(f"   Prometheus: {config.grafana.prometheus_datasource_uid}")
        if config.kubernetes.mcp_url:
            print(f"   Kubernetes MCP: {config.kubernetes.mcp_url}")
        logger.info("Configuration loaded successfully")
        if config.grafana.mcp_url:
            logger.debug(f"  Grafana MCP URL: {config.grafana.mcp_url}")
        runtime_config = load_agent_runtime_config(config.agent_runtime_config_path)
        logger.debug(
            "  Runtime models: supervisor=%s logs=%s metrics=%s kubernetes=%s",
            runtime_config.supervisor.model,
            runtime_config.logs_agent.model,
            runtime_config.metrics_agent.model,
            runtime_config.kubernetes_agent.model,
        )

        return True
    except EnvironmentError as e:
        logger.error(f"Configuration error: {e}")
        print(f"\n Config Error:\n{e}")
        return False


async def main_cli(args: argparse.Namespace) -> None:
    """CLI entry point."""
    # Setup logging based on debug flag
    log_level = "DEBUG" if args.debug else os.getenv("LOG_LEVEL", "INFO")
    setup_logging(log_level)

    logger.info(f"Log level set to: {log_level}")

    if not print_config():
        return

    config = get_config()

    if args.alert:
        # Load alert file (accepts any JSON)
        logger.info(f"Loading alert from file: {args.alert}")
        try:
            with open(args.alert, "r") as f:
                alert_data = json.load(f)
            logger.info("Alert file loaded successfully")
            await run_alert_analysis(alert_data)
        except FileNotFoundError:
            logger.error(f"File not found: {args.alert}")
            print(f" File not found: {args.alert}")
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON: {e}")
            print(f" Invalid JSON: {e}")
    elif args.query:
        logger.info(f"Running with user query: {args.query[:50]}...")
        await run_query(args.query)
    else:
        # Default query
        query = f"Check for recent errors in {config.log_service_name} and cluster health"
        logger.info("Running with default query")
        await run_query(query)


def main_serve(args: argparse.Namespace) -> None:
    """Start API server."""
    import uvicorn
    from api import app

    # Setup logging
    log_level = "DEBUG" if args.debug else os.getenv("LOG_LEVEL", "INFO")
    setup_logging(log_level)

    logger.info("Starting API server...")

    print("\n" + "=" * 60)
    print(" IOSS Backend Agent API")
    print("=" * 60)
    print(f"   Server: http://0.0.0.0:{args.port}")
    print(f"   Docs: http://localhost:{args.port}/docs")
    print(f"   Webhook: POST http://localhost:{args.port}/webhook")
    print(f"   Log level: {log_level}")
    print("\n   Accepts any JSON format - agents interpret the data")
    print("=" * 60 + "\n")

    uvicorn.run(app, host="0.0.0.0", port=args.port, log_level=log_level.lower())


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="IOSS Backend Agent - Flexible Alert Analysis",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python app.py                              # Default query
  python app.py "Find payment errors"        # Custom query
  python app.py --alert alert.json           # Analyze alert (any JSON)
  python app.py --debug "Find errors"        # With debug logging
  python app.py --serve --port 8000          # Start API server
  python app.py --serve --debug              # API with debug logging

Environment:
  LOG_LEVEL=DEBUG                            # Set default log level
        """,
    )

    parser.add_argument("query", nargs="?", help="Analysis query")
    parser.add_argument("--alert", "-a", help="Alert JSON file (any format)")
    parser.add_argument("--serve", "-s", action="store_true", help="Start API server")
    parser.add_argument("--port", "-p", type=int, default=8000, help="API port")
    parser.add_argument("--debug", "-d", action="store_true", help="Enable debug logging")

    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()

    try:
        if args.serve:
            main_serve(args)
        else:
            asyncio.run(main_cli(args))
    except KeyboardInterrupt:
        print("\n\n Stopped.")
    except Exception as e:
        print(f"\n Error: {e}")
        raise
