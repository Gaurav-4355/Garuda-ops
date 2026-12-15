"""
backend/env.py - Deterministic Grid-World RL Environment for Drone Coverage

Provides a Gymnasium-compatible reset/step API (`DroneCoverageEnv`) without
requiring gymnasium as a runtime dependency.
"""

from __future__ import annotations

from collections import deque
import random
from typing import Any

import numpy as np

try:
    from .config import load_rl_config
    from .grid import FREE, NO_FLY, OBSTACLE, START, VISITED, Grid, create_sample_map
except ImportError:
    from config import load_rl_config
    from grid import FREE, NO_FLY, OBSTACLE, START, VISITED, Grid, create_sample_map

# Action indices: 0=Up, 1=Down, 2=Left, 3=Right
ACTIONS: tuple[tuple[int, int], ...] = ((-1, 0), (1, 0), (0, -1), (0, 1))
ACTION_NAMES: tuple[str, ...] = ("up", "down", "left", "right")

# Neighbor cell state encodings in observations
NEIGHBOR_UNVISITED = 0
NEIGHBOR_VISITED = 1
NEIGHBOR_BLOCKED = 2

DEFAULT_REWARDS: dict[str, float] = load_rl_config()["rewards"]


class DroneCoverageEnv:
    """
    Deterministic single-drone area-coverage environment.

    Observation tuple:
        (row, col, n_up, n_down, n_left, n_right, battery_bin)
    where each neighbor status is:
        0 = unvisited free cell, 1 = visited cell, 2 = blocked (obstacle / no-fly / out of bounds)
    and battery_bin is:
        0 = low (<=25%), 1 = medium (25%-60%], 2 = high (>60%).
    """

    def __init__(
        self,
        rows: int | None = None,
        cols: int | None = None,
        num_static_obstacles: int | None = None,
        num_dynamic_obstacles: int = 0,
        num_no_fly_zones: int | None = None,
        max_battery: float | None = None,
        max_steps: int | None = None,
        step_battery_cost: float | None = None,
        target_coverage_pct: float | None = None,
        start_pos: tuple[int, int] = (0, 0),
        static_obstacles: list[tuple[int, int]] | None = None,
        no_fly_zones: list[tuple[int, int, int, int]] | None = None,
        dynamic_obstacle_schedule: dict[int, tuple[int, int]] | None = None,
        use_sample_map: bool = False,
        rewards: dict[str, float] | None = None,
    ) -> None:
        cfg = load_rl_config()
        grid_cfg = cfg["grid"]
        rows = int(grid_cfg["rows"] if rows is None else rows)
        cols = int(grid_cfg["cols"] if cols is None else cols)
        max_battery = float(grid_cfg["max_battery"] if max_battery is None else max_battery)
        max_steps = int(grid_cfg["max_steps"] if max_steps is None else max_steps)
        step_battery_cost = float(
            grid_cfg["step_battery_cost"] if step_battery_cost is None else step_battery_cost
        )
        target_coverage_pct = float(
            grid_cfg["target_coverage_pct"] if target_coverage_pct is None else target_coverage_pct
        )

        if rows < 2 or cols < 2:
            raise ValueError("Grid dimensions must be at least 2x2.")
        if max_battery <= 0:
            raise ValueError("max_battery must be positive.")
        if max_steps <= 0:
            raise ValueError("max_steps must be positive.")

        self.rows = rows
        self.cols = cols
        if num_static_obstacles is not None:
            self.num_static_obstacles = max(0, int(num_static_obstacles))
        elif use_sample_map:
            self.num_static_obstacles = 0
        elif rows == grid_cfg["rows"] and cols == grid_cfg["cols"]:
            self.num_static_obstacles = int(grid_cfg["num_static_obstacles"])
        else:
            self.num_static_obstacles = max(0, int(rows * cols * 0.05))

        self.num_dynamic_obstacles = max(0, int(num_dynamic_obstacles))
        if num_no_fly_zones is not None:
            self.num_no_fly_zones = max(0, int(num_no_fly_zones))
        elif use_sample_map:
            self.num_no_fly_zones = 0
        elif rows == grid_cfg["rows"] and cols == grid_cfg["cols"]:
            self.num_no_fly_zones = int(grid_cfg["num_no_fly_zones"])
        elif rows >= 12 and cols >= 12:
            self.num_no_fly_zones = 2
        elif rows >= 6 and cols >= 6:
            self.num_no_fly_zones = 1
        else:
            self.num_no_fly_zones = 0

        self.max_battery = max_battery
        self.max_steps = max_steps
        self.step_battery_cost = step_battery_cost
        self.target_coverage_pct = target_coverage_pct
        self.start_pos = (int(start_pos[0]), int(start_pos[1]))
        if not (0 <= self.start_pos[0] < self.rows and 0 <= self.start_pos[1] < self.cols):
            raise ValueError("start_pos must be inside the grid.")

        self.explicit_static_obstacles = (
            [tuple(p) for p in static_obstacles] if static_obstacles is not None else None
        )
        self.explicit_no_fly_zones = (
            [tuple(z) for z in no_fly_zones] if no_fly_zones is not None else None
        )
        self.explicit_dynamic_schedule = (
            {int(k): tuple(v) for k, v in dynamic_obstacle_schedule.items()}
            if dynamic_obstacle_schedule is not None
            else None
        )
        self.use_sample_map = bool(use_sample_map)

        self.rewards = dict(cfg["rewards"])
        if rewards:
            self.rewards.update({k: float(v) for k, v in rewards.items()})

        self.action_space_n = len(ACTIONS)

        # Runtime episode state (initialized in reset)
        self._rng = random.Random(0)
        self._seed: int | None = None
        self.grid: Grid = Grid(self.rows, self.cols)
        self.static_grid: np.ndarray = np.zeros((self.rows, self.cols), dtype=int)
        self.observed_grid: np.ndarray = np.zeros((self.rows, self.cols), dtype=int)
        self.pos: tuple[int, int] = self.start_pos
        self.visited: set[tuple[int, int]] = set()
        self.battery: float = self.max_battery
        self.steps: int = 0
        self.collisions: int = 0
        self.dynamic_schedule: dict[int, tuple[int, int]] = {}
        self.dynamic_obstacles_spawned: list[tuple[int, int]] = []
        self._goal_reached: bool = False
        self._done: bool = False
        self._total_free: int = 0
        self._grid_list: list[list[int]] = []

    def _count_reachable_free(self, arr: np.ndarray) -> tuple[int, int]:
        """Return (reachable_count, total_free_count) from start_pos using BFS."""
        total_free = int(np.sum((arr == FREE) | (arr == START) | (arr == VISITED)))
        sr, sc = self.start_pos
        if arr[sr, sc] in (OBSTACLE, NO_FLY):
            return 0, total_free
        visited = {(sr, sc)}
        queue: deque[tuple[int, int]] = deque([(sr, sc)])
        while queue:
            r, c = queue.popleft()
            for dr, dc in ACTIONS:
                nr, nc = r + dr, c + dc
                if (
                    0 <= nr < self.rows
                    and 0 <= nc < self.cols
                    and (nr, nc) not in visited
                    and arr[nr, nc] not in (OBSTACLE, NO_FLY)
                ):
                    visited.add((nr, nc))
                    queue.append((nr, nc))
        return len(visited), total_free

    def _build_layout(self) -> Grid:
        """Build static map layout deterministically using self._rng."""
        if self.use_sample_map and self.rows == 20 and self.cols == 20:
            g = create_sample_map(rows=self.rows, cols=self.cols)
            if self.start_pos != (0, 0):
                g.grid[0, 0] = FREE
                g.set_start(*self.start_pos)
            return g

        g = Grid(rows=self.rows, cols=self.cols)
        g.set_start(*self.start_pos)

        # Explicit no-fly zones
        if self.explicit_no_fly_zones is not None:
            for r1, r2, c1, c2 in self.explicit_no_fly_zones:
                r1_c, r2_c = max(0, r1), min(self.rows, r2)
                c1_c, c2_c = max(0, c1), min(self.cols, c2)
                g.add_no_fly_zone(r1_c, r2_c, c1_c, c2_c)
        else:
            zone_h = max(2, min(4, self.rows // 5))
            zone_w = max(2, min(4, self.cols // 5))
            placed = 0
            attempts = 0
            while placed < self.num_no_fly_zones and attempts < 80:
                attempts += 1
                r1 = self._rng.randint(0, max(0, self.rows - zone_h))
                c1 = self._rng.randint(0, max(0, self.cols - zone_w))
                r2, c2 = r1 + zone_h, c1 + zone_w
                if r1 <= self.start_pos[0] < r2 and c1 <= self.start_pos[1] < c2:
                    continue
                candidate = g.grid.copy()
                blocked_any = False
                for rr in range(r1, r2):
                    for cc in range(c1, c2):
                        if candidate[rr, cc] == FREE:
                            candidate[rr, cc] = NO_FLY
                            blocked_any = True
                if not blocked_any:
                    continue
                reach, total = self._count_reachable_free(candidate)
                if reach == total and total > 0:
                    g.grid = candidate
                    placed += 1

        # Explicit static obstacles
        if self.explicit_static_obstacles is not None:
            for r, c in self.explicit_static_obstacles:
                if (r, c) != self.start_pos and 0 <= r < self.rows and 0 <= c < self.cols:
                    g.add_obstacle(r, c)
        else:
            candidates = [
                (r, c)
                for r in range(self.rows)
                for c in range(self.cols)
                if g.grid[r, c] == FREE and (r, c) != self.start_pos
            ]
            self._rng.shuffle(candidates)
            placed = 0
            for r, c in candidates:
                if placed >= self.num_static_obstacles:
                    break
                g.grid[r, c] = OBSTACLE
                reach, total = self._count_reachable_free(g.grid)
                if reach == total and total > 0:
                    placed += 1
                else:
                    g.grid[r, c] = FREE

        return g

    def _build_dynamic_schedule(self) -> dict[int, tuple[int, int]]:
        """Create deterministic mid-mission dynamic obstacle trigger schedule."""
        if self.explicit_dynamic_schedule is not None:
            return dict(self.explicit_dynamic_schedule)
        if self.num_dynamic_obstacles <= 0:
            return {}

        free_cells = [
            (r, c)
            for r in range(self.rows)
            for c in range(self.cols)
            if self.grid.grid[r, c] == FREE and (r, c) != self.start_pos
        ]
        if not free_cells:
            return {}

        self._rng.shuffle(free_cells)
        count = min(self.num_dynamic_obstacles, len(free_cells))
        min_step = max(2, min(15, self.max_steps // 10))
        max_step = max(min_step + count, min(self.max_steps - 1, max(min_step + 1, self.max_steps // 2)))
        available_steps = list(range(min_step, max_step + 1))
        if len(available_steps) < count:
            available_steps = list(range(1, self.max_steps + 1))
        chosen_steps = sorted(self._rng.sample(available_steps, k=min(count, len(available_steps))))

        return {step_num: free_cells[idx] for idx, step_num in enumerate(chosen_steps)}

    def _battery_bin(self) -> int:
        frac = self.battery / self.max_battery if self.max_battery > 0 else 0.0
        if frac <= 0.25:
            return 0
        if frac <= 0.60:
            return 1
        return 2

    def _neighbor_status(self, r: int, c: int) -> int:
        if r < 0 or r >= self.rows or c < 0 or c >= self.cols:
            return NEIGHBOR_BLOCKED
        cell = self._grid_list[r][c]
        if cell in (OBSTACLE, NO_FLY):
            return NEIGHBOR_BLOCKED
        if (r, c) in self.visited or cell in (VISITED, START):
            return NEIGHBOR_VISITED
        return NEIGHBOR_UNVISITED

    def _get_obs(self) -> tuple[int, int, int, int, int, int, int]:
        r, c = self.pos
        n_up = self._neighbor_status(r - 1, c)
        n_down = self._neighbor_status(r + 1, c)
        n_left = self._neighbor_status(r, c - 1)
        n_right = self._neighbor_status(r, c + 1)
        return (r, c, n_up, n_down, n_left, n_right, self._battery_bin())

    def _reveal_neighbors(self, pos: tuple[int, int]) -> None:
        r, c = pos
        g_list = self._grid_list
        obs_arr = self.observed_grid
        rows, cols = self.rows, self.cols
        for dr, dc in ACTIONS:
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols and g_list[nr][nc] == OBSTACLE:
                obs_arr[nr, nc] = OBSTACLE

    def _total_free_count(self) -> int:
        return self._total_free

    def coverage_percentage(self) -> float:
        if self._total_free == 0:
            return 0.0
        return round((len(self.visited) / self._total_free) * 100.0, 2)

    def _build_info(self, termination_reason: str | None = None, coverage_pct: float | None = None) -> dict[str, Any]:
        cov = self.coverage_percentage() if coverage_pct is None else coverage_pct
        return {
            "coverage_pct": cov,
            "collisions": self.collisions,
            "steps": self.steps,
            "battery_left": round(self.battery, 4),
            "battery_used": round(self.max_battery - self.battery, 4),
            "visited_count": len(self.visited),
            "total_free": self._total_free,
            "pos": self.pos,
            "goal_reached": self._goal_reached,
            "dynamic_obstacles_spawned": len(self.dynamic_obstacles_spawned),
            "termination_reason": termination_reason,
        }

    def reset(
        self,
        seed: int | None = None,
        options: dict[str, Any] | None = None,
    ) -> tuple[tuple[int, int, int, int, int, int, int], dict[str, Any]]:
        """Reset environment deterministically for the given seed."""
        del options  # Reserved for Gymnasium API compatibility
        self._seed = seed
        self._rng = random.Random(seed)

        self.grid = self._build_layout()
        self.static_grid = self.grid.grid.copy()
        self.observed_grid = self.grid.grid.copy()
        self._grid_list = self.grid.grid.tolist()
        self._total_free = int(
            np.sum((self.grid.grid == FREE) | (self.grid.grid == VISITED) | (self.grid.grid == START))
        )

        self.pos = self.start_pos
        self.visited = {self.start_pos}
        self.battery = self.max_battery
        self.steps = 0
        self.collisions = 0
        self.dynamic_obstacles_spawned = []
        self.dynamic_schedule = self._build_dynamic_schedule()
        self._goal_reached = False
        self._done = False

        self._reveal_neighbors(self.pos)
        return self._get_obs(), self._build_info()

    def _trigger_dynamic_obstacle_if_scheduled(self) -> None:
        if self.steps not in self.dynamic_schedule:
            return
        obs_r, obs_c = self.dynamic_schedule[self.steps]
        if (obs_r, obs_c) == self.pos or self._grid_list[obs_r][obs_c] != FREE:
            # Deterministically choose an unvisited free cell if original is occupied
            fallback = [
                (r, c)
                for r in range(self.rows)
                for c in range(self.cols)
                if self._grid_list[r][c] == FREE and (r, c) != self.pos
            ]
            if not fallback:
                return
            obs_r, obs_c = self._rng.choice(fallback)
        if self.grid.add_dynamic_obstacle(obs_r, obs_c):
            self._grid_list[obs_r][obs_c] = OBSTACLE
            self._total_free = max(0, self._total_free - 1)
            self.dynamic_obstacles_spawned.append((obs_r, obs_c))

    def step(
        self, action: int
    ) -> tuple[tuple[int, int, int, int, int, int, int], float, bool, bool, dict[str, Any]]:
        """Advance the simulation by one discrete movement action."""
        if self._done:
            raise RuntimeError("Episode has ended; call reset() before calling step().")
        if action not in (0, 1, 2, 3):
            raise ValueError(f"Invalid action {action!r}; expected one of 0, 1, 2, 3.")

        self.steps += 1
        self._trigger_dynamic_obstacle_if_scheduled()

        dr, dc = ACTIONS[action]
        nr, nc = self.pos[0] + dr, self.pos[1] + dc

        # Single place for movement resolution and collision penalty
        if nr < 0 or nr >= self.rows or nc < 0 or nc >= self.cols:
            self.collisions += 1
            reward = self.rewards["obstacle"]
        else:
            cell = self._grid_list[nr][nc]
            if cell == OBSTACLE:
                self.collisions += 1
                self.observed_grid[nr, nc] = OBSTACLE
                reward = self.rewards["obstacle"]
            elif cell == NO_FLY:
                self.collisions += 1
                self.observed_grid[nr, nc] = NO_FLY
                reward = self.rewards["no_fly"]
            else:
                self.pos = (nr, nc)
                if self.pos not in self.visited:
                    self.visited.add(self.pos)
                    self.grid.grid[nr, nc] = VISITED
                    self._grid_list[nr][nc] = VISITED
                    reward = self.rewards["step"] + self.rewards["visit_new"]
                else:
                    reward = self.rewards["step"] + self.rewards["revisit"]

        self._reveal_neighbors(self.pos)
        self.battery = max(0.0, self.battery - self.step_battery_cost)

        cov = self.coverage_percentage()
        terminated = False
        truncated = False
        reason: str | None = None

        if cov >= self.target_coverage_pct:
            if not self._goal_reached:
                self._goal_reached = True
                reward += self.rewards["goal"]
            terminated = True
            reason = "coverage_target_reached"
        elif self.battery <= 0.0:
            terminated = True
            reason = "battery_depleted"
        elif self.steps >= self.max_steps:
            truncated = True
            reason = "max_steps_reached"

        self._done = terminated or truncated
        return self._get_obs(), float(reward), terminated, truncated, self._build_info(reason, cov)
