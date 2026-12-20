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


def parse_language_codes(raw_value: str) -> tuple[str, ...]:
    codes: list[str] = []
    for raw_code in raw_value.split(","):
        code = raw_code.strip().lower()
        if code and code not in codes:
            codes.append(code)
    return tuple(codes)


def parse_threshold(raw_value: str) -> float:
    try:
        value = float(raw_value.strip() or "0.8")
    except ValueError as exc:
        raise ConfigError(
            "WHISPER_LANGUAGE_SWITCH_THRESHOLD must be a number between 0 and 1"
        ) from exc
    if not 0 <= value <= 1:
        raise ConfigError(
            "WHISPER_LANGUAGE_SWITCH_THRESHOLD must be a number between 0 and 1"
        )
    return value


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    webhook_secret: str
    whisper_model_name: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_cache_dir: str = "/tmp/whisper"
    whisper_task: str = "transcribe"
    whisper_language: str | None = None
    whisper_candidate_languages: tuple[str, ...] = ("en", "ms", "id")
    whisper_preferred_language: str = "en"
    whisper_language_switch_threshold: float = 0.8
    tmp_dir: str = "/tmp/telegram-bot"
    log_level: str = "INFO"
    allowed_chat_ids: frozenset[int] = frozenset()
    port: int = 8080
    media_bucket: str | None = None
    media_prefix: str = "telegram-media"
    gcp_project: str | None = None
    cloud_tasks_location: str | None = None
    cloud_tasks_queue: str | None = None
    cloud_tasks_task_url: str | None = None
    cloud_tasks_task_secret: str | None = None

    @property
    def durable_queue_enabled(self) -> bool:
        return all(
            (
                self.media_bucket,
                self.gcp_project,
                self.cloud_tasks_location,
                self.cloud_tasks_queue,
                self.cloud_tasks_task_url,
                self.cloud_tasks_task_secret,
            )
        )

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
            whisper_task=os.getenv("WHISPER_TASK", "transcribe").strip()
            or "transcribe",
            whisper_language=os.getenv("WHISPER_LANGUAGE", "").strip() or None,
            whisper_candidate_languages=parse_language_codes(
                os.getenv("WHISPER_CANDIDATE_LANGUAGES", "en,ms,id")
            ),
            whisper_preferred_language=os.getenv(
                "WHISPER_PREFERRED_LANGUAGE", "en"
            ).strip()
            or "en",
            whisper_language_switch_threshold=parse_threshold(
                os.getenv("WHISPER_LANGUAGE_SWITCH_THRESHOLD", "0.8")
            ),
            tmp_dir=os.getenv("TMP_DIR", "/tmp/telegram-bot").strip()
            or "/tmp/telegram-bot",
            log_level=os.getenv("LOG_LEVEL", "INFO").strip() or "INFO",
            allowed_chat_ids=parse_allowed_chat_ids(os.getenv("ALLOWED_CHAT_IDS", "")),
            port=int(os.getenv("PORT", "8080")),
            media_bucket=os.getenv("MEDIA_BUCKET", "").strip() or None,
            media_prefix=os.getenv("MEDIA_PREFIX", "telegram-media").strip()
            or "telegram-media",
            gcp_project=os.getenv("GCP_PROJECT", "").strip()
            or os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
            or None,
            cloud_tasks_location=os.getenv("CLOUD_TASKS_LOCATION", "").strip() or None,
            cloud_tasks_queue=os.getenv("CLOUD_TASKS_QUEUE", "").strip() or None,
            cloud_tasks_task_url=os.getenv("CLOUD_TASKS_TASK_URL", "").strip() or None,
            cloud_tasks_task_secret=os.getenv("CLOUD_TASKS_TASK_SECRET", "").strip()
            or None,
        )
