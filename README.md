# GARUDA-OPS Mission Control (Simulation)

GARUDA-OPS Mission Control (Simulation) is an autonomous drone swarm simulation for area coverage and monitoring (for example crop fields), combining a deterministic Python reinforcement-learning environment, classical path planners, a FastAPI backend, and an interactive browser demo. It provides a reproducible benchmark comparing tabular Q-learning against random-walk, boustrophedon sweep, and reactive A\* baselines across static, dynamic-obstacle, and held-out grid layouts.

> **Simulation only.** This project is an educational and engineering simulation. It is not a real defence or security system, uses no real drone hardware, and has no real user authentication.

## Live Demo

- **Frontend (Vercel static):** https://garudapos2.vercel.app/

## Demo Login Instructions

1. Open the live demo or visit `http://localhost:3000/` when running locally.
2. On the **Demo login** screen (clearly labelled **Demo only. No real accounts or data.**), click **Enter demo as Operator** — one click, no password required.
3. Choose **New Mission** or **Continue Active Session**, then click **🚀 LAUNCH SWARM** to watch the simulated swarm, open **How it learns**, or view live benchmark outputs in the **Results** tab.

## Architecture

```mermaid
flowchart LR
    CFG["config/rl_config.json"] -->|"scripts/sync_config.py"| JS_CFG["frontend/js/rl_config.js"]
    CFG -->|"backend/config.py"| ENV["backend/env.py (DroneCoverageEnv)"]
    CFG -->|"backend/config.py"| AGENT["backend/agent.py (QLearningAgent)"]

    ENV --> TRAIN["backend/train.py"]
    AGENT --> TRAIN
    ENV --> EVAL["backend/evaluate.py"]
    BASE["backend/baselines.py (Random, Boustrophedon, A*)"] --> EVAL
    TRAIN --> EVAL
    EVAL --> RESULTS["results/eval_results.json + docs/EVAL.md + PNG plots"]

    AGENT --> API["backend/app.py (FastAPI)"]
    PLAN["backend/planner.py (A* & Boustrophedon)"] --> API
    RESULTS -->|"/api/eval-summary"| API
    JS_CFG --> UI["frontend/ (index.html, garuda_ops.html, garuda.js)"]
    API <-->|"JSON / static hosting"| UI
```

## How the RL Works

All environment constants, Q-learning hyperparameters, and rewards live in [config/rl_config.json](config/rl_config.json) and are synced into [frontend/js/rl_config.js](frontend/js/rl_config.js) via [scripts/sync_config.py](scripts/sync_config.py):

- **Environment (`DroneCoverageEnv` in `backend/env.py`):** `20×20` grid, `max_battery = 600`, `max_steps = 600`, `step_battery_cost = 1.0`, `target_coverage_pct = 95.0%`.
- **State (Observation):** 7-tuple `(row, col, n_up, n_down, n_left, n_right, battery_bin)` where each of the 4 cardinal neighbors is `0` (unvisited), `1` (visited), or `2` (blocked: obstacle, no-fly zone, or boundary), and `battery_bin` is `0` (`<=25%`), `1` (`25%–60%`), or `2` (`>60%`).
- **Actions:** 4 discrete cardinal moves — `0: Up`, `1: Down`, `2: Left`, `3: Right`.
- **Rewards (exact values from `config/rl_config.json`):**
  - Visit unvisited cell: `+10.0` (`visit_new`)
  - Revisit covered cell: `-2.0` (`revisit`)
  - Step cost: `-0.5` (`step`)
  - Collision with static/dynamic obstacle or boundary (applied once per collision): `-50.0` (`obstacle`)
  - Entry into no-fly zone (applied once per collision): `-100.0` (`no_fly`)
  - Reach `95.0%` coverage target (applied once upon termination): `+50.0` (`goal`)
