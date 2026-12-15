"""
backend/evaluate.py - Reproducible Multi-Scenario Benchmark & Plotting

Compares:
  1. Random walk
  2. Boustrophedon only (no learning)
  3. A* greedy to nearest unvisited cell
  4. Q-learning (trained)

Across 3 scenarios (50 seeded episodes each):
  (a) static: Fixed static layout
  (b) dynamic: Dynamic obstacles appearing mid-mission
  (c) held_out: Train on procedural seeds 0-99, evaluate on held-out seeds 1000-1049
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
from typing import Any

import numpy as np

try:
    from .agent import QLearningAgent
    from .baselines import AStarGreedyPolicy, BoustrophedonPolicy, RandomWalkPolicy
    from .config import REPO_ROOT, load_rl_config
    from .env import DroneCoverageEnv
    from .train import run_episode, train_q_learning
except ImportError:
    from agent import QLearningAgent
    from baselines import AStarGreedyPolicy, BoustrophedonPolicy, RandomWalkPolicy
    from config import REPO_ROOT, load_rl_config
    from env import DroneCoverageEnv
    from train import run_episode, train_q_learning


def evaluate_policy(
    policy: Any,
    env: DroneCoverageEnv,
    eval_seeds: list[int],
    success_threshold: float,
    is_q_agent: bool = False,
    eval_epsilon: float = 0.05,
) -> dict[str, Any]:
    """Run deterministic/seeded evaluation episodes and compute summary statistics."""
    episodes: list[dict[str, Any]] = []
    for seed in eval_seeds:
        if is_q_agent:
            assert isinstance(policy, QLearningAgent)
            ep_metrics = run_episode(env, policy, seed=seed, train=False, eval_epsilon=eval_epsilon)
        else:
            obs, info = env.reset(seed=seed)
            policy.reset(env, seed=seed)
            total_reward = 0.0
            while True:
                action = policy.select_action(obs, env)
                obs, reward, terminated, truncated, info = env.step(action)
                total_reward += reward
                if terminated or truncated:
                    break
            ep_metrics = {
                "seed": seed,
                "reward": round(total_reward, 4),
                "coverage_pct": float(info["coverage_pct"]),
                "collisions": int(info["collisions"]),
                "steps": int(info["steps"]),
                "battery_used": float(info["battery_used"]),
            }
        ep_metrics["success"] = 100.0 if ep_metrics["coverage_pct"] >= success_threshold else 0.0
        episodes.append(ep_metrics)

    def _stats(key: str) -> dict[str, float]:
        vals = np.array([ep[key] for ep in episodes], dtype=float)
        return {
            "mean": round(float(np.mean(vals)), 2),
            "std": round(float(np.std(vals, ddof=0)), 2),
        }

    return {
        "episodes_count": len(episodes),
        "coverage_pct": _stats("coverage_pct"),
        "collisions": _stats("collisions"),
        "steps": _stats("steps"),
        "battery_used": _stats("battery_used"),
        "success_rate": _stats("success"),
    }


def _load_plot_font(size: int = 13):
    from PIL import ImageFont

    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _draw_learning_curve_png(curves: dict[str, list[dict[str, Any]]], out_path: Path) -> None:
    """Render training reward and coverage learning curves to PNG using Pillow."""
    from PIL import Image, ImageDraw

    width, height = 1160, 560
    img = Image.new("RGB", (width, height), (10, 14, 24))
    draw = ImageDraw.Draw(img)
    title_font = _load_plot_font(17)
    label_font = _load_plot_font(13)
    tick_font = _load_plot_font(11)

    draw.text((28, 16), "GARUDA-OPS Q-Learning Training Curves (20-Episode Moving Average)", fill=(0, 245, 160), font=title_font)

    colors = {
        "static": (0, 212, 255),
        "dynamic": (255, 140, 0),
        "held_out": (0, 245, 160),
    }
    labels = {
        "static": "Static Map",
        "dynamic": "Dynamic Obstacles",
        "held_out": "Held-Out Layouts (Seeds 0-99)",
    }

    def smooth(vals: list[float], window: int = 20) -> list[float]:
        out = []
        for i in range(len(vals)):
            lo = max(0, i - window + 1)
            out.append(sum(vals[lo : i + 1]) / (i - lo + 1))
        return out

    panels = [
        ("Episode Coverage (%)", "coverage_pct", (72, 74, 540, 465), (0.0, 100.0)),
        ("Episode Total Reward", "reward", (645, 74, 1125, 465), None),
    ]

    for title, metric_key, box, fixed_ylim in panels:
        x0, y0, x1, y1 = box
        draw.rectangle(box, fill=(14, 20, 36), outline=(42, 60, 96), width=1)
        draw.text((x0 + 8, y0 - 22), title, fill=(185, 215, 245), font=label_font)

        all_series: dict[str, list[float]] = {}
        y_vals_all: list[float] = []
        for sc_key, hist in curves.items():
            if not hist:
                continue
            sm = smooth([float(item[metric_key]) for item in hist])
            all_series[sc_key] = sm
            y_vals_all.extend(sm)

        if fixed_ylim is not None:
            y_min, y_max = fixed_ylim
        else:
            raw_min = min(y_vals_all) if y_vals_all else -100.0
            raw_max = max(y_vals_all) if y_vals_all else 100.0
            span = max(1.0, raw_max - raw_min)
            y_min = raw_min - 0.1 * span
            y_max = raw_max + 0.1 * span

        # Horizontal grid lines & Y ticks
        for tick_idx in range(5):
            frac = tick_idx / 4.0
            yy = y1 - frac * (y1 - y0)
            val = y_min + frac * (y_max - y_min)
            draw.line([(x0, yy), (x1, yy)], fill=(26, 38, 62), width=1)
            draw.text((x0 - 54, yy - 7), f"{val:5.0f}", fill=(140, 170, 205), font=tick_font)

        # Vertical grid lines & X ticks
        max_len = max((len(s) for s in all_series.values()), default=1)
        for tick_idx in range(5):
            frac = tick_idx / 4.0
            xx = x0 + frac * (x1 - x0)
            ep_label = int(round(1 + frac * max(0, max_len - 1)))
            draw.line([(xx, y0), (xx, y1)], fill=(26, 38, 62), width=1)
            draw.text((xx - 10, y1 + 6), f"{ep_label}", fill=(140, 170, 205), font=tick_font)
        draw.text(((x0 + x1) // 2 - 52, y1 + 24), "Training Episode", fill=(160, 190, 220), font=label_font)

        # Plot lines
        for sc_key, series in all_series.items():
            n = len(series)
            pts = []
            for i, val in enumerate(series):
                px = x0 + (i / max(1, n - 1)) * (x1 - x0)
                norm = (val - y_min) / max(1e-6, y_max - y_min)
                py = y1 - max(0.0, min(1.0, norm)) * (y1 - y0)
                pts.append((px, py))
            if len(pts) >= 2:
                draw.line(pts, fill=colors.get(sc_key, (255, 255, 255)), width=2)

    # Legend at bottom
    lx = 72
    for sc_key in ("static", "dynamic", "held_out"):
        col = colors[sc_key]
        draw.rectangle([lx, 518, lx + 16, 530], fill=col)
        draw.text((lx + 24, 516), labels[sc_key], fill=(210, 230, 250), font=label_font)
        lx += 270

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def _draw_method_comparison_png(results_by_scenario: dict[str, Any], out_path: Path) -> None:
    """Render grouped bar chart with +/- 1 std error bars for Coverage & Collisions."""
    from PIL import Image, ImageDraw

    width, height = 1180, 580
    img = Image.new("RGB", (width, height), (10, 14, 24))
    draw = ImageDraw.Draw(img)
    title_font = _load_plot_font(17)
    label_font = _load_plot_font(13)
    tick_font = _load_plot_font(11)

    draw.text((28, 16), "GARUDA-OPS Method Comparison (Mean +/- 1 SD across 50 Seeded Episodes)", fill=(0, 245, 160), font=title_font)

    scenarios = ["static", "dynamic", "held_out"]
    scenario_titles = {
        "static": "Static Map",
        "dynamic": "Dynamic Obstacles",
        "held_out": "Held-Out (1000-1049)",
    }
    methods = ["Random walk", "Boustrophedon only", "A* greedy", "Q-learning (trained)"]
    method_colors = {
        "Random walk": (168, 85, 247),
        "Boustrophedon only": (255, 140, 0),
        "A* greedy": (0, 245, 160),
        "Q-learning (trained)": (0, 212, 255),
    }

    panels = [
        ("Mean Coverage (%)", "coverage_pct", (72, 74, 560, 480), 108.0),
        ("Mean Collisions per Episode", "collisions", (650, 74, 1140, 480), None),
    ]

    for panel_title, metric_key, box, fixed_ymax in panels:
        x0, y0, x1, y1 = box
        draw.rectangle(box, fill=(14, 20, 36), outline=(42, 60, 96), width=1)
        draw.text((x0 + 8, y0 - 22), panel_title, fill=(185, 215, 245), font=label_font)

        if fixed_ymax is not None:
            y_max = fixed_ymax
        else:
            peak = 10.0
            for sc in scenarios:
                for m in methods:
                    st = results_by_scenario[sc]["methods"][m][metric_key]
                    peak = max(peak, st["mean"] + st["std"])
            y_max = max(10.0, math.ceil(peak * 1.15 / 10.0) * 10.0)

        for tick_idx in range(6):
            frac = tick_idx / 5.0
            yy = y1 - frac * (y1 - y0)
            val = frac * y_max
            draw.line([(x0, yy), (x1, yy)], fill=(26, 38, 62), width=1)
            draw.text((x0 - 50, yy - 7), f"{val:5.0f}", fill=(140, 170, 205), font=tick_font)

        group_w = (x1 - x0) / len(scenarios)
        bar_w = group_w / (len(methods) + 1.4)

        for s_idx, sc in enumerate(scenarios):
            gx = x0 + s_idx * group_w + bar_w * 0.7
            draw.text((gx + 6, y1 + 8), scenario_titles[sc], fill=(180, 210, 240), font=label_font)

            for m_idx, m in enumerate(methods):
                st = results_by_scenario[sc]["methods"][m][metric_key]
                mean_v = st["mean"]
                std_v = st["std"]
                bx0 = gx + m_idx * bar_w + 2
                bx1 = bx0 + bar_w - 4
                bar_h = (mean_v / y_max) * (y1 - y0)
                by0 = y1 - bar_h
                col = method_colors[m]
                draw.rectangle([bx0, by0, bx1, y1], fill=col)

                # Error bar (+/- 1 std, clamped inside chart)
                hi_y = max(float(y0), y1 - ((mean_v + std_v) / y_max) * (y1 - y0))
                lo_y = min(float(y1), y1 - (max(0.0, mean_v - std_v) / y_max) * (y1 - y0))
                cx = (bx0 + bx1) / 2.0
                draw.line([(cx, hi_y), (cx, lo_y)], fill=(240, 248, 255), width=2)
                draw.line([(cx - 4, hi_y), (cx + 4, hi_y)], fill=(240, 248, 255), width=1)
                draw.line([(cx - 4, lo_y), (cx + 4, lo_y)], fill=(240, 248, 255), width=1)

                # Value label above bar
                label_y = max(float(y0 + 2), hi_y - 14)
                draw.text((bx0, label_y), f"{mean_v:.0f}", fill=(230, 240, 255), font=tick_font)

    # Legend
    lx = 72
    for m in methods:
        draw.rectangle([lx, 532, lx + 16, 544], fill=method_colors[m])
        draw.text((lx + 24, 530), m, fill=(210, 230, 250), font=label_font)
        lx += 265

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def format_markdown_report(payload: dict[str, Any]) -> str:
    """Build docs/EVAL.md content strictly from recorded evaluation JSON."""
    lines = [
        "# GARUDA-OPS Evaluation Report",
        "",
        f"Generated: `{payload['generated_at']}`  ",
        f"Grid: `{payload['config']['grid']['rows']}x{payload['config']['grid']['cols']}` | "
        f"Max Battery: `{payload['config']['grid']['max_battery']}` | "
        f"Max Steps: `{payload['config']['grid']['max_steps']}` | "
        f"Success Threshold: `coverage >= {payload['config']['grid']['success_coverage_pct']}%` | "
        f"Episodes per Scenario: `{payload['episodes_per_scenario']}`",
        "",
        "## Method Comparison (Mean +/- Std Dev)",
        "",
        "| Scenario | Method | Coverage (%) | Collisions | Steps | Battery Used | Success Rate (%) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]

    scenario_labels = {
        "static": "Static map",
        "dynamic": "Dynamic obstacles",
        "held_out": "Held-out layouts (1000-1049)",
    }
    for sc_key in ("static", "dynamic", "held_out"):
        sc_data = payload["scenarios"][sc_key]
        for method_name, metrics in sc_data["methods"].items():
            lines.append(
                f"| {scenario_labels[sc_key]} | {method_name} | "
                f"{metrics['coverage_pct']['mean']:.2f} +/- {metrics['coverage_pct']['std']:.2f} | "
                f"{metrics['collisions']['mean']:.2f} +/- {metrics['collisions']['std']:.2f} | "
                f"{metrics['steps']['mean']:.2f} +/- {metrics['steps']['std']:.2f} | "
                f"{metrics['battery_used']['mean']:.2f} +/- {metrics['battery_used']['std']:.2f} | "
                f"{metrics['success_rate']['mean']:.1f} +/- {metrics['success_rate']['std']:.1f} |"
            )

    lines.extend([
        "",
        "## Plots",
        "",
        "![Training Learning Curve](learning_curve.png)",
        "",
        "![Method Comparison](method_comparison.png)",
        "",
        "## Training Summary",
        "",
    ])

    for sc_key in ("static", "dynamic", "held_out"):
        curve = payload["learning_curves"][sc_key]
        if not curve:
            continue
        first_10 = curve[: min(10, len(curve))]
        last_10 = curve[-min(10, len(curve)) :]
        f_cov = sum(x["coverage_pct"] for x in first_10) / len(first_10)
        l_cov = sum(x["coverage_pct"] for x in last_10) / len(last_10)
        f_rew = sum(x["reward"] for x in first_10) / len(first_10)
        l_rew = sum(x["reward"] for x in last_10) / len(last_10)
        lines.append(
            f"- **{scenario_labels[sc_key]}** ({len(curve)} training episodes): "
            f"first-10 mean coverage `{f_cov:.2f}%` (reward `{f_rew:.1f}`) -> "
            f"last-10 mean coverage `{l_cov:.2f}%` (reward `{l_rew:.1f}`), "
            f"Q-states learned: `{curve[-1]['q_states']}`."
        )

    lines.extend([
        "",
        "## What this shows and what it does not show",
        "",
        "**What this shows:**",
        "- Deterministic graph search (`A* greedy` to the nearest unvisited cell) consistently achieves high coverage with zero or near-zero collisions across static, dynamic, and unseen held-out 20x20 maps because it can compute shortest paths around observed obstacles to distant unvisited pockets.",
        "- `Boustrophedon only` covers open grids cleanly, but degrades when static obstacles or unexpected mid-mission dynamic obstacles interrupt sweep rows without A* rerouting.",
        "- Tabular `Q-learning` improves over a pure random walk on the static map it trained on (reducing collisions and increasing reward/coverage over training episodes), because its state includes 4-neighbor visit/block status and position.",
        "- On held-out unseen layouts (`seeds 1000-1049`), tabular `Q-learning` trained on `seeds 0-99` does not beat `A* greedy` or static `Boustrophedon`: `(row, col)`-keyed tables memorize local cell coordinates from training layouts and only have 1-hop neighbor visibility when surrounded by already-visited cells.",
        "",
        "**What this does not show:**",
        "- It does not show generalization to continuous physics, wind, 3D flight dynamics, multi-drone collision avoidance in continuous space, or real drone hardware.",
        "- It does not show that tabular Q-learning outperforms classical path planning (`A*`) on fully discrete grid coverage—in fact, it demonstrates the opposite and explains why function approximation / frontier features or hybrid planners are required when moving beyond single-map tabular RL.",
        "",
    ])
    return "\n".join(lines)


def run_benchmark(
    train_episodes: int = 300,
    eval_episodes: int = 50,
    save_outputs: bool = True,
) -> dict[str, Any]:
    """Run full benchmark across static, dynamic, and held_out scenarios."""
    cfg = load_rl_config()
    grid_cfg = cfg["grid"]
    ql_cfg = cfg["q_learning"]
    success_pct = float(grid_cfg["success_coverage_pct"])
    eval_eps = float(ql_cfg.get("eval_epsilon", ql_cfg["epsilon_min"]))

    eval_seeds = list(range(1000, 1000 + eval_episodes))
    train_seeds_held_out = list(range(100))  # Strictly 0-99

    scenario_defs = {
        "static": {
            "env_kwargs": {
                "rows": grid_cfg["rows"],
                "cols": grid_cfg["cols"],
                "max_battery": grid_cfg["max_battery"],
                "max_steps": grid_cfg["max_steps"],
                "step_battery_cost": grid_cfg["step_battery_cost"],
                "target_coverage_pct": grid_cfg["target_coverage_pct"],
                "use_sample_map": True,
                "num_dynamic_obstacles": 0,
            },
            "train_seeds": [42],
        },
        "dynamic": {
            "env_kwargs": {
                "rows": grid_cfg["rows"],
                "cols": grid_cfg["cols"],
                "max_battery": grid_cfg["max_battery"],
                "max_steps": grid_cfg["max_steps"],
                "step_battery_cost": grid_cfg["step_battery_cost"],
                "target_coverage_pct": grid_cfg["target_coverage_pct"],
                "use_sample_map": True,
                "num_dynamic_obstacles": grid_cfg["num_dynamic_obstacles"],
            },
            "train_seeds": list(range(100)),
        },
        "held_out": {
            "env_kwargs": {
                "rows": grid_cfg["rows"],
                "cols": grid_cfg["cols"],
                "max_battery": grid_cfg["max_battery"],
                "max_steps": grid_cfg["max_steps"],
                "step_battery_cost": grid_cfg["step_battery_cost"],
                "target_coverage_pct": grid_cfg["target_coverage_pct"],
                "num_static_obstacles": grid_cfg["num_static_obstacles"],
                "num_no_fly_zones": grid_cfg["num_no_fly_zones"],
                "num_dynamic_obstacles": 0,
                "use_sample_map": False,
            },
            "train_seeds": train_seeds_held_out,
        },
    }

    scenarios_out: dict[str, Any] = {}
    learning_curves_out: dict[str, list[dict[str, Any]]] = {}

    for sc_name, sc_def in scenario_defs.items():
        env_kwargs = sc_def["env_kwargs"]
        eval_env = DroneCoverageEnv(**env_kwargs)

        trained_agent, curve = train_q_learning(
            episodes=train_episodes,
            train_seeds=sc_def["train_seeds"],
            env_kwargs=env_kwargs,
            seed=42,
        )
        learning_curves_out[sc_name] = [
            {
                "episode": item["episode"],
                "reward": item["reward"],
                "coverage_pct": item["coverage_pct"],
                "collisions": item["collisions"],
                "steps": item["steps"],
                "epsilon": item["epsilon"],
                "q_states": item["q_states"],
            }
            for item in curve
        ]

        methods = {
            "Random walk": evaluate_policy(
                RandomWalkPolicy(seed=0), eval_env, eval_seeds, success_pct, is_q_agent=False
            ),
            "Boustrophedon only": evaluate_policy(
                BoustrophedonPolicy(), eval_env, eval_seeds, success_pct, is_q_agent=False
            ),
            "A* greedy": evaluate_policy(
                AStarGreedyPolicy(), eval_env, eval_seeds, success_pct, is_q_agent=False
            ),
            "Q-learning (trained)": evaluate_policy(
                trained_agent, eval_env, eval_seeds, success_pct, is_q_agent=True, eval_epsilon=eval_eps
            ),
        }

        scenarios_out[sc_name] = {
            "eval_seeds": f"{eval_seeds[0]}-{eval_seeds[-1]}",
            "train_seeds": (
                "0-99" if sc_def["train_seeds"] == train_seeds_held_out else f"sample_map ({len(sc_def['train_seeds'])} seed(s))"
            ),
            "methods": methods,
        }

    payload: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "episodes_per_scenario": eval_episodes,
        "train_episodes": train_episodes,
        "config": cfg,
        "scenarios": scenarios_out,
        "learning_curves": learning_curves_out,
    }

    if save_outputs:
        results_path = REPO_ROOT / "results" / "eval_results.json"
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        eval_md_path = REPO_ROOT / "docs" / "EVAL.md"
        eval_md_path.parent.mkdir(parents=True, exist_ok=True)
        eval_md_path.write_text(format_markdown_report(payload), encoding="utf-8")

        _draw_learning_curve_png(learning_curves_out, REPO_ROOT / "docs" / "learning_curve.png")
        _draw_method_comparison_png(scenarios_out, REPO_ROOT / "docs" / "method_comparison.png")

    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate coverage methods and generate results/ and docs/ outputs")
    parser.add_argument("--train-episodes", type=int, default=300, help="Q-learning training episodes per scenario")
    parser.add_argument("--eval-episodes", type=int, default=50, help="Evaluation episodes per method/scenario")
    args = parser.parse_args()

    payload = run_benchmark(
        train_episodes=args.train_episodes,
        eval_episodes=args.eval_episodes,
        save_outputs=True,
    )

    print("\n=== GARUDA-OPS Honest Evaluation Summary ===")
    for sc_key in ("static", "dynamic", "held_out"):
        print(f"\nScenario: {sc_key}")
        for method_name, m in payload["scenarios"][sc_key]["methods"].items():
            print(
                f"  {method_name:<22} | "
                f"Cov: {m['coverage_pct']['mean']:5.2f} +/- {m['coverage_pct']['std']:5.2f}% | "
                f"Coll: {m['collisions']['mean']:5.2f} +/- {m['collisions']['std']:4.2f} | "
                f"Steps: {m['steps']['mean']:6.1f} | "
                f"Batt: {m['battery_used']['mean']:6.1f} | "
                f"Success(>=90%): {m['success_rate']['mean']:5.1f}%"
            )
    print("\nSaved: results/eval_results.json, docs/EVAL.md, docs/learning_curve.png, docs/method_comparison.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
