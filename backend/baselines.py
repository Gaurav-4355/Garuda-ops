"""
backend/baselines.py - Non-learning baseline policies for coverage comparison.

Implements:
1. RandomWalkPolicy
2. BoustrophedonPolicy (fixed lawnmower sweep, no A* or learning)
3. AStarGreedyPolicy (reactive A* shortest path to nearest unvisited cell)
"""

from __future__ import annotations

from collections import deque
import random

try:
    from .env import ACTIONS, NEIGHBOR_BLOCKED, DroneCoverageEnv
    from .grid import NO_FLY, OBSTACLE, Grid
    from .planner import astar, boustrophedon_path
except ImportError:
    from env import ACTIONS, NEIGHBOR_BLOCKED, DroneCoverageEnv
    from grid import NO_FLY, OBSTACLE, Grid
    from planner import astar, boustrophedon_path

DIR_TO_ACTION = {delta: idx for idx, delta in enumerate(ACTIONS)}


class RandomWalkPolicy:
    """Uniformly random valid-index action baseline."""

    def __init__(self, seed: int = 0) -> None:
        self._base_seed = seed
        self._rng = random.Random(seed)

    def reset(self, env: DroneCoverageEnv, seed: int | None = None) -> None:
        del env
        self._rng = random.Random(self._base_seed if seed is None else seed)

    def select_action(self, obs: tuple, env: DroneCoverageEnv) -> int:
        del obs, env
        return self._rng.randint(0, len(ACTIONS) - 1)


class BoustrophedonPolicy:
    """
    Pure boustrophedon (lawnmower) sweep baseline with NO learning and NO A*.

    Computes the row-by-row sweep order over the initial static grid. Moves one
    Manhattan step toward the next sweep waypoint; if blocked locally by a static
    obstacle, tries a non-blocked orthogonal neighbor, and skips a waypoint if
    a dynamic obstacle blocks it or local attempts stall.
    """

    def __init__(self) -> None:
        self.waypoints: list[tuple[int, int]] = []
        self.wp_idx: int = 0
        self.attempts_on_wp: int = 0
        self.last_pos: tuple[int, int] | None = None
        self.last_action: int | None = None

    def reset(self, env: DroneCoverageEnv, seed: int | None = None) -> None:
        del seed
        g = Grid(rows=env.rows, cols=env.cols)
        g.grid = env.static_grid.copy()
        self.waypoints = boustrophedon_path(g)
        self.wp_idx = 0
        self.attempts_on_wp = 0
        self.last_pos = None
        self.last_action = None

    def select_action(self, obs: tuple, env: DroneCoverageEnv) -> int:
        r, c = env.pos

        # If our last move hit an unexpected obstacle (position unchanged), skip that target
        if self.last_pos == env.pos and self.last_action is not None:
            self.attempts_on_wp += 1
            if self.wp_idx < len(self.waypoints):
                dr, dc = ACTIONS[self.last_action]
                if (r + dr, c + dc) == self.waypoints[self.wp_idx]:
                    self.wp_idx += 1
                    self.attempts_on_wp = 0

        # Advance past already visited waypoints
        while self.wp_idx < len(self.waypoints) and self.waypoints[self.wp_idx] in env.visited:
            self.wp_idx += 1
            self.attempts_on_wp = 0

        if self.wp_idx >= len(self.waypoints):
            # Fallback if all waypoints checked
            for i, (dr, dc) in enumerate(ACTIONS):
                nr, nc = r + dr, c + dc
                if 0 <= nr < env.rows and 0 <= nc < env.cols and env.static_grid[nr, nc] not in (OBSTACLE, NO_FLY):
                    self.last_pos = env.pos
                    self.last_action = i
                    return i
            return 0

        if self.attempts_on_wp > 6:
            self.wp_idx += 1
            self.attempts_on_wp = 0
            if self.wp_idx >= len(self.waypoints):
                return 0

        tr, tc = self.waypoints[self.wp_idx]
        dr = tr - r
        dc = tc - c

        preferred: list[int] = []
        if abs(dc) >= abs(dr):
            if dc > 0:
                preferred.append(3)  # Right
            elif dc < 0:
                preferred.append(2)  # Left
            if dr > 0:
                preferred.append(1)  # Down
            elif dr < 0:
                preferred.append(0)  # Up
        else:
            if dr > 0:
                preferred.append(1)
            elif dr < 0:
                preferred.append(0)
            if dc > 0:
                preferred.append(3)
            elif dc < 0:
                preferred.append(2)

        for idx in range(len(ACTIONS)):
            if idx not in preferred:
                preferred.append(idx)

        # Follow static map awareness only (cannot foresee dynamic obstacles until collision)
        chosen = preferred[0]
        for idx in preferred:
            adr, adc = ACTIONS[idx]
            nr, nc = r + adr, c + adc
            if 0 <= nr < env.rows and 0 <= nc < env.cols and env.static_grid[nr, nc] not in (OBSTACLE, NO_FLY):
                chosen = idx
                break

        self.attempts_on_wp += 1
        self.last_pos = env.pos
        self.last_action = chosen
        return chosen