- **Q-Learning Hyperparameters (`config/rl_config.json`):**
  - Learning rate `alpha = 0.25`
  - Discount factor `gamma = 0.92`
  - Exploration schedule: `epsilon(episode) = max(0.05, 0.9 * (0.985 ** episode))` (`epsilon_start = 0.9`, `epsilon_decay = 0.985`, `epsilon_min = 0.05`, `eval_epsilon = 0.05`)

## Results

All numbers below come directly from running `python backend/evaluate.py --train-episodes 400 --eval-episodes 50` (saved in [results/eval_results.json](results/eval_results.json) and [docs/EVAL.md](docs/EVAL.md)):

- **Episodes per method & scenario:** 50 seeded episodes (`seeds 1000–1049`; held-out training used `seeds 0–99` only)
- **Success criterion:** `coverage_pct >= 90.0%`

| Scenario | Method | Coverage (%) | Collisions | Steps | Battery Used | Success Rate (%) |
|---|---|---:|---:|---:|---:|---:|
| Static map | Random walk | 37.51 +/- 8.44 | 70.76 +/- 20.93 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Static map | Boustrophedon only | 81.56 +/- 0.00 | 0.00 +/- 0.00 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Static map | A\* greedy | 95.10 +/- 0.00 | 0.00 +/- 0.00 | 364.00 +/- 0.00 | 364.00 +/- 0.00 | 100.0 +/- 0.0 |
| Static map | Q-learning (trained) | 64.87 +/- 12.47 | 3.50 +/- 2.20 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Dynamic obstacles | Random walk | 37.71 +/- 8.56 | 72.12 +/- 20.83 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Dynamic obstacles | Boustrophedon only | 79.47 +/- 5.71 | 2.44 +/- 0.64 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Dynamic obstacles | A\* greedy | 95.06 +/- 0.00 | 0.02 +/- 0.14 | 363.20 +/- 8.74 | 363.20 +/- 8.74 | 100.0 +/- 0.0 |
| Dynamic obstacles | Q-learning (trained) | 60.37 +/- 15.68 | 8.38 +/- 14.10 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Held-out layouts (1000-1049) | Random walk | 35.93 +/- 10.45 | 84.92 +/- 29.50 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Held-out layouts (1000-1049) | Boustrophedon only | 70.42 +/- 22.32 | 0.00 +/- 0.00 | 588.64 +/- 35.95 | 588.64 +/- 35.95 | 30.0 +/- 45.8 |
| Held-out layouts (1000-1049) | A\* greedy | 95.11 +/- 0.02 | 0.00 +/- 0.00 | 377.56 +/- 14.50 | 377.56 +/- 14.50 | 100.0 +/- 0.0 |
| Held-out layouts (1000-1049) | Q-learning (trained) | 48.16 +/- 12.62 | 43.50 +/- 50.74 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |

Honest summary: `A* greedy` reaches `~95.1%` coverage with `0.00–0.02` collisions in all three scenarios because it performs shortest-path search over the observed map to the nearest unvisited frontier. Tabular `Q-learning` improves substantially over `Random walk` (nearly doubling coverage and cutting collisions by ~95% on the static map), but it does **not** beat `Boustrophedon only` or `A* greedy`—especially on unseen held-out layouts (`48.16%` coverage)—because `(row, col)`-keyed Q-tables memorize cell coordinates from training maps and have no direction signal toward distant unvisited cells when surrounded by visited cells.

See [docs/EVAL.md](docs/EVAL.md) for the full report and plots ([docs/learning_curve.png](docs/learning_curve.png), [docs/method_comparison.png](docs/method_comparison.png)).

## How to Run

### 1. Install dependencies

```bash
pip install -r backend/requirements.txt -r requirements-dev.txt
```

### 2. Run the FastAPI server + browser demo locally

```bash
uvicorn backend.app:app --host 0.0.0.0 --port 3000
```

Then open `http://localhost:3000/` in your browser.

### 3. Train and evaluate the RL benchmark

```bash
python backend/train.py --episodes 300 --sample-map
python backend/evaluate.py --train-episodes 400 --eval-episodes 50
```

