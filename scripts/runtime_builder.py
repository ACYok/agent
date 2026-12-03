from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

EMBED_VERSION = "3.12.8"
EMBED_FILENAME = f"python-{EMBED_VERSION}-embed-amd64.zip"
DEFAULT_EMBED_URL = (
    f"https://www.python.org/ftp/python/{EMBED_VERSION}/{EMBED_FILENAME}"
)
GET_PIP_URL = "https://bootstrap.pypa.io/get-pip.py"

SOURCE_ENTRIES = [
    "src",
    "apps",
    "examples",
]

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "tests")


def embed_url() -> str:
    return os.environ.get("AGENT_PYTHON_EMBED_URL", DEFAULT_EMBED_URL)


def runtime_requirements(text: str) -> list[str]:
    result = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("pytest"):
            continue
        result.append(stripped)
    return result


def patch_pth(text: str) -> str:
    lines = ["import site" if line.strip() == "#import site" else line for line in text.splitlines()]
    if "Lib\\site-packages" not in [line.strip() for line in lines]:
        lines.append("Lib\\site-packages")
    return "\n".join(lines) + "\n"


def runtime_ready(python_dir: Path) -> bool:
    return (
        (python_dir / "python.exe").exists()
        and any(python_dir.glob("python3*.zip"))
        and any(python_dir.glob("python3*._pth"))
    )


def valid_pip_script(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        compile(path.read_text(encoding="utf-8"), str(path), "exec")
    except (OSError, SyntaxError, UnicodeDecodeError):
        return False
    return True


def copy_app_sources(src_root: Path, dest_root: Path) -> None:
    if dest_root.exists():
        shutil.rmtree(dest_root)
    dest_root.mkdir(parents=True)
    for entry in SOURCE_ENTRIES:
        source = src_root / entry
        if not source.exists():
            continue
        if source.is_dir():
            shutil.copytree(source, dest_root / entry, ignore=IGNORE)
        else:
            shutil.copy2(source, dest_root / entry)


def _download(url: str, target: Path) -> None:
    print(f"[runtime] 下载 {url}")
    urllib.request.urlretrieve(url, target)


def _ensure_zip(zip_path: Path, url: str) -> None:
    if zip_path.exists():
        return
    _download(url, zip_path)


def _ensure_python(python_dir: Path, zip_path: Path, url: str) -> None:
    if runtime_ready(python_dir):
        return
    _ensure_zip(zip_path, url)
    if python_dir.exists():
        shutil.rmtree(python_dir)
    python_dir.mkdir(parents=True)
    try:
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(python_dir)
    except zipfile.BadZipFile:
        print("[runtime] 缓存 zip 损坏，重新下载")
        zip_path.unlink()
        _download(url, zip_path)
        if python_dir.exists():
            shutil.rmtree(python_dir)
        python_dir.mkdir(parents=True)
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(python_dir)


def _patch_pth_file(python_dir: Path) -> None:
    files = sorted(python_dir.glob("python3*._pth"))
    if len(files) != 1:
        raise RuntimeError(f"找不到唯一的 ._pth 文件: {[f.name for f in files]}")
    pth = files[0]
    pth.write_text(patch_pth(pth.read_text(encoding="utf-8")), encoding="utf-8")
    print(f"[runtime] 已启用 site-packages: {pth.name}")


def _ensure_pip(python_exe: Path, cache_dir: Path) -> None:
    probe = subprocess.run(
        [str(python_exe), "-m", "pip", "--version"], capture_output=True, text=True
    )
    if probe.returncode == 0:
        return
    get_pip = cache_dir / "get-pip.py"
    if not valid_pip_script(get_pip):
        tmp_path = cache_dir / "get-pip.py.tmp"
        _download(GET_PIP_URL, tmp_path)
        tmp_path.replace(get_pip)
    subprocess.run(
        [str(python_exe), str(get_pip), "--no-warn-script-location"], check=True
    )


def _install_requirements(
    python_exe: Path, repo_root: Path
) -> None:
    requirements = runtime_requirements(
        (repo_root / "requirements.txt").read_text(encoding="utf-8")
    )
    subprocess.run(
        [
            str(python_exe),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-warn-script-location",
            *requirements,
        ],
        check=True,
    )


def _smoke_test(python_exe: Path, app_dir: Path) -> None:
    # 与 desktop/src/main/launch.ts 的打包态引导保持一致（._pth 隔离模式无法用 -m）
    bootstrap = (
        "import sys, runpy, os; "
        f"app = {str(app_dir)!r}; "
        "sys.path.insert(0, app); "
        "sys.path.insert(0, os.path.join(app, 'src')); "
        'runpy.run_module("apps.bridge.main", run_name="__main__")'
    )
    with tempfile.TemporaryDirectory() as tmp:
        env = {
            **os.environ,
            "DEEPSEEK_API_KEY": "smoke",
            "AGENT_DB_PATH": str(Path(tmp) / "sessions.db"),
        }
        proc = subprocess.run(
            [str(python_exe), "-c", bootstrap],
            cwd=app_dir,
            env=env,
            input="",
            capture_output=True,
            text=True,
            timeout=120,
        )
    if (
        proc.returncode != 0
        or "[bridge] python=" not in proc.stderr
        or '{"type":"ready"}' not in proc.stdout
    ):
        raise RuntimeError(
            "内置运行时冒烟失败\n"
            f"stdout 末尾: {proc.stdout[-500:]}\n"
            f"stderr 末尾: {proc.stderr[-1000:]}"
        )
    print("[runtime] 冒烟通过：内置解释器可运行 apps.bridge.main")


def build_runtime(repo_root: Path, out_dir: Path) -> None:
    cache_dir = repo_root / "scripts" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    url = embed_url()
    zip_path = cache_dir / (url.rsplit("/", 1)[-1] or EMBED_FILENAME)
    python_dir = out_dir / "python"
    app_dir = out_dir / "app"

    _ensure_python(python_dir, zip_path, url)
    _patch_pth_file(python_dir)
    python_exe = python_dir / "python.exe"
    _ensure_pip(python_exe, cache_dir)
    _install_requirements(python_exe, repo_root)
    copy_app_sources(repo_root, app_dir)
    _smoke_test(python_exe, app_dir)

    print(f"[runtime] 运行时: {python_exe}")
    print(f"[runtime] 应用源码: {app_dir}")
