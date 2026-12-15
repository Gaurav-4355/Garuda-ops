from fastapi.testclient import TestClient

from backend.app import app

client = TestClient(app)


def test_api_health():
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ONLINE"
    assert body["rl_active"] is True

    head_res = client.head("/api/health")
    assert head_res.status_code == 200


def test_api_mission_plan_rl_and_replan():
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
