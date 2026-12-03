import pytest

from mini_agent.prompts.loader import load_prompt


def test_load_system_prompt_returns_markdown():
    text = load_prompt("system")
    assert "不要编造工具没有返回的信息" in text


def test_missing_prompt_raises_file_not_found():
    with pytest.raises(FileNotFoundError):
        load_prompt("not_exists")
