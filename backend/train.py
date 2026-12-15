"""
backend/train.py - Training loop for the tabular QLearningAgent on DroneCoverageEnv.
"""

from __future__ import annotations

import argparse
from typing import Any

try:
    from .agent import DroneMemory, QLearningAgent
    from .config import load_rl_config
    from .env import DroneCoverageEnv
except ImportError:
    from agent import DroneMemory, QLearningAgent
    from config import load_rl_config
    from env import DroneCoverageEnv


def run_episode(
    env: DroneCoverageEnv,
    agent: QLearningAgent,
    seed: int,
    train: bool = True,
    eval_epsilon: float = 0.0,
) -> dict[str, Any]:
    """Execute one episode of DroneCoverageEnv with QLearningAgent."""
    obs, info = env.reset(seed=seed)
    prev_eps = agent.epsilon
    if not train:
        agent.epsilon = eval_epsilon

    total_reward = 0.0
    while True:
        action = agent.choose_action(obs, greedy=(not train and eval_epsilon <= 0.0))
        next_obs, reward, terminated, truncated, info = env.step(action)
        if train:
            agent.learn(obs, action, reward, next_obs, done=terminated)
        obs = next_obs
        total_reward += reward
        if terminated or truncated:
            break

    if not train:
        agent.epsilon = prev_eps

    return {
        "seed": seed,
        "reward": round(total_reward, 4),
        "coverage_pct": float(info["coverage_pct"]),
        "collisions": int(info["collisions"]),
        "steps": int(info["steps"]),
        "battery_used": float(info["battery_used"]),
        "battery_left": float(info["battery_left"]),
        "q_states": len(agent.memory.q_table),
    }


def train_q_learning(
    episodes: int = 300,
    train_seeds: list[int] | None = None,
    env_kwargs: dict[str, Any] | None = None,
    seed: int = 42,
) -> tuple[QLearningAgent, list[dict[str, Any]]]:
    """Train a fresh QLearningAgent over `episodes` and return (agent, curve_history)."""
    cfg = load_rl_config()
    grid_cfg = cfg["grid"]
    merged_env_kwargs: dict[str, Any] = {
        "rows": grid_cfg["rows"],
        "cols": grid_cfg["cols"],
        "max_battery": grid_cfg["max_battery"],
        "max_steps": grid_cfg["max_steps"],
        "step_battery_cost": grid_cfg["step_battery_cost"],
        "target_coverage_pct": grid_cfg["target_coverage_pct"],
        "num_static_obstacles": grid_cfg["num_static_obstacles"],
        "num_no_fly_zones": grid_cfg["num_no_fly_zones"],
        "num_dynamic_obstacles": 0,
    }
    if env_kwargs:
        merged_env_kwargs.update(env_kwargs)

    env = DroneCoverageEnv(**merged_env_kwargs)
    memory = DroneMemory(rows=merged_env_kwargs["rows"], cols=merged_env_kwargs["cols"])
    agent = QLearningAgent(memory=memory, seed=seed)

    seeds = train_seeds if train_seeds is not None else list(range(episodes))
    history: list[dict[str, Any]] = []

    for ep in range(episodes):
        eps = agent.set_episode(ep)
        ep_seed = seeds[ep % len(seeds)]
        metrics = run_episode(env, agent, seed=ep_seed, train=True)
        metrics["episode"] = ep + 1
        metrics["epsilon"] = round(eps, 4)
        history.append(metrics)

    return agent, history


def main() -> int:
    parser = argparse.ArgumentParser(description="Train tabular Q-Learning agent on DroneCoverageEnv")
    parser.add_argument("--episodes", type=int, default=300, help="Number of training episodes")
    parser.add_argument("--dynamic-obstacles", type=int, default=0, help="Number of dynamic obstacles")
    parser.add_argument("--sample-map", action="store_true", help="Train on fixed sample map")
    parser.add_argument("--seed", type=int, default=42, help="Agent RNG seed")
    args = parser.parse_args()

    train_seeds = list(range(100)) if not args.sample_map else [42]
    agent, history = train_q_learning(
        episodes=args.episodes,
        train_seeds=train_seeds,
        env_kwargs={
            "use_sample_map": args.sample_map,
            "num_dynamic_obstacles": args.dynamic_obstacles,
        },
        seed=args.seed,
    )
    last_20 = history[-min(20, len(history)):]
    mean_cov = sum(m["coverage_pct"] for m in last_20) / len(last_20)
    mean_rew = sum(m["reward"] for m in last_20) / len(last_20)
    print(
        f"Training finished ({len(history)} episodes) | "
        f"Q-states={len(agent.memory.q_table)} | "
        f"Last-20 mean coverage={mean_cov:.2f}% | mean reward={mean_rew:.2f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
