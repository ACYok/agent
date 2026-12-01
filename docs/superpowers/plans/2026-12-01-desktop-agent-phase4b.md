# 桌面端工作助手 Phase 4B（Windows 打包）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把桌面 agent 打成 Windows NSIS 安装包，随包内置 Python 3.12.8 运行时（桥进程与 MCP 共用），安装后无需自备 Python。

**Architecture:** 构建脚本下载 python.org 官方 embeddable 运行时、启用 site-packages、装运行时依赖、复制 Python 源码到 `scripts/runtime/`（`python/` + `app/`）；electron-builder 用 `extraResources` 打进安装包；主进程按 `app.isPackaged` 解析启动命令、cwd 与 PATH 前缀。开发态启动方式不变。

**Tech Stack:** Python 3.12.8 embeddable、electron-builder 26、NSIS、Electron 44、Vitest、pytest。

**Spec:** `docs/superpowers/specs/2026-12-01-desktop-agent-phase4b-design.md`

## Global Constraints

- 运行时版本固定 **Python 3.12.8**（amb64 embeddable），下载地址可用环境变量 `AGENT_PYTHON_EMBED_URL` 覆盖
- 运行时依赖：`openai>=1.40`、`python-dotenv>=1.0`、`mcp>=1.0,<2`（从 `requirements.txt` 读取并排除 pytest）
- 打包布局：`resources/python/`（运行时+依赖）、`resources/app/`（Python 源码含 `examples/`）
- 开发态：`python -m bridge.main`、cwd = 仓库根、`AGENT_PYTHON` 可覆盖命令
- `appId: com.studyspace.agent`、`productName: Mini Agent`
- NSIS：`oneClick: false`、`allowToChangeInstallationDirectory: true`、`createDesktopShortcut: true`、`artifactName: MiniAgentSetup-${version}.${ext}`
- 不做代码签名、不做自动更新
- bridge 启动时 stderr 打印 `[bridge] python=<sys.executable>`（stdout 协议不变）
- 提交信息用中文（可保留 `feat:` / `fix:` 前缀）
- **目录名调整**：spec 中 `packaging/` 改为 `scripts/`——`packaging` 与 PyPI 的 `packaging` 库同名，仓库根下的同名目录会遮蔽该库导入（pytest/pip 依赖它）

## Review Focus

1. 打包态忽略 `AGENT_PYTHON`——用户环境里的该变量不能把安装版指到不存在的系统 Python
2. `PATH` 未定义时仍能构造前缀——极端环境下 MCP 的 `python` 仍解析到内置运行时
3. 安装路径含空格/中文——`spawn` 不经 shell，路径必须原样拼接
4. 半成品构建目录（zip 在但解压不全）——再次构建时应重新解压而不是当成功
5. `python312._pth` 已启用 site 时重复构建——幂等，不重复写入

---

### Task 1: 解释器日志与 3.12 兼容

**Files:**
- Modify: `bridge/main.py`（`main()` 第一行）
- Modify: `bridge/sessions.py`（文件第一行）
- Test: `bridge/tests/test_main.py`

**Interfaces:**
- Consumes: 现有 `bridge.main.main()`、`JsonLineWriter`
- Produces: 无新 API；保证 3.12 下 `import bridge.sessions` 可用、stderr 有解释器行

- [ ] **Step 1: 写失败测试**（追加到 `bridge/tests/test_main.py`）

```python
import ast
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_bridge_logs_interpreter_path(tmp_path):
    env = os.environ.copy()
    env["DEEPSEEK_API_KEY"] = "test-key"
    env["AGENT_DB_PATH"] = str(tmp_path / "sessions.db")
    proc = subprocess.run(
        [sys.executable, "-m", "bridge.main"],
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
    source = (REPO_ROOT / "bridge" / "sessions.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    assert any(
        isinstance(node, ast.ImportFrom)
        and node.module == "__future__"
        and any(alias.name == "annotations" for alias in node.names)
        for node in tree.body
    )
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest bridge/tests/test_main.py -v`
Expected: 两个新用例 FAIL（stderr 无解释器行；无 `__future__` 导入）

