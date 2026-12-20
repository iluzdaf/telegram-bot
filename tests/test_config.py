from __future__ import annotations

import pytest

from telegram_bot.config import ConfigError, parse_allowed_chat_ids


def test_parse_allowed_chat_ids() -> None:
    assert parse_allowed_chat_ids("123, -100456, 789") == frozenset(
        {123, -100456, 789}
    )


def test_parse_allowed_chat_ids_ignores_empty_values() -> None:
    assert parse_allowed_chat_ids("123,, ") == frozenset({123})


def test_parse_allowed_chat_ids_rejects_invalid_values() -> None:
    with pytest.raises(ConfigError):
        parse_allowed_chat_ids("123,not-a-chat-id")


def test_settings_language_defaults(monkeypatch) -> None:
    from telegram_bot.config import Settings

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("WEBHOOK_SECRET", "secret")
    for name in (
        "WHISPER_CANDIDATE_LANGUAGES",
        "WHISPER_PREFERRED_LANGUAGE",
        "WHISPER_LANGUAGE_SWITCH_THRESHOLD",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("telegram_bot.config.load_dotenv", lambda: None)

    settings = Settings.from_env()

    assert settings.whisper_candidate_languages == ("en", "ms", "id")
    assert settings.whisper_preferred_language == "en"
    assert settings.whisper_language_switch_threshold == 0.8


def test_settings_empty_candidates_disables_language_choice(monkeypatch) -> None:
    from telegram_bot.config import Settings

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("WEBHOOK_SECRET", "secret")
    monkeypatch.setenv("WHISPER_CANDIDATE_LANGUAGES", "")
    monkeypatch.setattr("telegram_bot.config.load_dotenv", lambda: None)

    assert Settings.from_env().whisper_candidate_languages == ()


def test_parse_threshold_rejects_out_of_range() -> None:
    from telegram_bot.config import parse_threshold

    with pytest.raises(ConfigError):
        parse_threshold("1.5")
