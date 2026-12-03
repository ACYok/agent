import sys
from typing import NoReturn


def fail_missing_dependency(exc: ModuleNotFoundError) -> NoReturn:
    print(
        f"缺少依赖 {exc.name}，请先在仓库根执行 pip install -e .",
        file=sys.stderr,
    )
    sys.exit(1)
