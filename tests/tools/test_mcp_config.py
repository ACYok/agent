import pytest

from mini_agent.tools.mcp_config import McpConfigError, parse_server_config


def test_parse_stdio_config_defaults():
    config = parse_server_config(
        "demo", {"command": "python", "args": ["a"], "env": {"K": "V"}}
    )
    assert config.name == "demo"
    assert config.transport == "stdio"
    assert config.command == "python"
    assert config.args == ["a"]
    assert config.env == {"K": "V"}
    assert config.enabled is True
    assert config.url == ""
    assert config.headers == {}


def test_parse_rejects_missing_command():
    with pytest.raises(McpConfigError, match="command"):
        parse_server_config("x", {"args": []})


def test_parse_rejects_unknown_fields():
    with pytest.raises(McpConfigError, match="未知字段"):
        parse_server_config("x", {"command": "python", "bogus": 1})


def test_parse_rejects_non_string_args():
    with pytest.raises(McpConfigError, match="args"):
        parse_server_config("x", {"command": "python", "args": ["a", 1]})


def test_parse_rejects_non_string_env():
    with pytest.raises(McpConfigError, match="env"):
        parse_server_config("x", {"command": "python", "env": {"A": 1}})


def test_parse_http_config():
    config = parse_server_config(
        "web",
        {
            "transport": "http",
            "url": "https://example.com/mcp",
            "headers": {"A": "1"},
        },
    )
    assert config.transport == "http"
    assert config.url == "https://example.com/mcp"
    assert config.headers == {"A": "1"}
    assert config.trusted is False
    assert config.command == ""
    assert config.args == []
    assert config.env == {}


def test_parse_rejects_http_without_url():
    with pytest.raises(McpConfigError, match="url"):
        parse_server_config("x", {"transport": "http"})


def test_parse_rejects_http_bad_scheme():
    with pytest.raises(McpConfigError, match="http"):
        parse_server_config(
            "x", {"transport": "http", "url": "ftp://example.com/mcp"}
        )


def test_parse_rejects_http_command():
    with pytest.raises(McpConfigError, match="command"):
        parse_server_config(
            "x",
            {
                "transport": "http",
                "url": "https://example.com/mcp",
                "command": "python",
            },
        )


def test_parse_rejects_stdio_url():
    with pytest.raises(McpConfigError, match="url"):
        parse_server_config(
            "x", {"command": "python", "url": "https://example.com/mcp"}
        )


def test_parse_rejects_non_object():
    with pytest.raises(McpConfigError, match="对象"):
        parse_server_config("x", ["command"])


@pytest.mark.parametrize(
    "raw",
    [
        {"command": "python", "enabled": 1},
        {"command": "python", "trusted": 1},
        {"command": "python", "headers": {"A": "1"}},
        {"command": "python", "transport": "grpc"},
        {"command": "python", "url": 123},
        {"command": "python", "args": "x"},
        {"command": "python", "env": {1: "x"}},
    ],
)
def test_parse_rejects_invalid_field_types(raw):
    with pytest.raises(McpConfigError):
        parse_server_config("x", raw)


def test_parse_trusted_defaults_true_for_stdio():
    assert parse_server_config("x", {"command": "python"}).trusted is True


def test_parse_preserves_explicit_untrusted():
    config = parse_server_config("x", {"command": "python", "trusted": False})
    assert config.trusted is False
