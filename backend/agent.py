"""
backend/agent.py - Tabular Q-Learning Agent and Persistent Memory

Contains `DroneMemory` (Q-table & safe JSON persistence without eval) and
`QLearningAgent` (action selection & Bellman Q-updates only; no environment logic).
"""

from __future__ import annotations

import json
import math
import os
import random
from typing import Any

try:
    from .config import load_rl_config
    from .env import ACTIONS
except ImportError:
    from config import load_rl_config
    from env import ACTIONS

MEMORY_FILE = "drone_memory.json"


class DroneMemory:
    """Persistent Q-table, danger map, and mission history storage."""

    def __init__(self, rows: int | None = None, cols: int | None = None) -> None:
        cfg = load_rl_config()
        self.rows = int(rows if rows is not None else cfg["grid"]["rows"])
        self.cols = int(cols if cols is not None else cfg["grid"]["cols"])
        self.q_table: dict[str, list[float]] = {}
        self.danger_map: dict[tuple[int, int], float] = {}
        self.obstacle_memory: list[tuple[int, int]] = []
        self.mission_count: int = 0
        self.mission_history: list[dict[str, Any]] = []

    @staticmethod
    def state_to_key(state: Any) -> str:
        """Convert a state tuple/sequence into a canonical JSON-safe string key."""
        if isinstance(state, str):
            return state
        return ",".join(str(x) for x in state)

    @staticmethod
    def parse_coord_key(key: str) -> tuple[int, int]:
        """Safely parse a coordinate key like 'r,c' (or legacy '(r, c)') without eval()."""
        cleaned = key.strip().lstrip("(").rstrip(")")
        parts = [p.strip() for p in cleaned.split(",") if p.strip()]
        if len(parts) != 2:
            raise ValueError(f"Invalid coordinate key: {key!r}")
        return int(parts[0]), int(parts[1])

    def get_q(self, state: Any, action_idx: int) -> float:
        key = self.state_to_key(state)
        if key not in self.q_table:
            self.q_table[key] = [0.0] * len(ACTIONS)
        return self.q_table[key][action_idx]

    def set_q(self, state: Any, action_idx: int, value: float) -> None:
        key = self.state_to_key(state)
        if key not in self.q_table:
            self.q_table[key] = [0.0] * len(ACTIONS)
        self.q_table[key][action_idx] = float(value)

    def best_action(self, state: Any, rng: random.Random | None = None) -> int:
        key = self.state_to_key(state)
        chooser = rng if rng is not None else random
        if key not in self.q_table:
            return chooser.randint(0, len(ACTIONS) - 1)
        q_vals = self.q_table[key]
        max_q = max(q_vals)
        best_indices = [i for i, q in enumerate(q_vals) if q == max_q]
        return chooser.choice(best_indices)

    def record_obstacle(self, r: int, c: int, mission: int = 1) -> None:
        """Record a discovered obstacle and update proximity danger scores."""
        del mission
        if (r, c) not in self.obstacle_memory:
            self.obstacle_memory.append((r, c))

        for dr in range(-2, 3):
            for dc in range(-2, 3):
                nr, nc = r + dr, c + dc
                if 0 <= nr < self.rows and 0 <= nc < self.cols:
                    dist = math.sqrt(dr**2 + dc**2)
                    penalty = 50.0 / (dist + 0.5)
                    coord = (nr, nc)
                    self.danger_map[coord] = self.danger_map.get(coord, 0.0) + penalty

    def get_danger(self, r: int, c: int) -> float:
        return self.danger_map.get((r, c), 0.0)

    def record_mission(
        self,
        coverage: float,
        battery_used: float,
        steps: int,
        replannings: int,
        obstacles_found: int,
    ) -> None:
        self.mission_count += 1
        self.mission_history.append({
            "mission": self.mission_count,
            "coverage": round(coverage, 2),
            "battery_used": round(battery_used, 1),
            "steps": steps,
            "replannings": replannings,
            "obstacles_found": obstacles_found,
            "known_obstacles": len(self.obstacle_memory),
        })

    def save(self, filepath: str | os.PathLike[str] = MEMORY_FILE) -> None:
        data = {
            "q_table": self.q_table,
            "danger_map": {f"{r},{c}": v for (r, c), v in self.danger_map.items()},
            "obstacle_memory": [list(o) for o in self.obstacle_memory],
            "mission_count": self.mission_count,
            "mission_history": self.mission_history,
        }
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def load(self, filepath: str | os.PathLike[str] = MEMORY_FILE) -> bool:
        if not os.path.exists(filepath):
            return False
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.q_table = {
            str(k): [float(x) for x in v]
            for k, v in data.get("q_table", {}).items()
        }
        parsed_danger: dict[tuple[int, int], float] = {}
        for k, v in data.get("danger_map", {}).items():
            parsed_danger[self.parse_coord_key(str(k))] = float(v)
        self.danger_map = parsed_danger
        self.obstacle_memory = [(int(o[0]), int(o[1])) for o in data.get("obstacle_memory", [])]
        self.mission_count = int(data.get("mission_count", 0))
        self.mission_history = list(data.get("mission_history", []))
        return True


class QLearningAgent:
    """
    Tabular Q-learning agent reading hyperparameters from config/rl_config.json.
    Only selects actions and performs Q-table Bellman updates.
    """

    def __init__(
        self,
        memory: DroneMemory | None = None,
        alpha: float | None = None,
        gamma: float | None = None,
        epsilon_start: float | None = None,
        epsilon_decay: float | None = None,
        epsilon_min: float | None = None,
        seed: int | None = None,
    ) -> None:
        cfg = load_rl_config()["q_learning"]
        self.memory = memory if memory is not None else DroneMemory()
        self.alpha = float(cfg["alpha"] if alpha is None else alpha)
        self.gamma = float(cfg["gamma"] if gamma is None else gamma)
        self.epsilon_start = float(cfg["epsilon_start"] if epsilon_start is None else epsilon_start)
        self.epsilon_decay = float(cfg["epsilon_decay"] if epsilon_decay is None else epsilon_decay)
        self.epsilon_min = float(cfg["epsilon_min"] if epsilon_min is None else epsilon_min)
        self.num_actions = len(ACTIONS)
        self._rng = random.Random(seed)
        self.epsilon = self.epsilon_start

    def epsilon_for_episode(self, episode: int) -> float:
        """Compute exponential-decay epsilon for a 0-indexed episode."""
        ep = max(0, int(episode))
        return max(self.epsilon_min, self.epsilon_start * (self.epsilon_decay ** ep))

    def set_episode(self, episode: int) -> float:
        """Update and return epsilon for the given 0-indexed episode."""
        self.epsilon = self.epsilon_for_episode(episode)
        return self.epsilon

    def choose_action(self, state: Any, greedy: bool = False) -> int:
        """Select an action using epsilon-greedy exploration (or pure greedy if greedy=True)."""
        if not greedy and self._rng.random() < self.epsilon:
            return self._rng.randint(0, self.num_actions - 1)
        return self.memory.best_action(state, rng=self._rng)

    def learn(
        self,
        state: Any,
        action: int,
        reward: float,
        next_state: Any,
        done: bool = False,
    ) -> float:
        """Update Q(state, action) using standard 1-step Q-learning and return new Q-value."""
        old_q = self.memory.get_q(state, action)
        if done:
            target = float(reward)
        else:
            best_next = max(self.memory.get_q(next_state, a) for a in range(self.num_actions))
            target = float(reward) + self.gamma * best_next
        new_q = old_q + self.alpha * (target - old_q)
        self.memory.set_q(state, action, new_q)
        return new_q
