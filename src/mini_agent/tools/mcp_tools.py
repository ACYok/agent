import re
from collections.abc import Mapping

NAME_LIMIT = 64
CONTENT_LIMIT = 64_000
TRUNCATED = "\n…（已截断）"

_INVALID_CHARS = re.compile(r"[^A-Za-z0-9_-]")
_SECRET_PATTERN = re.compile(
    r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)", re.IGNORECASE
)


def sanitize_component(value: str) -> str:
    cleaned = _INVALID_CHARS.sub("_", value)
    return cleaned or "_"


def make_namespaced_name(server: str, tool: str, used: set[str]) -> str:
    base = f"{sanitize_component(server)}__{sanitize_component(tool)}"[:NAME_LIMIT]
    name = base
    counter = 2
    while name in used:
        suffix = f"_{counter}"
        name = base[: NAME_LIMIT - len(suffix)] + suffix
        counter += 1
    used.add(name)
    return name


def mcp_schema_to_parameters(schema: dict | None) -> dict:
    if not isinstance(schema, dict) or schema.get("type") != "object":
        return {"type": "object", "properties": {}}
    return schema


def tool_annotations(raw: object) -> tuple[bool, bool]:
    annotations = getattr(raw, "annotations", None)
    if annotations is None:
        return False, False
    return (
        bool(getattr(annotations, "readOnlyHint", False)),
        bool(getattr(annotations, "destructiveHint", False)),
    )


def _field(item, key: str):
    if isinstance(item, Mapping):
        return item.get(key)
    return getattr(item, key, None)


def flatten_content(items: list) -> str:
    parts: list[str] = []
    for item in items:
        kind = _field(item, "type")
        if kind == "text":
            parts.append(str(_field(item, "text") or ""))
        elif kind == "image":
            parts.append("[image]")
        else:
            parts.append("[resource]")
    text = "\n".join(parts)
    if len(text) > CONTENT_LIMIT:
        text = text[:CONTENT_LIMIT] + TRUNCATED
    return text


def flatten_resource_contents(contents: list) -> str:
    parts: list[str] = []
    for item in contents:
        text = getattr(item, "text", None)
        if isinstance(text, str):
            parts.append(text)
        elif getattr(item, "blob", None) is not None:
            parts.append("[binary resource]")
        else:
            parts.append("[resource]")
    result = "\n".join(parts)
    if len(result) > CONTENT_LIMIT:
        result = result[:CONTENT_LIMIT] + TRUNCATED
    return result


def filtered_env(
    base: Mapping[str, str], extra: Mapping[str, str]
) -> dict[str, str]:
    env = {
        key: str(value)
        for key, value in base.items()
        if not _SECRET_PATTERN.search(key) and not key.startswith("DEEPSEEK_")
    }
    env.update({str(key): str(value) for key, value in extra.items()})
    return env
