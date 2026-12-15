from backend.agent import DroneMemory, QLearningAgent
from backend.env import ACTIONS, DroneCoverageEnv, NEIGHBOR_BLOCKED


def test_env_reset_step_signature_and_info_keys():
    env = DroneCoverageEnv(rows=10, cols=10, num_static_obstacles=5, num_dynamic_obstacles=2, max_battery=100)
    obs, info = env.reset(seed=42)
    assert isinstance(obs, tuple)
    assert len(obs) == 7
    for key in ("coverage_pct", "collisions", "steps", "battery_left"):
        assert key in info

    next_obs, reward, terminated, truncated, step_info = env.step(3)
    assert isinstance(next_obs, tuple)
    assert len(next_obs) == 7
    assert isinstance(reward, float)
    assert isinstance(terminated, bool)
    assert isinstance(truncated, bool)
    for key in ("coverage_pct", "collisions", "steps", "battery_left"):
        assert key in step_info


def test_env_determinism_same_seed():
    kwargs = dict(rows=12, cols=12, num_static_obstacles=10, num_dynamic_obstacles=3, num_no_fly_zones=1, max_battery=150)
    env1 = DroneCoverageEnv(**kwargs)
    env2 = DroneCoverageEnv(**kwargs)

    obs1, info1 = env1.reset(seed=1234)
    obs2, info2 = env2.reset(seed=1234)
    assert obs1 == obs2
    assert info1 == info2
    assert (env1.grid.grid == env2.grid.grid).all()
    assert env1.dynamic_schedule == env2.dynamic_schedule

    actions = [3, 1, 3, 1, 2, 0, 3, 3, 1, 2, 1, 3] * 5
    for act in actions:
        r1 = env1.step(act)
        r2 = env2.step(act)
        assert r1 == r2
        if r1[2] or r1[3]:
            break


def test_env_different_seeds_differ():
    env1 = DroneCoverageEnv(rows=12, cols=12, num_static_obstacles=12, num_no_fly_zones=1)
    env2 = DroneCoverageEnv(rows=12, cols=12, num_static_obstacles=12, num_no_fly_zones=1)
    env1.reset(seed=1)
    env2.reset(seed=2)
    assert not (env1.grid.grid == env2.grid.grid).all()


def test_env_configurable_obstacles_nofly_and_neighbors():
    env = DroneCoverageEnv(
        rows=5,
        cols=5,
        static_obstacles=[(0, 1)],
        no_fly_zones=[(1, 2, 0, 1)],
        num_dynamic_obstacles=0,
        max_battery=50,
    )
    obs, _ = env.reset(seed=7)
    # Start is (0, 0). Up=(-1,0) blocked, Down=(1,0) NO_FLY blocked, Left=(0,-1) blocked, Right=(0,1) OBSTACLE blocked
    assert obs == (0, 0, NEIGHBOR_BLOCKED, NEIGHBOR_BLOCKED, NEIGHBOR_BLOCKED, NEIGHBOR_BLOCKED, 2)

    # Attempting to move into obstacle increments collisions and does not move
    _, reward_obs, _, _, info_obs = env.step(3)
    assert info_obs["collisions"] == 1
    assert info_obs["pos"] == (0, 0)
    assert reward_obs == env.rewards["obstacle"]

    # Attempting to move into no-fly increments collisions and applies no_fly reward
    _, reward_nfz, _, _, info_nfz = env.step(1)
    assert info_nfz["collisions"] == 2
    assert info_nfz["pos"] == (0, 0)
    assert reward_nfz == env.rewards["no_fly"]


def test_dynamic_obstacle_blocks_movement_and_counts_collision():
    env = DroneCoverageEnv(
        rows=4,
        cols=4,
        static_obstacles=[],
        no_fly_zones=[],
        dynamic_obstacle_schedule={1: (0, 1)},
        max_battery=20,
        max_steps=20,
    )
    env.reset(seed=0)
    # On step 1, dynamic obstacle spawns at (0, 1) before move is resolved -> moving right collides
    _, reward, _, _, info = env.step(3)
    assert info["collisions"] == 1
    assert info["pos"] == (0, 0)
    assert info["dynamic_obstacles_spawned"] == 1
    assert reward == env.rewards["obstacle"]


