import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.env import ACTIONS, DroneCoverageEnv, NEIGHBOR_BLOCKED, NEIGHBOR_UNVISITED, NEIGHBOR_VISITED
from backend.grid import FREE, NO_FLY, OBSTACLE
from backend.rl_agent import DroneMemory, QLearningDrone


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


def test_agent_only_chooses_and_learns_without_env_internals():
    mem = DroneMemory()
    agent = QLearningDrone(memory=mem, mission_num=1, seed=0)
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
