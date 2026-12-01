from __future__ import annotations

import sys
from pathlib import Path

from scripts.runtime_builder import build_runtime


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    try:
        build_runtime(repo_root, repo_root / "scripts" / "runtime")
    except Exception as exc:
        print(f"[runtime] 构建失败: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
