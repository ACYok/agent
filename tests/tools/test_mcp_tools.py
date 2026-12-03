from mini_agent.tools.mcp_tools import (
    filtered_env,
    flatten_content,
    make_namespaced_name,
    mcp_schema_to_parameters,
    sanitize_component,
)
from types import SimpleNamespace

from mini_agent.tools.mcp_tools import tool_annotations


def test_sanitize_component():
    assert sanitize_component("my server") == "my_server"
    assert sanitize_component("a.b/c") == "a_b_c"
    assert sanitize_component("") == "_"


def test_namespaced_names_are_unique_and_bounded():
    used: set[str] = set()
    first = make_namespaced_name("srv", "echo", used)
    second = make_namespaced_name("srv", "echo", used)
    assert first == "srv__echo"
    assert second == "srv__echo_2"
    long_name = make_namespaced_name("s" * 80, "t" * 80, set())
    assert len(long_name) <= 64


def test_schema_fallback():
    assert mcp_schema_to_parameters(None) == {"type": "object", "properties": {}}
    assert mcp_schema_to_parameters({"type": "array"}) == {
        "type": "object",
        "properties": {},
    }
    schema = {"type": "object", "properties": {"text": {"type": "string"}}}
    assert mcp_schema_to_parameters(schema) == schema


def test_flatten_content():
    items = [
        {"type": "text", "text": "hello"},
        {"type": "text", "text": "world"},
        {"type": "image", "data": "..."},
    ]
    assert flatten_content(items) == "hello\nworld\n[image]"


def test_flatten_content_truncates():
    result = flatten_content([{"type": "text", "text": "x" * 100_000}])
    assert "已截断" in result
    assert len(result) < 100_000


def test_filtered_env_removes_secrets():
    base = {
        "PATH": "/bin",
        "DEEPSEEK_API_KEY": "sk",
        "GITHUB_TOKEN": "t",
        "DB_PASSWORD": "p",
        "SAFE_VALUE": "ok",
    }
    env = filtered_env(base, {"EXTRA": "1"})
    assert env["PATH"] == "/bin"
    assert env["SAFE_VALUE"] == "ok"
    assert env["EXTRA"] == "1"
    assert "DEEPSEEK_API_KEY" not in env
    assert "GITHUB_TOKEN" not in env
    assert "DB_PASSWORD" not in env


def test_tool_annotations_maps_hints():
    raw = SimpleNamespace(
        annotations=SimpleNamespace(readOnlyHint=True, destructiveHint=False)
    )
    assert tool_annotations(raw) == (True, False)
    raw = SimpleNamespace(
        annotations=SimpleNamespace(readOnlyHint=True, destructiveHint=True)
    )
    assert tool_annotations(raw) == (True, True)
    assert tool_annotations(SimpleNamespace(annotations=None)) == (False, False)
    assert tool_annotations(SimpleNamespace()) == (False, False)


def test_flatten_resource_contents_handles_text_and_blob():
    from mini_agent.tools.mcp_tools import flatten_resource_contents

    contents = [
        SimpleNamespace(text="hello"),
        SimpleNamespace(blob="QUJD"),
        SimpleNamespace(),
    ]
    assert (
        flatten_resource_contents(contents)
        == "hello\n[binary resource]\n[resource]"
    )
