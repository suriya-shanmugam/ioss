import asyncio
import json
import logging

import httpx
import typer
import yaml
from pydantic import ValidationError

from models import ScenarioDef

app = typer.Typer(help="CLI to trigger Outage Orchestrator scenarios.")

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("cli")


async def stream_events(
    simulation_id: str, host: str, autoresolve: bool = False, scenario_data: dict = None
):
    """Connect to the SSE endpoint and stream the result."""
    url = f"http://{host}/api/v1/simulations/{simulation_id}/stream"
    logger.info(f"Connecting to event stream for simulation {simulation_id}...")

    try:
        # 15 minute timeout to allow SLA waits
        timeout = httpx.Timeout(900.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("GET", url) as response:
                if response.status_code != 200:
                    logger.error(f"Failed to connect to stream: {response.status_code}")
                    return
                # Simple SSE parser
                async for line in response.aiter_lines():
                    if line.startswith("data: "):
                        data = json.loads(line[6:])
                        status = data.get("status")
                        msg = data.get("message")
                        logger.info(f"[{status}] {msg}")

                        if status == "MANIFESTED" and autoresolve and scenario_data:
                            from autoresolve import trigger_resolution

                            # Fire and forget the resolution task so it doesn't block the stream
                            asyncio.create_task(trigger_resolution(scenario_data))

                        if status == "COMPLETED":
                            break
    except Exception as e:
        logger.error(f"Stream error: {e}")


@app.command()
def trigger(
    file: str,
    overrides: list[str] = typer.Argument(None, help="Optional list of key=value overrides"),
    host: str = "127.0.0.1:8000",
    autoresolve: bool = typer.Option(
        False, "--autoresolve", help="Automatically resolve the outage when manifested"
    ),
):
    """
    Trigger a new outage simulation.
    """
    try:
        with open(file, "r") as f:
            scenario_data = yaml.safe_load(f)
    except Exception as e:
        logger.error(f"Failed to load scenario file: {e}")
        raise typer.Exit(1)

    if overrides:
        for override in overrides:
            if "=" not in override:
                logger.warning(f"Invalid override format: {override}. Expected key=value")
                continue
            key_path, value_str = override.split("=", 1)

            # Type inference
            value = value_str
            if value_str.isdigit():
                value = int(value_str)
            elif value_str.lower() == "true":
                value = True
            elif value_str.lower() == "false":
                value = False

            keys = key_path.split(".")
            current = scenario_data
            for k in keys[:-1]:
                if k not in current:
                    current[k] = {}
                current = current[k]
            current[keys[-1]] = value
            logger.info(f"Overrode '{key_path}' = {value}")

    if not scenario_data.get("target", {}).get("name"):
        logger.error(
            "Scenario target.name is required. Provide it in the scenario data or via a CLI override such as "
            "target.name=cartservice."
        )
        raise typer.Exit(1)

    try:
        scenario = ScenarioDef.model_validate(scenario_data)
        scenario_data = scenario.model_dump(mode="json")
    except ValidationError as e:
        logger.error(f"Scenario validation failed: {e}")
        raise typer.Exit(1)

    api_url = f"http://{host}/api/v1/simulations"

    logger.info(f"Triggering scenario '{scenario_data.get('name')}'...")

    try:
        response = httpx.post(api_url, json=scenario_data)
        response.raise_for_status()
        result = response.json()

        sim_id = result.get("id")
        logger.info(f"Simulation accepted. ID: {sim_id}")

        # Async stream the output to the console
        asyncio.run(stream_events(sim_id, host, autoresolve, scenario_data))

    except httpx.HTTPStatusError as e:
        logger.error(f"API Error: {e.response.status_code} - {e.response.text}")
        raise typer.Exit(1)
    except Exception as e:
        logger.error(f"Error: {e}")
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
