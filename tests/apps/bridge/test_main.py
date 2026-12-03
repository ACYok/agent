import ast
import io
import os
import subprocess
import sys
from pathlib import Path

from apps.bridge.main import JsonLineWriter, iter_lines

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_iter_lines_handles_partial_lines():
    stream = io.StringIO('{"a":1}\n{"b":2}\n')
    assert list(iter_lines(stream)) == ['{"a":1}\n', '{"b":2}\n']


def test_json_line_writer_writes_single_line():
    buffer = io.StringIO()
    writer = JsonLineWriter(buffer)
    writer.send({"type": "ready"})
    assert buffer.getvalue() == '{"type":"ready"}\n'


def test_bridge_logs_interpreter_path(tmp_path):
    env = os.environ.copy()
    env["DEEPSEEK_API_KEY"] = "test-key"
    env["AGENT_DB_PATH"] = str(tmp_path / "sessions.db")
    env["PYTHONPATH"] = os.pathsep.join([str(REPO_ROOT), str(REPO_ROOT / "src")])
    proc = subprocess.run(
        [sys.executable, "-m", "apps.bridge.main"],
        input="",
        capture_output=True,
        text=True,
        env=env,
        cwd=REPO_ROOT,
        timeout=60,
    )
    assert proc.returncode == 0
    assert f"[bridge] python={sys.executable}" in proc.stderr
    assert '{"type":"ready"}' in proc.stdout


def test_sessions_module_uses_postponed_annotations():
    source = (REPO_ROOT / "apps" / "bridge" / "sessions.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    assert any(
        isinstance(node, ast.ImportFrom)
        and node.module == "__future__"
        and any(alias.name == "annotations" for alias in node.names)
        for node in tree.body
    )

