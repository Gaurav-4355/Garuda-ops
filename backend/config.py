"""
backend/config.py - Shared RL and simulation configuration loader.
Reads config/rl_config.json so Python and JS always share identical parameters.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config" / "rl_config.json"


def load_rl_config(path: Path | None = None) -> dict[str, Any]:
    """Load and return a deep copy of config/rl_config.json."""
    target = path if path is not None else CONFIG_PATH
    with target.open("r", encoding="utf-8") as f:
        return copy.deepcopy(json.load(f))


RL_CONFIG: dict[str, Any] = load_rl_config()
