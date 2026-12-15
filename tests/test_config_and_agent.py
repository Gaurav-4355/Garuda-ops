import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agent import DroneMemory, QLearningAgent
from backend.config import load_rl_config
from backend.env import DroneCoverageEnv


def test_python_and_js_configs_match():
    cfg = load_rl_config()
    js_path = ROOT / "frontend" / "js" / "rl_config.js"
    assert js_path.exists(), "frontend/js/rl_config.js missing; run scripts/sync_config.py"

    js_text = js_path.read_text(encoding="utf-8")
    match = re.search(r"window\.RL_CONFIG\s*=\s*(\{.*\})\s*;", js_text, flags=re.DOTALL)
    assert match is not None, "Could not parse window.RL_CONFIG from rl_config.js"
    js_cfg = json.loads(match.group(1))
    assert js_cfg == cfg

    agent = QLearningAgent()
    assert agent.alpha == cfg["q_learning"]["alpha"]
    assert agent.gamma == cfg["q_learning"]["gamma"]
    assert agent.epsilon_start == cfg["q_learning"]["epsilon_start"]
    assert agent.epsilon_decay == cfg["q_learning"]["epsilon_decay"]
    assert agent.epsilon_min == cfg["q_learning"]["epsilon_min"]

    env = DroneCoverageEnv()
    assert env.rows == cfg["grid"]["rows"]
    assert env.cols == cfg["grid"]["cols"]
    assert env.max_battery == cfg["grid"]["max_battery"]
    assert env.rewards == cfg["rewards"]

    garuda_js = (ROOT / "frontend" / "js" / "garuda.js").read_text(encoding="utf-8")
    assert "window.RL_CONFIG" in garuda_js
    assert "ALPHA=0.45" not in garuda_js
    assert "MAX_BATT=1200" not in garuda_js


def test_drone_memory_load_without_eval(tmp_path):
    mem_file = tmp_path / "memory.json"
    mem = DroneMemory(rows=10, cols=10)
    state = (1, 2, 0, 1, 2, 0, 2)
    mem.set_q(state, 3, 12.5)
    mem.record_obstacle(4, 5, mission=1)
    mem.record_mission(88.5, 120.0, 150, 2, 1)
    mem.save(mem_file)

    raw = json.loads(mem_file.read_text(encoding="utf-8"))
    assert "4,5" in raw["danger_map"]

    loaded = DroneMemory(rows=10, cols=10)
    assert loaded.load(mem_file) is True
    assert loaded.get_q(state, 3) == 12.5
    assert loaded.get_danger(4, 5) == mem.get_danger(4, 5)
    assert loaded.obstacle_memory == [(4, 5)]
    assert loaded.mission_count == 1

    # Ensure no eval() call remains anywhere in backend/
    for py_file in (ROOT / "backend").glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        eval_calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "eval"
        ]
        assert not eval_calls, f"Forbidden eval() call found in {py_file}"


def test_q_update_hand_computed():
    mem = DroneMemory(rows=5, cols=5)
    agent = QLearningAgent(memory=mem, alpha=0.5, gamma=0.9, seed=1)
    s0 = (0, 0, 2, 0, 2, 0, 2)
    s1 = (0, 1, 2, 0, 1, 0, 2)
    mem.set_q(s0, 3, 2.0)
    mem.set_q(s1, 0, 1.0)
    mem.set_q(s1, 1, 10.0)
    mem.set_q(s1, 2, 4.0)
    mem.set_q(s1, 3, 3.0)

    # Q(s0, 3) <- 2.0 + 0.5 * (9.5 + 0.9 * 10.0 - 2.0) = 2.0 + 0.5 * 16.5 = 10.25
    updated = agent.learn(s0, 3, reward=9.5, next_state=s1, done=False)
    assert abs(updated - 10.25) < 1e-9
    assert abs(mem.get_q(s0, 3) - 10.25) < 1e-9

    # Terminal update ignores future Q-values: 10.25 + 0.5 * (50.0 - 10.25) = 30.125
    term_updated = agent.learn(s0, 3, reward=50.0, next_state=s1, done=True)
    assert abs(term_updated - 30.125) < 1e-9


def test_epsilon_schedule_monotonic_and_clamped():
    agent = QLearningAgent(epsilon_start=0.9, epsilon_decay=0.5, epsilon_min=0.1)
    assert abs(agent.set_episode(0) - 0.9) < 1e-9
    assert abs(agent.set_episode(1) - 0.45) < 1e-9
    assert abs(agent.set_episode(2) - 0.225) < 1e-9
    assert abs(agent.set_episode(10) - 0.1) < 1e-9
