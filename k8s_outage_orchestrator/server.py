import asyncio
import logging
from typing import Dict
from fastapi import FastAPI, HTTPException, Request
from sse_starlette.sse import EventSourceResponse

from models import ScenarioDef, SimulationResult, SimulationStatus
from engine import ScenarioEngine

# Configure basic logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="K8s Outage Orchestrator")

# Global engine instance
engine = ScenarioEngine()

@app.on_event("startup")
async def startup_event():
    logger.info("Starting up K8s Outage Orchestrator")
    await engine.initialize()

@app.on_event("shutdown")
async def shutdown_event():
    logger.info("Shutting down K8s Outage Orchestrator")
    await engine.shutdown()

@app.post("/api/v1/simulations", response_model=SimulationResult)
async def trigger_simulation(scenario: ScenarioDef):
    """
    Triggers a new outage simulation. Enforces a global lock.
    """
    if engine.is_running:
        raise HTTPException(
            status_code=409, 
            detail="A simulation is already running. Please wait for it to complete."
        )
    
    simulation_id = await engine.start_simulation(scenario)
    return SimulationResult(
        id=simulation_id,
        scenario_name=scenario.name,
        status=SimulationStatus.PENDING,
        message="Simulation queued."
    )

@app.get("/api/v1/simulations/{simulation_id}/stream")
async def stream_simulation(request: Request, simulation_id: str):
    """
    SSE stream for real-time simulation status updates.
    """
    if simulation_id != engine.current_simulation_id:
        raise HTTPException(status_code=404, detail="Simulation ID not found or not active.")
        
    return EventSourceResponse(engine.event_generator(request))
