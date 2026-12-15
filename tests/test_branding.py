import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_TERMS = [
    "ministry of defence",
    "top secret",
    "classified",
    "unauthorised access is punishable by law",
    "all sessions are monitored",
    "gaurav@4355",
    "creds =",
    "const creds",
    "secure access",
    "security clearance level delta",
    "defence net",
    "biometric scan",
    "near-perfect efficiency",
    "epsilon decays to 0.50",
]


def test_no_false_security_or_defence_claims():
    targets = list((ROOT / "frontend").rglob("*")) + [ROOT / "README.md"]
    for path in targets:
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8", errors="ignore").lower()
        for term in FORBIDDEN_TERMS:
            assert term not in content, f"Forbidden term {term!r} found in {path}"


def test_demo_login_copy_and_elements():
    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "GARUDA-OPS Mission Control (Simulation)" in index_html
    assert "Demo login" in index_html
    assert "Enter demo as Operator" in index_html
    assert "Demo only. No real accounts or data." in index_html

    ops_html = (ROOT / "frontend" / "garuda_ops.html").read_text(encoding="utf-8")
    assert "GARUDA-OPS Mission Control (Simulation)" in ops_html
    assert "Simulation only." in ops_html
    assert "How it learns" in ops_html
    assert "Results" in ops_html
    assert 'role="tablist"' in ops_html
    assert 'src="js/rl_config.js"' in ops_html

    garuda_js = (ROOT / "frontend" / "js" / "garuda.js").read_text(encoding="utf-8")
    assert "/api/eval-summary" in garuda_js
    assert "Waking the server, about 30 seconds" in garuda_js
    assert "renderHowItLearns" in garuda_js


def test_vercel_rewrites_proxy_api_to_render():
    for vpath in (ROOT / "vercel.json", ROOT / "frontend" / "vercel.json"):
        cfg = json.loads(vpath.read_text(encoding="utf-8"))
        rewrites = cfg.get("rewrites", [])
        assert rewrites, f"Missing rewrites in {vpath}"
        assert rewrites[0]["source"] == "/api/(.*)"
        assert rewrites[0]["destination"] == "https://garuda-ops.onrender.com/api/$1"
