from pathlib import Path

from scripts.runtime_builder import (
    EMBED_FILENAME,
    copy_app_sources,
    embed_url,
    patch_pth,
    runtime_ready,
    runtime_requirements,
    valid_pip_script,
)


def test_embed_url_default_and_override(monkeypatch):
    monkeypatch.delenv("AGENT_PYTHON_EMBED_URL", raising=False)
    assert embed_url().endswith(EMBED_FILENAME)
    assert "3.12.8" in embed_url()
    monkeypatch.setenv("AGENT_PYTHON_EMBED_URL", "https://mirror/python.zip")
    assert embed_url() == "https://mirror/python.zip"


def test_runtime_requirements_excludes_pytest_and_comments():
    text = "openai>=1.40\n\n# comment\npython-dotenv>=1.0\npytest>=8.0\nmcp>=1.0,<2\n"
    assert runtime_requirements(text) == [
        "openai>=1.40",
        "python-dotenv>=1.0",
        "mcp>=1.0,<2",
    ]


def test_patch_pth_enables_site_and_site_packages():
    text = "python312.zip\n.\n#import site\n"
    patched = patch_pth(text)
    assert "Lib\\site-packages" in patched.splitlines()
    assert "import site" in patched.splitlines()
    assert "#import site" not in patched


def test_patch_pth_is_idempotent():
    once = patch_pth("python312.zip\n.\n#import site\n")
    assert patch_pth(once) == once


def test_runtime_ready_requires_exe_stdlib_and_pth(tmp_path):
    assert runtime_ready(tmp_path) is False
    (tmp_path / "python.exe").write_bytes(b"")
    assert runtime_ready(tmp_path) is False
    (tmp_path / "python312.zip").write_bytes(b"")
    assert runtime_ready(tmp_path) is False
    (tmp_path / "python312._pth").write_text("python312.zip\n", encoding="utf-8")
    assert runtime_ready(tmp_path) is True


def test_valid_pip_script_rejects_broken_cache(tmp_path):
    broken = tmp_path / "get-pip.py"
    broken.write_text("def broken(:\n", encoding="utf-8")
    assert valid_pip_script(broken) is False
    broken.write_text("print('ok')\n", encoding="utf-8")
    assert valid_pip_script(broken) is True
    broken.unlink()
    assert valid_pip_script(broken) is False


def test_copy_app_sources_skips_tests_and_pycache(tmp_path):
    src = tmp_path / "src"
    (src / "src" / "mini_agent").mkdir(parents=True)
    (src / "src" / "mini_agent" / "agent.py").write_text("x", encoding="utf-8")
    (src / "src" / "mini_agent" / "system.md").write_text("x", encoding="utf-8")
    (src / "src" / "mini_agent" / "__pycache__").mkdir()
    (src / "apps" / "bridge").mkdir(parents=True)
    (src / "apps" / "bridge" / "main.py").write_text("x", encoding="utf-8")
    (src / "apps" / "bridge" / "tests").mkdir()
    (src / "apps" / "bridge" / "tests" / "test_x.py").write_text("x", encoding="utf-8")
    (src / "examples").mkdir()
    (src / "examples" / "mcp_demo_server.py").write_text("x", encoding="utf-8")
    (src / "desktop").mkdir()
    (src / "desktop" / "package.json").write_text("{}", encoding="utf-8")

    dest = tmp_path / "app"
    copy_app_sources(src, dest)

    assert (dest / "src" / "mini_agent" / "agent.py").exists()
    assert (dest / "src" / "mini_agent" / "system.md").exists()
    assert (dest / "apps" / "bridge" / "main.py").exists()
    assert (dest / "examples" / "mcp_demo_server.py").exists()
    assert not (dest / "apps" / "bridge" / "tests").exists()
    assert not (dest / "src" / "mini_agent" / "__pycache__").exists()
    assert not (dest / "desktop").exists()
