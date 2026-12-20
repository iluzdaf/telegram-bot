from __future__ import annotations

import json
import logging

from telegram_bot.logs import JsonFormatter


def _record(**extra) -> logging.LogRecord:
    record = logging.LogRecord(
        "telegram_bot.transcriber", logging.INFO, __file__, 1, "Transcribed %s", ("media",), None
    )
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_json_formatter_includes_extra_fields() -> None:
    line = JsonFormatter().format(
        _record(
            whisper_chosen_language="en",
            whisper_candidate_language_probs={"en": 0.3, "ms": 0.6},
        )
    )
    entry = json.loads(line)

    assert entry["severity"] == "INFO"
    assert entry["message"] == "Transcribed media"
    assert entry["logger"] == "telegram_bot.transcriber"
    assert entry["whisper_chosen_language"] == "en"
    assert entry["whisper_candidate_language_probs"] == {"en": 0.3, "ms": 0.6}
    assert "args" not in entry
    assert "levelno" not in entry


def test_json_formatter_includes_exception() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        record = _record()
        record.exc_info = sys.exc_info()

    entry = json.loads(JsonFormatter().format(record))

    assert "ValueError: boom" in entry["exception"]
