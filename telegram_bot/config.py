from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


class ConfigError(ValueError):
    """Raised when required runtime configuration is missing."""


def parse_allowed_chat_ids(raw_value: str) -> frozenset[int]:
    chat_ids: set[int] = set()
    for raw_chat_id in raw_value.split(","):
        chat_id = raw_chat_id.strip()
        if not chat_id:
            continue
        try:
            chat_ids.add(int(chat_id))
        except ValueError as exc:
            raise ConfigError(
                "ALLOWED_CHAT_IDS must be a comma-separated list of integers"
            ) from exc
    return frozenset(chat_ids)


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    webhook_secret: str
    whisper_model_name: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_cache_dir: str = "/tmp/whisper"
    tmp_dir: str = "/tmp/telegram-bot"
    log_level: str = "INFO"
    allowed_chat_ids: frozenset[int] = frozenset()
    port: int = 8080

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()

        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        webhook_secret = os.getenv("WEBHOOK_SECRET", "").strip()

        missing = []
        if not token:
            missing.append("TELEGRAM_BOT_TOKEN")
        if not webhook_secret:
            missing.append("WEBHOOK_SECRET")
        if missing:
            joined = ", ".join(missing)
            raise ConfigError(f"Missing required environment variable(s): {joined}")

        return cls(
            telegram_bot_token=token,
            webhook_secret=webhook_secret,
            whisper_model_name=os.getenv("WHISPER_MODEL_NAME", "small").strip() or "small",
            whisper_device=os.getenv("WHISPER_DEVICE", "cpu").strip() or "cpu",
            whisper_compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "int8").strip() or "int8",
            whisper_cache_dir=os.getenv("WHISPER_CACHE_DIR", "/tmp/whisper").strip()
            or "/tmp/whisper",
            tmp_dir=os.getenv("TMP_DIR", "/tmp/telegram-bot").strip()
            or "/tmp/telegram-bot",
            log_level=os.getenv("LOG_LEVEL", "INFO").strip() or "INFO",
            allowed_chat_ids=parse_allowed_chat_ids(os.getenv("ALLOWED_CHAT_IDS", "")),
            port=int(os.getenv("PORT", "8080")),
        )
