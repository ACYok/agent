from dataclasses import dataclass, field
from typing import Any

_ALLOWED_KEYS = {
    "transport",
    "command",
    "args",
    "env",
    "url",
    "headers",
    "enabled",
    "trusted",
}


class McpConfigError(ValueError):
    pass


@dataclass(frozen=True)
class McpServerConfig:
    name: str
    transport: str = "stdio"
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    trusted: bool = True


def _string_list(value: Any, label: str) -> list[str]:
    if not isinstance(value, list) or not all(
        isinstance(item, str) for item in value
    ):
        raise McpConfigError(f"{label} 必须是字符串数组")
    return list(value)


def _string_map(value: Any, label: str) -> dict[str, str]:
    if not isinstance(value, dict) or not all(
        isinstance(key, str) and isinstance(val, str)
        for key, val in value.items()
    ):
        raise McpConfigError(f"{label} 必须是字符串到字符串的对象")
    return dict(value)


def parse_server_config(name: str, raw: object) -> McpServerConfig:
    if not isinstance(raw, dict):
        raise McpConfigError(f"{name}: 配置必须是对象")
    unknown = set(raw) - _ALLOWED_KEYS
    if unknown:
        raise McpConfigError(f"{name}: 未知字段 {sorted(unknown)}")
    transport = raw.get("transport", "stdio")
    if transport not in {"stdio", "http"}:
        raise McpConfigError(f"{name}: transport 必须是 stdio 或 http")
    if transport == "http":
        raise McpConfigError(f"{name}: 暂不支持 http 传输")
    command = raw.get("command", "")
    if not isinstance(command, str) or not command.strip():
        raise McpConfigError(f"{name}: command 必须是非空字符串")
    args = _string_list(raw.get("args", []), f"{name}: args")
    env = _string_map(raw.get("env", {}), f"{name}: env")
    url = raw.get("url", "")
    if not isinstance(url, str):
        raise McpConfigError(f"{name}: url 必须是字符串")
    headers = _string_map(raw.get("headers", {}), f"{name}: headers")
    if url or headers:
        raise McpConfigError(f"{name}: stdio 配置不能包含 url/headers")
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        raise McpConfigError(f"{name}: enabled 必须是布尔值")
    trusted = raw.get("trusted", transport == "stdio")
    if not isinstance(trusted, bool):
        raise McpConfigError(f"{name}: trusted 必须是布尔值")
    return McpServerConfig(
        name=name,
        transport=transport,
        command=command.strip(),
        args=args,
        env=env,
        enabled=enabled,
        trusted=trusted,
    )