- [ ] **Step 3: 实现**

`bridge/main.py` 的 `main()` 首行：

```python
def main() -> None:
    print(f"[bridge] python={sys.executable}", file=sys.stderr, flush=True)
    load_dotenv()
```

`bridge/sessions.py` 第一行加：

```python
from __future__ import annotations
```

（原因：方法名 `list` 遮蔽内建，3.12 下类定义时求值 `-> list[Session]` 报错；不改逻辑。）

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest bridge/tests/test_main.py -v`
Expected: 全部 PASS

- [ ] **Step 5: 全量 Python 测试**

Run: `python -m pytest -q`
Expected: 全绿（113 个左右）

- [ ] **Step 6: 提交**

```bash
git add bridge/main.py bridge/sessions.py bridge/tests/test_main.py
git commit -m "fix: 兼容 3.12 并输出桥解释器路径"
```

---

### Task 2: 启动参数解析纯函数

**Files:**
- Create: `desktop/src/main/launch.ts`
- Test: `desktop/src/main/__tests__/launch.test.ts`

**Interfaces:**
- Consumes: `path` 的 `join`、`resolve`、`delimiter`
- Produces:
  - `resolveBridgeLaunch(input: BridgeLaunchInput): BridgeLaunch`，`BridgeLaunchInput = { isPackaged: boolean; resourcesPath: string; appPath: string; envPython?: string }`，`BridgeLaunch = { command: string; args: string[]; cwd: string; pathPrefix: string }`
  - `withPathPrefix(pathPrefix: string, envPath: string | undefined): string`
  - `resolveUserDataPath(appData: string): string`（返回 `join(appData, "desktop")`，保持现有 userData 位置）

- [ ] **Step 1: 写失败测试**（`desktop/src/main/__tests__/launch.test.ts`）

```ts
import { describe, expect, it } from "vitest";
import { delimiter, join, resolve } from "path";
import {
  resolveBridgeLaunch,
  resolveUserDataPath,
  withPathPrefix
} from "../launch";

describe("resolveBridgeLaunch", () => {
  it("uses system python and repo root in development", () => {
    const appPath = "C:\\repo\\desktop";
    expect(
      resolveBridgeLaunch({
        isPackaged: false,
        resourcesPath: "C:\\electron\\resources",
        appPath
      })
    ).toEqual({
      command: "python",
      args: ["-m", "bridge.main"],
      cwd: resolve(appPath, ".."),
      pathPrefix: ""
    });
  });

  it("honors AGENT_PYTHON in development", () => {
    const launch = resolveBridgeLaunch({
      isPackaged: false,
      resourcesPath: "C:\\electron\\resources",
      appPath: "C:\\repo\\desktop",
      envPython: "C:\\Python\\python.exe"
    });
    expect(launch.command).toBe("C:\\Python\\python.exe");
  });

  it("uses the bundled runtime in packaged builds and ignores AGENT_PYTHON", () => {
    const resourcesPath = "C:\\Program Files\\Mini Agent\\resources";
    expect(
      resolveBridgeLaunch({
        isPackaged: true,
        resourcesPath,
        appPath: join(resourcesPath, "app.asar"),
        envPython: "C:\\other\\python.exe"
      })
    ).toEqual({
      command: join(resourcesPath, "python", "python.exe"),
      args: ["-m", "bridge.main"],
      cwd: join(resourcesPath, "app"),
      pathPrefix: join(resourcesPath, "python")
    });
  });

  it("keeps spaces and non-ASCII in paths", () => {
    const resourcesPath = "C:\\Users\\张三\\AppData\\Local\\Mini Agent\\resources";
    const launch = resolveBridgeLaunch({
      isPackaged: true,
      resourcesPath,
      appPath: join(resourcesPath, "app.asar")
    });
    expect(launch.command).toBe(join(resourcesPath, "python", "python.exe"));
    expect(launch.cwd).toBe(join(resourcesPath, "app"));
  });
});

