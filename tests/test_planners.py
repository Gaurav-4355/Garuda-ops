from backend.baselines import AStarGreedyPolicy, BoustrophedonPolicy
from backend.env import DroneCoverageEnv
from backend.grid import Grid
from backend.planner import astar, boustrophedon_path


def test_astar_returns_optimal_path_on_small_grid():
    grid = Grid(rows=5, cols=5)
    grid.set_start(0, 0)
    # Vertical wall blocking column 1 except at row 3
    for r in (0, 1, 2):
        grid.add_obstacle(r, 1)

    path, cost = astar(grid, (0, 0), (0, 2))
    assert path[0] == (0, 0)
    assert path[-1] == (0, 2)
    # Shortest path around (0..2, 1) goes down to row 3 and back up: length 9 nodes (8 moves)
    assert len(path) == 9
    assert cost > 0
    for r, c in path:
        assert grid.is_free(r, c)


def test_boustrophedon_covers_every_free_cell_on_obstacle_free_grid():
    rows, cols = 6, 6
    grid = Grid(rows=rows, cols=cols)
    grid.set_start(0, 0)
    sweep = boustrophedon_path(grid)
    assert len(sweep) == rows * cols
    assert len(set(sweep)) == rows * cols

    env = DroneCoverageEnv(
        rows=rows,
        cols=cols,
        static_obstacles=[],
        no_fly_zones=[],
        num_dynamic_obstacles=0,
        max_battery=100,
        max_steps=100,
        target_coverage_pct=100.0,
    )
    obs, info = env.reset(seed=0)
    policy = BoustrophedonPolicy()
    policy.reset(env)

    while True:
        action = policy.select_action(obs, env)
        obs, _, terminated, truncated, info = env.step(action)
        if terminated or truncated:
            break

    assert info["coverage_pct"] == 100.0
    assert info["collisions"] == 0
    assert info["steps"] == rows * cols - 1


def test_astar_greedy_achieves_full_coverage_on_obstructed_grid():
    env = DroneCoverageEnv(
        rows=8,
        cols=8,
        num_static_obstacles=8,
        num_no_fly_zones=1,
        num_dynamic_obstacles=0,
        max_battery=200,
        max_steps=200,
        target_coverage_pct=100.0,
    )
    obs, info = env.reset(seed=42)
    policy = AStarGreedyPolicy()
    policy.reset(env)

    while True:
        action = policy.select_action(obs, env)
        obs, _, terminated, truncated, info = env.step(action)
        if terminated or truncated:
            break

    assert info["coverage_pct"] == 100.0
    assert info["collisions"] == 0
