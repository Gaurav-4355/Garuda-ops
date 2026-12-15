from fastapi.testclient import TestClient

from backend.app import app

client = TestClient(app)


def test_api_health_routes():
    for path in ("/health", "/api/health"):
        res = client.get(path)
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ONLINE"
        assert body["rl_active"] is True

        head_res = client.head(path)
        assert head_res.status_code == 200


def test_api_eval_summary():
    res = client.get("/api/eval-summary")
    assert res.status_code == 200
    data = res.json()
    assert data["episodes_per_scenario"] == 50
    assert set(data["scenarios"].keys()) == {"static", "dynamic", "held_out"}
    assert "learning_curves" in data


def test_api_cors_restricts_unknown_origin_and_allows_vercel_and_localhost():
    ok_vercel = client.get("/health", headers={"Origin": "https://garudapos2.vercel.app"})
    assert ok_vercel.headers.get("access-control-allow-origin") == "https://garudapos2.vercel.app"

    ok_local = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert ok_local.headers.get("access-control-allow-origin") == "http://localhost:3000"

    blocked = client.get("/health", headers={"Origin": "https://evil.example.com"})
    assert blocked.headers.get("access-control-allow-origin") is None


def test_api_validation_and_mission_run():
    bad_plan = client.post("/api/plan", json={"rows": 999, "cols": 10, "drones_count": 2})
    assert bad_plan.status_code == 422

    bad_rl = client.post("/api/rl/train", json={"state": [0, 0], "action_idx": 9})
    assert bad_rl.status_code == 422

    plan_res = client.post(
        "/api/plan",
        json={
            "rows": 10,
            "cols": 10,
            "drones_count": 2,
            "obstacles": [[2, 2], [2, 3]],
            "no_fly_zones": [[5, 7, 5, 7]],
            "start_pos": [0, 0],
        },
    )
    assert plan_res.status_code == 200
    plan_data = plan_res.json()
    assert plan_data["success"] is True
    assert plan_data["total_waypoints"] > 0
    assert len(plan_data["drone_paths"]) == 2
    assert plan_data["coverage_pct"] > 90.0

    rl_res = client.post(
        "/api/rl/train",
        json={
            "mission_num": 1,
            "state": [0, 0, 2, 0, 2, 0, 2],
            "action_idx": 3,
            "reward": 9.5,
            "next_state": [0, 1, 2, 0, 1, 0, 2],
            "known_obstacles": [[2, 2]],
        },
    )
    assert rl_res.status_code == 200
    rl_data = rl_res.json()
    assert rl_data["success"] is True
    assert rl_data["q_states_count"] >= 1

    replan_res = client.post(
        "/api/replan",
        json={
            "current_pos": [0, 0],
            "obstacle_pos": [0, 1],
            "remaining_path": [[0, 1], [0, 2], [1, 2]],
        },
    )
    assert replan_res.status_code == 200
    replan_data = replan_res.json()
    assert replan_data["success"] is True
    assert [0, 1] not in replan_data["new_path"]


def test_api_no_stack_trace_leak_on_500(monkeypatch):
    from backend import app as app_module

    def boom(*args, **kwargs):
        raise RuntimeError("secret internal failure details")

    monkeypatch.setattr(app_module, "CoveragePlanner", boom)
    res = client.post("/api/plan", json={"rows": 10, "cols": 10, "drones_count": 1})
    assert res.status_code == 500
    assert "Traceback" not in res.text
    assert "secret internal failure details" not in res.text
    assert res.json()["detail"] == "Failed to compute coverage plan"
