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
    "auth",
    "oauth_client_id",
    "oauth_client_secret",
    "oauth_redirect_port",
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
    auth: str = ""
    oauth_client_id: str = ""
    oauth_client_secret: str = ""
    oauth_redirect_port: int = 8765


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
    command = raw.get("command", "")
    if not isinstance(command, str):
        raise McpConfigError(f"{name}: command 必须是字符串")
    args = _string_list(raw.get("args", []), f"{name}: args")
    env = _string_map(raw.get("env", {}), f"{name}: env")
    url = raw.get("url", "")
    if not isinstance(url, str):
        raise McpConfigError(f"{name}: url 必须是字符串")
    headers = _string_map(raw.get("headers", {}), f"{name}: headers")
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        raise McpConfigError(f"{name}: enabled 必须是布尔值")
    trusted = raw.get("trusted", transport == "stdio")
    if not isinstance(trusted, bool):
        raise McpConfigError(f"{name}: trusted 必须是布尔值")
    auth = raw.get("auth", "")
    if auth not in {"", "oauth"}:
        raise McpConfigError(f"{name}: auth 必须是 oauth 或省略")
    oauth_client_id = raw.get("oauth_client_id", "")
    oauth_client_secret = raw.get("oauth_client_secret", "")
    if not isinstance(oauth_client_id, str) or not isinstance(
        oauth_client_secret, str
    ):
        raise McpConfigError(
            f"{name}: oauth_client_id/oauth_client_secret 必须是字符串"
        )
    oauth_redirect_port = raw.get("oauth_redirect_port", 8765)
    if (
        not isinstance(oauth_redirect_port, int)
        or isinstance(oauth_redirect_port, bool)
        or not 1024 <= oauth_redirect_port <= 65535
    ):
        raise McpConfigError(f"{name}: oauth_redirect_port 必须在 1024-65535")
    if auth != "oauth" and (
        oauth_client_id or oauth_client_secret or "oauth_redirect_port" in raw
    ):
        raise McpConfigError(f"{name}: oauth_* 需要 auth=oauth")
    if oauth_client_secret and not oauth_client_id:
        raise McpConfigError(f"{name}: oauth_client_secret 需要 oauth_client_id")
    if transport == "http":
        if not url:
            raise McpConfigError(f"{name}: http 配置需要 url")
        if not url.startswith(("http://", "https://")):
            raise McpConfigError(f"{name}: url 必须以 http:// 或 https:// 开头")
        if command.strip():
            raise McpConfigError(f"{name}: http 配置不能包含 command")
        if args:
            raise McpConfigError(f"{name}: http 配置不能包含 args")
        if env:
            raise McpConfigError(f"{name}: http 配置不能包含 env")
        if auth == "oauth" and any(
            key.lower() == "authorization" for key in headers
        ):
            raise McpConfigError(
                f"{name}: OAuth 模式不能同时设置 Authorization 请求头"
            )
        return McpServerConfig(
            name=name,
            transport="http",
            url=url,
            headers=headers,
            enabled=enabled,
            trusted=trusted,
            auth=auth,
            oauth_client_id=oauth_client_id,
            oauth_client_secret=oauth_client_secret,
            oauth_redirect_port=oauth_redirect_port,
        )
    if auth:
        raise McpConfigError(f"{name}: stdio 配置中 auth 必须省略")
    if not command.strip():
        raise McpConfigError(f"{name}: command 必须是非空字符串")
    if url or headers:
        raise McpConfigError(f"{name}: stdio 配置不能包含 url/headers")
    return McpServerConfig(
        name=name,
        transport="stdio",
        command=command.strip(),
        args=args,
        env=env,
        enabled=enabled,
        trusted=trusted,
    )
