import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_missing_package_prints_install_hint():
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT)
    code = (
        "import sys; sys.modules['mini_agent'] = None; "
        "import runpy; runpy.run_module('apps.cli', run_name='__main__')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode != 0
    assert "pip install -e ." in proc.stderr