class AStarGreedyPolicy:
    """
    A* greedy coverage planner: repeatedly finds the nearest unvisited cell
    on the observed map via BFS and plans an A* shortest path to it.
    Replans immediately whenever a newly sensed dynamic obstacle blocks its path.
    """

    def __init__(self) -> None:
        self.planned_path: list[tuple[int, int]] = []
        self.prev_dir: tuple[int, int] | None = None

    def reset(self, env: DroneCoverageEnv, seed: int | None = None) -> None:
        del env, seed
        self.planned_path = []
        self.prev_dir = None

    def _nearest_unvisited(self, env: DroneCoverageEnv) -> tuple[int, int] | None:
        obs_arr = env.observed_grid
        visited_bfs = {env.pos}
        queue: deque[tuple[int, int]] = deque([env.pos])
        while queue:
            r, c = queue.popleft()
            if (r, c) not in env.visited and obs_arr[r, c] not in (OBSTACLE, NO_FLY):
                return (r, c)
            for dr, dc in ACTIONS:
                nr, nc = r + dr, c + dc
                if (
                    0 <= nr < env.rows
                    and 0 <= nc < env.cols
                    and (nr, nc) not in visited_bfs
                    and obs_arr[nr, nc] not in (OBSTACLE, NO_FLY)
                ):
                    visited_bfs.add((nr, nc))
                    queue.append((nr, nc))
        return None

    def select_action(self, obs: tuple, env: DroneCoverageEnv) -> int:
        neighbor_statuses = obs[2:6]
        r, c = env.pos

        # Invalidate planned path if next step is now observed blocked
        if self.planned_path:
            nr, nc = self.planned_path[0]
            delta = (nr - r, nc - c)
            act_idx = DIR_TO_ACTION.get(delta)
            if act_idx is None or neighbor_statuses[act_idx] == NEIGHBOR_BLOCKED:
                self.planned_path = []

        if not self.planned_path:
            target = self._nearest_unvisited(env)
            if target is not None:
                obs_grid = Grid(rows=env.rows, cols=env.cols)
                obs_grid.grid = env.observed_grid.copy()
                path, _ = astar(obs_grid, env.pos, target, prev_direction=self.prev_dir)
                if len(path) >= 2:
                    self.planned_path = path[1:]

        if self.planned_path:
            nr, nc = self.planned_path.pop(0)
            delta = (nr - r, nc - c)
            if delta in DIR_TO_ACTION:
                self.prev_dir = delta
                return DIR_TO_ACTION[delta]

        # Fallback: pick any non-blocked neighbor
        for idx in range(len(ACTIONS)):
            if neighbor_statuses[idx] != NEIGHBOR_BLOCKED:
                self.prev_dir = ACTIONS[idx]
                return idx
        return 0
