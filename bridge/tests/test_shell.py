import sys

from tools.shell import run_command


def test_run_command_returns_output_and_exit_code(tmp_path):
    result = run_command(str(tmp_path), f'"{sys.executable}" -c "print(123)"')
    assert "123" in result
    assert "退出码: 0" in result


def test_run_command_captures_nonzero_exit(tmp_path):
    result = run_command(str(tmp_path), f'"{sys.executable}" -c "import sys; sys.exit(3)"')
    assert "退出码: 3" in result


def test_run_command_timeout(tmp_path):
    result = run_command(
        str(tmp_path), f'"{sys.executable}" -c "import time; time.sleep(5)"', timeout=0.5
    )
    assert "超时" in result


def test_run_command_truncates_large_output(tmp_path):
    result = run_command(
        str(tmp_path), f'"{sys.executable}" -c "print(\'x\' * 200000)"'
    )
    assert "已截断" in result
    assert len(result) < 100_000
