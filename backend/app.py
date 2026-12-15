"""
backend/app.py - FastAPI Backend & Static Demo Server for GARUDA-OPS (Simulation)

Provides coverage planning, tabular Q-learning step updates, dynamic obstacle
replanning, evaluation summary endpoints, and static frontend hosting.
"""

from __future__ import annotations

import json
import logging
import math
import os
from pathlib import Path
import sys
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

try:
    from .agent import DroneMemory, QLearningAgent
    from .config import REPO_ROOT, load_rl_config
    from .grid import Grid, create_sample_map
    from .planner import CoveragePlanner, astar
except ImportError:
    from agent import DroneMemory, QLearningAgent
    from config import REPO_ROOT, load_rl_config
    from grid import Grid, create_sample_map
    from planner import CoveragePlanner, astar

logger = logging.getLogger("garuda_ops")

ALLOWED_ORIGINS = [
    "https://garudapos2.vercel.app",
    "https://garuda-ops.vercel.app",
    "http://localhost:3000",
    "http://localhost:5173",
    "http://localhost:8000",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:8000",
]

app = FastAPI(
    title="GARUDA-OPS Mission Control (Simulation)",
    description="Autonomous Drone Swarm Coverage Simulation Backend",
    version="3.3.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=False,
    allow_methods=["GET", "POST", "HEAD", "OPTIONS"],
    allow_headers=["Content-Type", "Accept"],
)

global_memory = DroneMemory()


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


# ── Pydantic Request Models ───────────────────────────────────
class PlanRequest(BaseModel):
    rows: int = Field(default=20, ge=2, le=50)
    cols: int = Field(default=20, ge=2, le=50)
    drones_count: int = Field(default=2, ge=1, le=8)
    obstacles: list[list[int]] = Field(default_factory=list, max_length=2500)
    no_fly_zones: list[list[int]] = Field(default_factory=list, max_length=100)
    start_pos: list[int] = Field(default_factory=lambda: [0, 0], min_length=2, max_length=2)

    @model_validator(mode="after")
    def check_bounds(self) -> "PlanRequest":
        sr, sc = self.start_pos
        if not (0 <= sr < self.rows and 0 <= sc < self.cols):
            raise ValueError("start_pos must fall inside grid dimensions")
        for item in self.obstacles:
            if len(item) != 2 or not (0 <= item[0] < self.rows and 0 <= item[1] < self.cols):
                raise ValueError("Each obstacle must be [row, col] inside grid dimensions")
        for zone in self.no_fly_zones:
            if len(zone) != 4:
                raise ValueError("Each no_fly_zone must be [r1, r2, c1, c2]")
            r1, r2, c1, c2 = zone
            if not (0 <= r1 <= r2 <= self.rows and 0 <= c1 <= c2 <= self.cols):
                raise ValueError("no_fly_zone coordinates out of bounds")
        return self


class RLStepRequest(BaseModel):
    mission_num: int = Field(default=1, ge=1, le=10000)
    state: list[int] = Field(..., min_length=2, max_length=12)
    action_idx: Optional[int] = Field(default=None, ge=0, le=3)
    reward: float = Field(default=0.0, ge=-1000.0, le=1000.0)
    next_state: Optional[list[int]] = Field(default=None, min_length=2, max_length=12)
    known_obstacles: list[list[int]] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def check_obstacles(self) -> "RLStepRequest":
        for ob in self.known_obstacles:
            if len(ob) != 2 or not (0 <= ob[0] < 50 and 0 <= ob[1] < 50):
                raise ValueError("Each known_obstacle must be [row, col] within [0, 50)")
        return self


class DynamicObsRequest(BaseModel):
    current_pos: list[int] = Field(..., min_length=2, max_length=2)
    obstacle_pos: list[int] = Field(..., min_length=2, max_length=2)
    remaining_path: list[list[int]] = Field(default_factory=list, max_length=2500)

    @model_validator(mode="after")
    def check_positions(self) -> "DynamicObsRequest":
        for pos in (self.current_pos, self.obstacle_pos):
            if not (0 <= pos[0] < 20 and 0 <= pos[1] < 20):
                raise ValueError("Positions must lie within the 20x20 grid")
        for wp in self.remaining_path:
            if len(wp) != 2 or not (0 <= wp[0] < 20 and 0 <= wp[1] < 20):
                raise ValueError("remaining_path coordinates must be [row, col] within 20x20")
        return self


# ── API Routes ────────────────────────────────────────────────
def _health_payload() -> dict[str, object]:
    return {
        "status": "ONLINE",
        "system": "GARUDA-OPS SIMULATION",
        "version": "3.3.0",
        "rl_active": True,
        "missions_recorded": global_memory.mission_count,
    }


@app.api_route("/health", methods=["GET", "HEAD"])
async def root_health_check():
    return _health_payload()


@app.api_route("/api/health", methods=["GET", "HEAD"])
async def health_check():
    return _health_payload()


