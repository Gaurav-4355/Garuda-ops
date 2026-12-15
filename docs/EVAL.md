# GARUDA-OPS Evaluation Report

Generated: `2026-12-15T07:05:45Z`  
Grid: `20x20` | Max Battery: `600` | Max Steps: `600` | Success Threshold: `coverage >= 90.0%` | Episodes per Scenario: `50`

## Method Comparison (Mean +/- Std Dev)

| Scenario | Method | Coverage (%) | Collisions | Steps | Battery Used | Success Rate (%) |
|---|---|---:|---:|---:|---:|---:|
| Static map | Random walk | 37.51 +/- 8.44 | 70.76 +/- 20.93 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Static map | Boustrophedon only | 81.56 +/- 0.00 | 0.00 +/- 0.00 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Static map | A* greedy | 95.10 +/- 0.00 | 0.00 +/- 0.00 | 364.00 +/- 0.00 | 364.00 +/- 0.00 | 100.0 +/- 0.0 |
| Static map | Q-learning (trained) | 64.87 +/- 12.47 | 3.50 +/- 2.20 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Dynamic obstacles | Random walk | 37.71 +/- 8.56 | 72.12 +/- 20.83 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Dynamic obstacles | Boustrophedon only | 79.47 +/- 5.71 | 2.44 +/- 0.64 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Dynamic obstacles | A* greedy | 95.06 +/- 0.00 | 0.02 +/- 0.14 | 363.20 +/- 8.74 | 363.20 +/- 8.74 | 100.0 +/- 0.0 |
| Dynamic obstacles | Q-learning (trained) | 60.37 +/- 15.68 | 8.38 +/- 14.10 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Held-out layouts (1000-1049) | Random walk | 35.93 +/- 10.45 | 84.92 +/- 29.50 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |
| Held-out layouts (1000-1049) | Boustrophedon only | 70.42 +/- 22.32 | 0.00 +/- 0.00 | 588.64 +/- 35.95 | 588.64 +/- 35.95 | 30.0 +/- 45.8 |
| Held-out layouts (1000-1049) | A* greedy | 95.11 +/- 0.02 | 0.00 +/- 0.00 | 377.56 +/- 14.50 | 377.56 +/- 14.50 | 100.0 +/- 0.0 |
| Held-out layouts (1000-1049) | Q-learning (trained) | 48.16 +/- 12.62 | 43.50 +/- 50.74 | 600.00 +/- 0.00 | 600.00 +/- 0.00 | 0.0 +/- 0.0 |

## Plots

![Training Learning Curve](learning_curve.png)

![Method Comparison](method_comparison.png)

## Training Summary

- **Static map** (400 training episodes): first-10 mean coverage `43.98%` (reward `-2807.6`) -> last-10 mean coverage `74.58%` (reward `1440.1`), Q-states learned: `10726`.
- **Dynamic obstacles** (400 training episodes): first-10 mean coverage `43.14%` (reward `-3145.2`) -> last-10 mean coverage `72.47%` (reward `1211.8`), Q-states learned: `13251`.
- **Held-out layouts (1000-1049)** (400 training episodes): first-10 mean coverage `40.53%` (reward `-3699.3`) -> last-10 mean coverage `72.73%` (reward `590.5`), Q-states learned: `30961`.

## What this shows and what it does not show

**What this shows:**
- Deterministic graph search (`A* greedy` to the nearest unvisited cell) consistently achieves high coverage with zero or near-zero collisions across static, dynamic, and unseen held-out 20x20 maps because it can compute shortest paths around observed obstacles to distant unvisited pockets.
- `Boustrophedon only` covers open grids cleanly, but degrades when static obstacles or unexpected mid-mission dynamic obstacles interrupt sweep rows without A* rerouting.
- Tabular `Q-learning` improves over a pure random walk on the static map it trained on (reducing collisions and increasing reward/coverage over training episodes), because its state includes 4-neighbor visit/block status and position.
- On held-out unseen layouts (`seeds 1000-1049`), tabular `Q-learning` trained on `seeds 0-99` does not beat `A* greedy` or static `Boustrophedon`: `(row, col)`-keyed tables memorize local cell coordinates from training layouts and only have 1-hop neighbor visibility when surrounded by already-visited cells.

**What this does not show:**
- It does not show generalization to continuous physics, wind, 3D flight dynamics, multi-drone collision avoidance in continuous space, or real drone hardware.
- It does not show that tabular Q-learning outperforms classical path planning (`A*`) on fully discrete grid coverage—in fact, it demonstrates the opposite and explains why function approximation / frontier features or hybrid planners are required when moving beyond single-map tabular RL.
