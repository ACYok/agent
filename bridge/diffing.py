import difflib

DIFF_LIMIT = 20_000
TRUNCATED = "\n…（已截断）"


def _truncate(text: str, limit: int) -> str:
    if len(text) > limit:
        return text[:limit] + TRUNCATED
    return text


def unified_diff_text(
    old: str, new: str, path: str, limit: int = DIFF_LIMIT
) -> str:
    diff = "\n".join(
        difflib.unified_diff(
            old.splitlines(),
            new.splitlines(),
            fromfile=path,
            tofile=path,
            lineterm="",
        )
    )
    return _truncate(diff, limit)


def snippet_diff(
    old_string: str, new_string: str, limit: int = DIFF_LIMIT
) -> str:
    lines = [f"- {line}" for line in old_string.splitlines()]
    lines.extend(f"+ {line}" for line in new_string.splitlines())
    return _truncate("\n".join(lines), limit)
