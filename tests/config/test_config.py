import pytest

from mini_agent.config.settings import Settings, load_settings


def test_defaults(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.delenv("DEEPSEEK_BASE_URL", raising=False)
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)
    monkeypatch.delenv("MAX_STEPS", raising=False)
    assert load_settings() == Settings(
        api_key="test-key",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-chat",
        max_steps=8,
    )


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("DEEPSEEK_MODEL", "local-model")
    monkeypatch.setenv("MAX_STEPS", "3")
    assert load_settings() == Settings(
        api_key="k",
        base_url="http://localhost:11434/v1",
        model="local-model",
        max_steps=3,
    )


def test_missing_api_key_raises(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(ValueError):
        load_settings()
