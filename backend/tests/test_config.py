import pytest

from app.config import Settings


@pytest.mark.parametrize("raw", ["", "   ", "\t"])
def test_blank_secrets_count_as_unset(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", raw)
    monkeypatch.setenv("API_TOKEN", raw)
    settings = Settings(_env_file=None)
    assert settings.anthropic_api_key is None
    assert settings.api_token is None


def test_pasted_key_is_trimmed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", " sk-ant-abc \n")
    assert Settings(_env_file=None).anthropic_api_key == "sk-ant-abc"