def test_reward_values_for_all_events():
    env = DroneCoverageEnv(
        rows=2,
        cols=3,
        static_obstacles=[(0, 2)],
        no_fly_zones=[(1, 2, 0, 1)],
        num_dynamic_obstacles=0,
        max_battery=50,
        max_steps=50,
        target_coverage_pct=100.0,
    )
    # Free cells: (0,0), (0,1), (1,1), (1,2) -> 4 cells; start (0,0) already visited
    env.reset(seed=0)
    r = env.rewards

    # 1) Visit new cell (0,1)
    _, rew_new, term, trunc, info = env.step(3)
    assert rew_new == r["step"] + r["visit_new"]
    assert not term and not trunc

    # 2) Revisit (0,0)
    _, rew_revisit, term, trunc, info = env.step(2)
    assert rew_revisit == r["step"] + r["revisit"]
    assert not term and not trunc

    # 3) Out of bounds (up from 0,0) -> obstacle penalty once
    _, rew_oob, _, _, info = env.step(0)
    assert rew_oob == r["obstacle"]
    assert info["collisions"] == 1

    # 4) No-fly zone (down from 0,0 to 1,0) -> no_fly penalty once
    _, rew_nfz, _, _, info = env.step(1)
    assert rew_nfz == r["no_fly"]
    assert info["collisions"] == 2

    # 5) Static obstacle: move to (0,1), then try (0,2)
    env.step(3)
    _, rew_obs, _, _, info = env.step(3)
    assert rew_obs == r["obstacle"]
    assert info["collisions"] == 3

    # 6) Visit remaining cells (1,1) then (1,2) -> 100% coverage triggers goal bonus once
    env.step(1)  # (1,1) -> 3/4 = 75%
    _, rew_goal, term, trunc, info = env.step(3)  # (1,2) -> 4/4 = 100%
    assert info["coverage_pct"] == 100.0
    assert info["goal_reached"] is True
    assert term is True and trunc is False
    assert rew_goal == r["step"] + r["visit_new"] + r["goal"]


def test_termination_by_battery_and_by_coverage_and_truncation():
    # Termination by battery
    env_batt = DroneCoverageEnv(
        rows=5,
        cols=5,
        static_obstacles=[],
        no_fly_zones=[],
        max_battery=3,
        max_steps=50,
        target_coverage_pct=95.0,
    )
    env_batt.reset(seed=0)
    for step_idx in range(3):
        _, _, term, trunc, info = env_batt.step(3)
        if step_idx < 2:
            assert not term and not trunc
    assert info["battery_left"] == 0.0
    assert term is True
    assert trunc is False
    assert info["termination_reason"] == "battery_depleted"

    # Termination by coverage target
    env_cov = DroneCoverageEnv(
        rows=2,
        cols=2,
        static_obstacles=[],
        no_fly_zones=[],
        max_battery=50,
        max_steps=50,
        target_coverage_pct=100.0,
    )
    env_cov.reset(seed=0)
    env_cov.step(3)  # (0,1)
    env_cov.step(1)  # (1,1)
    _, _, term, trunc, info = env_cov.step(2)  # (1,0) -> 4/4 = 100%
    assert info["coverage_pct"] == 100.0
    assert term is True
    assert trunc is False
    assert info["termination_reason"] == "coverage_target_reached"

    # Truncation by max_steps
    env_trunc = DroneCoverageEnv(
        rows=5,
        cols=5,
        static_obstacles=[],
        no_fly_zones=[],
        max_battery=100,
        max_steps=2,
        target_coverage_pct=95.0,
    )
    env_trunc.reset(seed=0)
    _, _, term, trunc, _ = env_trunc.step(3)
    assert not term and not trunc
    _, _, term, trunc, info = env_trunc.step(3)
    assert term is False
    assert trunc is True
    assert info["termination_reason"] == "max_steps_reached"


def test_agent_only_chooses_and_learns_without_env_internals():
    mem = DroneMemory()
    agent = QLearningAgent(memory=mem, seed=0)
    assert not hasattr(agent, "grid")
    assert not hasattr(agent, "battery")
    assert not hasattr(agent, "visited")

    env = DroneCoverageEnv(rows=5, cols=5, static_obstacles=[], no_fly_zones=[], max_battery=20)
    obs, _ = env.reset(seed=0)
    action = agent.choose_action(obs)
    assert action in range(len(ACTIONS))
    next_obs, reward, terminated, truncated, _ = env.step(action)
    q_new = agent.learn(obs, action, reward, next_obs, done=terminated)
    assert isinstance(q_new, float)
    assert len(mem.q_table) >= 1