### 4. Sync configuration from JSON to JS (if you edit `config/rl_config.json`)

```bash
python scripts/sync_config.py
```

## How to Test

```bash
python -m pytest -v tests/
python scripts/sync_config.py --check
ruff check backend tests scripts
```

## Project Structure

```text
Garuda-OPS/
├── .github/workflows/ci.yml    # GitHub Actions CI (ruff, config check, pytest)
├── config/rl_config.json       # Single source of truth for RL & grid config
├── scripts/sync_config.py      # Generates frontend/js/rl_config.js from rl_config.json
├── backend/
│   ├── __init__.py
│   ├── app.py                  # FastAPI server (/health, /api/*, static frontend)
│   ├── config.py               # Loads config/rl_config.json
│   ├── env.py                  # DroneCoverageEnv (reset/step API, deterministic seeding)
│   ├── agent.py                # QLearningAgent & DroneMemory (JSON safe load, no eval)
│   ├── baselines.py            # RandomWalkPolicy, BoustrophedonPolicy, AStarGreedyPolicy
│   ├── planner.py              # Boustrophedon sweep & energy-aware A* pathfinding
│   ├── dynamic_replanner.py    # D* Lite dynamic replanning module
│   ├── grid.py                 # Grid representation and sample 20x20 map
│   ├── main.py                 # Standalone planner demo script
│   ├── train.py                # Q-learning training loop
│   ├── evaluate.py             # 50-episode evaluation, docs/EVAL.md, PNG plots
│   └── requirements.txt        # Pinned production API dependencies
├── frontend/
│   ├── index.html              # One-click Demo login portal
│   ├── garuda_ops.html         # Simulation UI, "How it learns" panel, "Results" tab
│   ├── css/
│   │   ├── login.css
│   │   └── garuda.css
│   ├── js/
│   │   ├── login.js
│   │   ├── rl_config.js        # Generated from config/rl_config.json
│   │   └── garuda.js           # Canvas simulation, A* + memory visualizer, API Results tab
│   └── vercel.json
├── docs/
│   ├── EVAL.md                 # Generated evaluation report
│   ├── learning_curve.png      # Generated training curves
│   └── method_comparison.png   # Generated method comparison bars + SD error bars
├── results/
│   └── eval_results.json       # Raw reproducible evaluation metrics & curves
├── tests/                      # Pytest suite (env, agent, planners, API, config, branding)
├── pyproject.toml              # Pytest & Ruff configuration
├── render.yaml                 # Render uvicorn deployment config
├── requirements-dev.txt        # Pinned test, lint, and plotting dependencies
└── vercel.json                 # Vercel static routing & /api proxy to Render
```

## Honest Limitations

- **Tabular Q-learning scaling & generalization:** The Q-table keys on `(row, col, 4-neighbors, battery_bin)`. That prevents generalization across unseen obstacle layouts (`seeds 1000–1049`) and gives no gradient toward distant unvisited cells once local neighbors are all visited.
- **Small discrete grid:** Evaluation runs on a discrete `20×20` grid with 4 cardinal moves (`Up/Down/Left/Right`) and `1.0` battery cost per step.
- **Simulated obstacles and sensors:** Dynamic obstacles spawn deterministically on free cells and are sensed locally at 1-cell range; there is no noisy perception, wind, inertia, or 3D kinematics.
- **No real drone hardware:** Everything runs purely in Python and the browser; no telemetry links, flight controllers, or physical UAVs are connected.

## Future Work

- Replace the tabular `(row, col)` Q-table with function approximation (such as DQN or tabular/linear tile features encoding distance and direction to the nearest unvisited frontier) so policies generalize across held-out layouts.
- Extend `DroneCoverageEnv` to support multi-agent RL with inter-drone collision penalties and shared communication constraints.
- Model continuous dynamics, turn energy trade-offs, and partial sensor noise while maintaining reproducible seeded benchmarks.
