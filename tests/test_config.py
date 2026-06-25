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
