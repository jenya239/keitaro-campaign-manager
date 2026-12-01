import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def test_smoke_real_refuses_without_a_real_tracker() -> None:
    env = os.environ.copy()
    env["KEITARO_MODE"] = "fake"
    env["KEITARO_URL"] = ""
    env["KEITARO_API_KEY"] = ""
    env.pop("SMOKE_CREATE", None)
    result = subprocess.run(
        [sys.executable, "scripts/smoke_real.py"],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    combined = result.stdout + result.stderr
    assert result.returncode == 2
    assert "KEITARO_MODE=real" in combined
    assert "pending" in combined
    assert "http://" not in combined
    assert "https://" not in combined