@app.get("/api/eval-summary")
async def get_eval_summary():
    eval_path: Path = REPO_ROOT / "results" / "eval_results.json"
    if not eval_path.exists():
        raise HTTPException(status_code=404, detail="Evaluation results not generated yet")
    try:
        with eval_path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        logger.exception("Failed to read eval_results.json", exc_info=exc)
        raise HTTPException(status_code=500, detail="Failed to load evaluation summary") from None


@app.post("/api/plan")
async def compute_coverage_plan(req: PlanRequest):
    try:
        grid = Grid(rows=req.rows, cols=req.cols)
        grid.set_start(req.start_pos[0], req.start_pos[1])

        for r, c in req.obstacles:
            grid.add_obstacle(r, c)
        for r1, r2, c1, c2 in req.no_fly_zones:
            grid.add_no_fly_zone(r1, r2, c1, c2)

        planner = CoveragePlanner(grid, battery=1200.0)
        planned_path = planner.plan()

        sec_w = math.ceil(req.cols / req.drones_count)
        drone_paths = []
        for i in range(req.drones_count):
            c0 = i * sec_w
            c1 = min(c0 + sec_w, req.cols)
            sector_waypoints = []
            for r in range(req.rows):
                sweep = range(c0, c1) if r % 2 == 0 else range(c1 - 1, c0 - 1, -1)
                for c in sweep:
                    if grid.is_free(r, c):
                        sector_waypoints.append([r, c])
            drone_paths.append(sector_waypoints)

        return {
            "success": True,
            "total_waypoints": len(planned_path),
            "full_path": planned_path,
            "drone_paths": drone_paths,
            "coverage_pct": grid.coverage_percentage(),
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to compute coverage plan", exc_info=exc)
        raise HTTPException(status_code=500, detail="Failed to compute coverage plan") from None


@app.post("/api/rl/train")
async def rl_train_step(req: RLStepRequest):
    try:
        cfg = load_rl_config()
        agent = QLearningAgent(memory=global_memory)
        agent.set_episode(max(0, req.mission_num - 1))
        state_tuple = tuple(req.state)

        action_idx = req.action_idx
        if action_idx is None:
            action_idx = global_memory.best_action(state_tuple)

        if req.next_state is not None:
            next_tuple = tuple(req.next_state)
            agent.learn(state_tuple, action_idx, req.reward, next_tuple, done=False)

        for ob in req.known_obstacles:
            global_memory.record_obstacle(ob[0], ob[1], req.mission_num)

        return {
            "success": True,
            "action_idx": action_idx,
            "epsilon": agent.epsilon,
            "alpha": cfg["q_learning"]["alpha"],
            "gamma": cfg["q_learning"]["gamma"],
            "q_states_count": len(global_memory.q_table),
            "danger_cells_count": len(global_memory.danger_map),
            "known_obstacles_count": len(global_memory.obstacle_memory),
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed during RL train step", exc_info=exc)
        raise HTTPException(status_code=500, detail="Failed to execute RL step") from None


@app.post("/api/replan")
async def dynamic_replan(req: DynamicObsRequest):
    try:
        grid = create_sample_map(rows=20, cols=20)
        obs_r, obs_c = req.obstacle_pos
        grid.add_obstacle(obs_r, obs_c)
        global_memory.record_obstacle(obs_r, obs_c, 1)

        cur_r, cur_c = req.current_pos
        valid_remaining = [wp for wp in req.remaining_path if not (wp[0] == obs_r and wp[1] == obs_c)]

        if valid_remaining:
            next_target = valid_remaining[0]
            bypass = astar(grid, (cur_r, cur_c), (next_target[0], next_target[1]))
            bypass_path = bypass[0] if isinstance(bypass, tuple) else []
            new_path = [list(p) for p in bypass_path] + valid_remaining[1:]
        else:
            new_path = []

        return {
            "success": True,
            "new_path": new_path,
            "obstacle_recorded": [obs_r, obs_c],
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed during dynamic replan", exc_info=exc)
        raise HTTPException(status_code=500, detail="Failed to replan path") from None


# ── Static Frontend Mount ─────────────────────────────────────
frontend_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend")

if os.path.exists(frontend_dir):
    app.mount("/css", StaticFiles(directory=os.path.join(frontend_dir, "css")), name="css")
    app.mount("/js", StaticFiles(directory=os.path.join(frontend_dir, "js")), name="js")

    @app.api_route("/", methods=["GET", "HEAD"])
    async def serve_index():
        return FileResponse(os.path.join(frontend_dir, "index.html"), media_type="text/html")

    @app.api_route("/index.html", methods=["GET", "HEAD"])
    async def serve_index_html():
        return FileResponse(os.path.join(frontend_dir, "index.html"), media_type="text/html")

    @app.api_route("/garuda_ops.html", methods=["GET", "HEAD"])
    async def serve_garuda_ops():
        return FileResponse(os.path.join(frontend_dir, "garuda_ops.html"), media_type="text/html")


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 3000))
    print(f"[GARUDA-OPS] Starting Simulation Server on http://localhost:{port}")
    uvicorn.run("backend.app:app", host="0.0.0.0", port=port, reload=False)