describe("withPathPrefix", () => {
  it("returns the existing PATH when there is no prefix", () => {
    expect(withPathPrefix("", "C:\\Windows")).toBe("C:\\Windows");
  });

  it("prepends the prefix to PATH", () => {
    expect(withPathPrefix("C:\\py", "C:\\Windows")).toBe(
      `C:\\py${delimiter}C:\\Windows`
    );
  });

  it("returns the prefix when PATH is missing", () => {
    expect(withPathPrefix("C:\\py", undefined)).toBe("C:\\py");
  });
});

describe("resolveUserDataPath", () => {
  it("pins userData to the existing desktop folder", () => {
    expect(resolveUserDataPath("C:\\Users\\me\\AppData\\Roaming")).toBe(
      join("C:\\Users\\me\\AppData\\Roaming", "desktop")
    );
  });
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd desktop && npx vitest run src/main/__tests__/launch.test.ts`
Expected: FAIL（`../launch` 不存在）

- [ ] **Step 3: 实现 `desktop/src/main/launch.ts`**

三个纯函数，无 Electron 依赖：

- `resolveBridgeLaunch`：`isPackaged` 为真时 `command = join(resourcesPath, "python", "python.exe")`、`args = ["-m", "bridge.main"]`、`cwd = join(resourcesPath, "app")`、`pathPrefix = join(resourcesPath, "python")`（忽略 `envPython`）；否则 `command = envPython ?? "python"`、`cwd = resolve(appPath, "..")`、`pathPrefix = ""`
- `withPathPrefix`：空前缀返回 `envPath ?? ""`；`envPath` 为空返回前缀；否则 `pathPrefix + delimiter + envPath`
- `resolveUserDataPath`：`join(appData, "desktop")`

- [ ] **Step 4: 跑测试确认通过**

Run: `cd desktop && npx vitest run src/main/__tests__/launch.test.ts`
Expected: 全部 PASS

- [ ] **Step 5: 提交**

```bash
git add desktop/src/main/launch.ts desktop/src/main/__tests__/launch.test.ts
git commit -m "feat: 启动参数解析与 PATH 前缀"
```

---

### Task 3: 桥接进程使用 cwd、PATH 前缀与固定 userData

**Files:**
- Modify: `desktop/src/main/python-bridge.ts`（选项与 spawn）
- Modify: `desktop/src/main/index.ts`（`startBridge`、模块顶部固定 userData）
- Test: `desktop/src/main/__tests__/python-bridge.test.ts`

**Interfaces:**
- Consumes: Task 2 的 `resolveBridgeLaunch`、`withPathPrefix`、`resolveUserDataPath`
- Produces: `buildBridgeEnv(options: BridgeEnvOptions, baseEnv?: NodeJS.ProcessEnv): NodeJS.ProcessEnv`，`BridgeEnvOptions = { apiKey: string; baseUrl: string; model: string; dbPath: string; pathPrefix: string }`；`PythonBridgeOptions` 的 `repoRoot` 改名为 `cwd` 并新增 `pathPrefix: string`

- [ ] **Step 1: 写失败测试**（追加到 `python-bridge.test.ts`）

```ts
import { delimiter } from "path";
import { buildBridgeEnv } from "../python-bridge";

describe("buildBridgeEnv", () => {
  const options = {
    apiKey: "k",
    baseUrl: "https://api.deepseek.com/v1",
    model: "deepseek-chat",
    dbPath: ":memory:",
    pathPrefix: "C:\\py"
  };

  it("prefixes PATH with the bundled runtime", () => {
    const env = buildBridgeEnv(options, { PATH: "C:\\Windows" });
    expect(env.PATH).toBe(`C:\\py${delimiter}C:\\Windows`);
    expect(env.DEEPSEEK_API_KEY).toBe("k");
    expect(env.AGENT_DB_PATH).toBe(":memory:");
    expect(env.PYTHONIOENCODING).toBe("utf-8");
  });

  it("leaves PATH untouched when there is no prefix", () => {
    const env = buildBridgeEnv({ ...options, pathPrefix: "" }, { PATH: "C:\\Windows" });
    expect(env.PATH).toBe("C:\\Windows");
  });

  it("sets PATH to the prefix when the base env has none", () => {
    const env = buildBridgeEnv(options, {});
    expect(env.PATH).toBe("C:\\py");
  });
});
```

同时把 `makeBridge` 里的 `repoRoot: "."` 改为 `cwd: "."` 并加 `pathPrefix: ""`。

- [ ] **Step 2: 跑测试确认失败**

Run: `cd desktop && npx vitest run src/main/__tests__/python-bridge.test.ts`
Expected: FAIL（`buildBridgeEnv` 未导出）

- [ ] **Step 3: 实现**

`python-bridge.ts`：

- 导出 `BridgeEnvOptions` 与 `buildBridgeEnv`：展开 `baseEnv`，设置 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`、`AGENT_DB_PATH`、`PYTHONIOENCODING: "utf-8"`；`pathPrefix` 非空时 `PATH = withPathPrefix(pathPrefix, baseEnv.PATH)`
- `PythonBridgeOptions`：`repoRoot` → `cwd`，新增 `pathPrefix: string`
- `start()` 用 `cwd: this.options.cwd`，`env: buildBridgeEnv(this.options)`

`index.ts`：

- 模块顶部加 `app.setPath("userData", resolveUserDataPath(app.getPath("appData")));`（固定现有 `%APPDATA%\desktop`，避免 productName 变化导致设置/会话丢失）
- `startBridge` 改用：

```ts
const launch = resolveBridgeLaunch({
  isPackaged: app.isPackaged,
  resourcesPath: process.resourcesPath,
  appPath: app.getAppPath(),
  envPython: process.env.AGENT_PYTHON
});
bridge = new PythonBridge({
  pythonBin: launch.command,
  cwd: launch.cwd,
  pathPrefix: launch.pathPrefix,
  // 其余字段不变
});
```

- [ ] **Step 4: 跑测试确认通过**

Run: `cd desktop && npx vitest run src/main/__tests__/python-bridge.test.ts`
Expected: 全部 PASS

- [ ] **Step 5: 类型检查与全量桌面测试**

Run: `cd desktop && npm run typecheck && npm test`
Expected: 全绿

- [ ] **Step 6: 提交**

```bash
git add desktop/src/main/python-bridge.ts desktop/src/main/index.ts desktop/src/main/__tests__/python-bridge.test.ts
git commit -m "feat: 打包态使用内置运行时并固定 userData"
```

---

### Task 4: 运行时构建脚本

**Files:**
- Create: `scripts/runtime_builder.py`（纯函数 + 编排）
- Create: `scripts/build_runtime.py`（CLI 入口）
- Test: `tests/test_runtime_builder.py`

**Interfaces:**
- Consumes: 仓库根 `requirements.txt`、`bridge/`、`core/`、`llm/`、`tools/`、`context/`、`config.py`、`prompts.py`、`examples/`
- Produces:
  - `EMBED_VERSION = "3.12.8"`、`DEFAULT_EMBED_URL`、`EMBED_FILENAME`
  - `embed_url() -> str`（`AGENT_PYTHON_EMBED_URL` 覆盖）
  - `runtime_requirements(text: str) -> list[str]`（去空行/注释，排除 `pytest`）
  - `patch_pth(text: str) -> str`（补 `Lib\site-packages`、把 `#import site` 改为 `import site`，幂等）
  - `runtime_ready(python_dir: Path) -> bool`（`python.exe` 存在）
  - `copy_app_sources(src_root: Path, dest_root: Path) -> None`（复制固定清单，排除 `__pycache__` 与 `tests` 目录）
  - `build_runtime(repo_root: Path, out_dir: Path) -> None`（`out_dir` 默认 `scripts/runtime`，产出 `python/` 与 `app/`，末步冒烟）

- [ ] **Step 1: 写失败测试**（`tests/test_runtime_builder.py`）

```python
from pathlib import Path

from scripts.runtime_builder import (
    EMBED_FILENAME,
    copy_app_sources,
    embed_url,
    patch_pth,
    runtime_ready,
    runtime_requirements,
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


def test_runtime_ready_requires_python_exe(tmp_path):
    assert runtime_ready(tmp_path) is False
    (tmp_path / "python.exe").write_bytes(b"")
    assert runtime_ready(tmp_path) is True


def test_copy_app_sources_skips_tests_and_pycache(tmp_path):
    src = tmp_path / "src"
    (src / "bridge" / "tests").mkdir(parents=True)
    (src / "bridge" / "__pycache__").mkdir()
    (src / "bridge" / "main.py").write_text("x", encoding="utf-8")
    (src / "bridge" / "tests" / "test_x.py").write_text("x", encoding="utf-8")
    (src / "bridge" / "__pycache__" / "a.pyc").write_bytes(b"")
    (src / "config.py").write_text("x", encoding="utf-8")
    (src / "examples").mkdir()
    (src / "examples" / "mcp_demo_server.py").write_text("x", encoding="utf-8")
    (src / "desktop").mkdir()
    (src / "desktop" / "package.json").write_text("{}", encoding="utf-8")

    dest = tmp_path / "app"
    copy_app_sources(src, dest)

    assert (dest / "bridge" / "main.py").exists()
    assert (dest / "config.py").exists()
    assert (dest / "examples" / "mcp_demo_server.py").exists()
    assert not (dest / "bridge" / "tests").exists()
    assert not (dest / "bridge" / "__pycache__").exists()
    assert not (dest / "desktop").exists()
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_runtime_builder.py -v`
Expected: FAIL（`scripts.runtime_builder` 不存在）

- [ ] **Step 3: 实现 `scripts/runtime_builder.py`**

要点（函数签名与行为由测试固定）：

- `SOURCE_ENTRIES = ["bridge", "core", "llm", "tools", "context", "config.py", "prompts.py", "examples"]`；`copy_app_sources` 先删除 `dest_root` 再逐个复制，`shutil.copytree(..., ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "tests"))` / `copy2`
- `build_runtime`：
  1. `cache = repo_root / "scripts" / "cache"`；zip 不存在则用 `urllib.request.urlretrieve(embed_url(), zip_path)`
  2. `python_dir = out_dir / "python"`；`runtime_ready` 为假时删除残留并 `zipfile.ZipFile.extractall`
  3. 找到 `python_dir.glob("python3*._pth")` 的唯一文件，写回 `patch_pth`
  4. 无 pip 时下载 `https://bootstrap.pypa.io/get-pip.py` 到缓存并执行 `[python.exe, get_pip, "--no-warn-script-location"]`
  5. `[python.exe, "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location", *runtime_requirements(read_text(requirements.txt))]`
  6. `copy_app_sources(repo_root, out_dir / "app")`
  7. 冒烟：`subprocess.run([python.exe, "-m", "bridge.main"], cwd=out_dir/"app", env={**os.environ, "DEEPSEEK_API_KEY": "smoke", "AGENT_DB_PATH": 临时文件}, input="", capture_output=True, text=True, timeout=120)`；断言返回码 0、stderr 含 `[bridge] python=`、stdout 含 `{"type":"ready"}`，失败时抛 `RuntimeError` 并带输出末尾
  8. 打印产出的关键路径

`scripts/build_runtime.py`：`main()` 调 `build_runtime(Path(__file__).resolve().parents[1], repo_root / "scripts" / "runtime")`，失败打印原因并 `sys.exit(1)`。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_runtime_builder.py -v`
Expected: 全部 PASS

- [ ] **Step 5: 全量 Python 测试**

Run: `python -m pytest -q`
Expected: 全绿

- [ ] **Step 6: 提交**

```bash
git add scripts/runtime_builder.py scripts/build_runtime.py tests/test_runtime_builder.py
git commit -m "feat: 内置 Python 运行时构建脚本"
```

---

### Task 5: 安装包配置、npm 脚本与文档

**Files:**
- Modify: `desktop/electron-builder.yml`
- Modify: `desktop/package.json`
- Modify: `.gitignore`
- Modify: `README.md`

**Interfaces:**
- Consumes: Task 4 产出的 `scripts/runtime/python`、`scripts/runtime/app`
- Produces: `npm run build:runtime`、`npm run dist:win`；安装包 `desktop/dist/MiniAgentSetup-<version>.exe`

- [ ] **Step 1: 更新 `desktop/electron-builder.yml`**

```yaml
appId: com.studyspace.agent
productName: Mini Agent
directories:
  buildResources: build
extraResources:
  - from: ../scripts/runtime/python
    to: python
  - from: ../scripts/runtime/app
    to: app
```

`win` 段改为 `executableName: MiniAgent`、`target: [nsis]`；`nsis` 段改为 `artifactName: MiniAgentSetup-${version}.${ext}`、`oneClick: false`、`allowToChangeInstallationDirectory: true`、`createDesktopShortcut: true`、`shortcutName: Mini Agent`。其余段保留。

- [ ] **Step 2: 更新 `desktop/package.json` 脚本**

```json
"build:runtime": "python ../scripts/build_runtime.py",
"dist:win": "npm run build:runtime && npm run build && electron-builder --win",
```

- [ ] **Step 3: `.gitignore` 追加**

```
scripts/cache/
scripts/runtime/
```

- [ ] **Step 4: README 增加打包章节**

在桌面端使用说明之后加「打包 Windows 安装包」：构建前提（Node、Python 3.x 仅构建机需要）、`cd desktop && npm run dist:win`、产物位置、首次安装 SmartScreen 提示说明（未签名，选择「更多信息 → 仍要运行」）、内置运行时说明、MCP 示例仍写 `python examples/mcp_demo_server.py`。

- [ ] **Step 5: 验证配置可被 electron-builder 读取**

Run: `cd desktop && node -e "const yaml=require('js-yaml');const fs=require('fs');const c=yaml.load(fs.readFileSync('electron-builder.yml','utf8'));console.log(c.appId,c.productName,c.extraResources.length,c.nsis.oneClick)"`
Expected: `com.studyspace.agent Mini Agent 2 false`

- [ ] **Step 6: 提交**

```bash
git add desktop/electron-builder.yml desktop/package.json .gitignore README.md
git commit -m "feat: 安装包配置与打包脚本入口"
```

---

### Task 6: 构建安装包并验收

**Files:**
- 无源码改动（若 README 与实际产物不符则更新 `README.md`）

**Interfaces:**
- Consumes: Task 4、Task 5 的全部产出
- Produces: `desktop/dist/MiniAgentSetup-1.0.0.exe`、`desktop/dist/win-unpacked/`

- [ ] **Step 1: 全量测试**

Run: `python -m pytest -q`
Expected: 全绿

Run: `cd desktop && npm test && npm run typecheck`
Expected: 全绿

- [ ] **Step 2: 构建运行时**

Run: `cd desktop && npm run build:runtime`
Expected: 打印构建成功；`scripts/runtime/python/python.exe` 与 `scripts/runtime/app/bridge/main.py` 存在（脚本内冒烟已用内置解释器跑通 `bridge.main`）

- [ ] **Step 3: 打安装包**

Run: `cd desktop && npm run dist:win`
Expected: 产出 `desktop/dist/MiniAgentSetup-1.0.0.exe`，无报错

- [ ] **Step 4: 检查打包布局**

Run: `ls desktop/dist/win-unpacked/resources && ls desktop/dist/win-unpacked/resources/python/python.exe desktop/dist/win-unpacked/resources/app/bridge/main.py`
Expected: 有 `app`、`python`；两个文件存在

- [ ] **Step 5: 交付用户安装验收**

把安装包路径与验收清单（spec 第 10 节 2–8 条）交给用户；重点确认第 6 条日志出现 `[bridge] python=...resources\python\python.exe`。

- [ ] **Step 6: 提交（如有文档调整）**

```bash
git add README.md
git commit -m "docs: 补充安装包产物说明"
```
