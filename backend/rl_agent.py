"""
rl_agent.py - Q-Learning Agent for Drone Coverage

Contains Q-table memory and Q-Learning action selection / Bellman update logic.
All environment simulation lives in backend/env.py (`DroneCoverageEnv`).
"""

import json
import math
import os
import random

try:
    from .env import ACTIONS, DroneCoverageEnv
except ImportError:
    from env import ACTIONS, DroneCoverageEnv

# ─────────────────────────────────────────────────────────────
# CONSTANTS (will be centralized into config/rl_config.json in Step 3)
# ─────────────────────────────────────────────────────────────
ROWS, COLS = 20, 20

ALPHA = 0.3
GAMMA = 0.9
EPSILON_START = 0.9
EPSILON_DECAY = 0.3
EPSILON_MIN = 0.05

MEMORY_FILE = "drone_memory.json"


# ─────────────────────────────────────────────────────────────
# Q-TABLE (Persistent Memory)
# ─────────────────────────────────────────────────────────────
class DroneMemory:
    """Persistent Q-table and mission history storage."""

    def __init__(self):
        self.q_table = {}
        self.danger_map = {}
        self.obstacle_memory = []
        self.mission_count = 0
        self.mission_history = []

    @staticmethod
    def _state_key(state):
        if isinstance(state, str):
            return state
        return ",".join(str(x) for x in state)

    def get_q(self, state, action_idx):
        key = self._state_key(state)
        if key not in self.q_table:
            self.q_table[key] = [0.0] * len(ACTIONS)
        return self.q_table[key][action_idx]

    def set_q(self, state, action_idx, value):
        key = self._state_key(state)
        if key not in self.q_table:
            self.q_table[key] = [0.0] * len(ACTIONS)
        self.q_table[key][action_idx] = float(value)

    def best_action(self, state, rng=None):
        key = self._state_key(state)
        chooser = rng if rng is not None else random
        if key not in self.q_table:
            return chooser.randint(0, len(ACTIONS) - 1)
        q_vals = self.q_table[key]
        max_q = max(q_vals)
        best_actions = [i for i, q in enumerate(q_vals) if q == max_q]
        return chooser.choice(best_actions)

    def record_obstacle(self, r, c, mission=1):
        """Remember a discovered obstacle and update local danger scores."""
        del mission
        if (r, c) not in self.obstacle_memory:
            self.obstacle_memory.append((r, c))

        for dr in range(-2, 3):
            for dc in range(-2, 3):
                nr, nc = r + dr, c + dc
                if 0 <= nr < ROWS and 0 <= nc < COLS:
                    dist = math.sqrt(dr**2 + dc**2)
                    penalty = 50.0 / (dist + 0.5)
                    key = (nr, nc)
                    self.danger_map[key] = self.danger_map.get(key, 0.0) + penalty

    def get_danger(self, r, c):
        return self.danger_map.get((r, c), 0.0)

    def record_mission(self, coverage, battery_used, steps, replannings, obstacles_found):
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

    def save(self, filepath=MEMORY_FILE):
        data = {
            "q_table": self.q_table,
            "danger_map": {f"{r},{c}": v for (r, c), v in self.danger_map.items()},
            "obstacle_memory": self.obstacle_memory,
            "mission_count": self.mission_count,
            "mission_history": self.mission_history,
        }
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def load(self, filepath=MEMORY_FILE):
        if not os.path.exists(filepath):
            return False
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.q_table = data.get("q_table", {})
        parsed_danger = {}
        for k, v in data.get("danger_map", {}).items():
            clean = k.strip("() ")
            parts = [p.strip() for p in clean.split(",") if p.strip()]
            if len(parts) == 2:
                parsed_danger[(int(parts[0]), int(parts[1]))] = float(v)
        self.danger_map = parsed_danger
        self.obstacle_memory = [tuple(o) for o in data.get("obstacle_memory", [])]
        self.mission_count = int(data.get("mission_count", 0))
        self.mission_history = data.get("mission_history", [])
        return True


# ─────────────────────────────────────────────────────────────
# Q-LEARNING AGENT (Action selection & learning only)
# ─────────────────────────────────────────────────────────────
class QLearningDrone:
    """
    Tabular Q-Learning agent.
    Environment dynamics are handled externally by DroneCoverageEnv.
    """

    def __init__(self, grid_data=None, memory: DroneMemory = None, mission_num: int = 1, seed: int | None = None):
        del grid_data  # Kept only for temporary backward signature compatibility
        self.memory = memory if memory is not None else DroneMemory()
        self.mission_num = mission_num
        self._rng = random.Random(seed)
        self.epsilon = max(EPSILON_MIN, EPSILON_START - EPSILON_DECAY * (mission_num - 1))

    def choose_action(self, state) -> int:
        """Select an action using epsilon-greedy exploration."""
        if self._rng.random() < self.epsilon:
            return self._rng.randint(0, len(ACTIONS) - 1)
        return self.memory.best_action(state, rng=self._rng)

    def learn(self, state, action_idx: int, reward: float, next_state, done: bool = False) -> float:
        """Apply one Q-learning Bellman update and return updated Q-value."""
        old_q = self.memory.get_q(state, action_idx)
        if done:
            target = reward
        else:
            best_next_q = max(self.memory.get_q(next_state, i) for i in range(len(ACTIONS)))
            target = reward + GAMMA * best_next_q
        new_q = old_q + ALPHA * (target - old_q)
        self.memory.set_q(state, action_idx, new_q)
        return new_q


def run_rl_missions(num_missions=3, steps_per_mission=400, seed=42):
    memory = DroneMemory()
    env = DroneCoverageEnv(
        rows=ROWS,
        cols=COLS,
        max_battery=500.0,
        max_steps=steps_per_mission,
        use_sample_map=True,
        num_dynamic_obstacles=2,
    )

    for mission in range(memory.mission_count + 1, memory.mission_count + num_missions + 1):
        obs, info = env.reset(seed=seed + mission)
        agent = QLearningDrone(memory=memory, mission_num=mission, seed=seed + mission)
        total_reward = 0.0
        while True:
            action = agent.choose_action(obs)
            next_obs, reward, terminated, truncated, info = env.step(action)
            agent.learn(obs, action, reward, next_obs, done=terminated)
            obs = next_obs
            total_reward += reward
            if terminated or truncated:
                break

        memory.record_mission(
            coverage=info["coverage_pct"],
            battery_used=info["battery_used"],
            steps=info["steps"],
            replannings=info["collisions"],
            obstacles_found=info["dynamic_obstacles_spawned"],
        )
    return memory
