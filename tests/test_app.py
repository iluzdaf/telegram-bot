from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from telegram_bot.app import create_app
from telegram_bot.config import Settings


class FakeTranscriber:
    async def warm_up(self) -> None:
        return None

    async def transcribe(self, media_path: Path) -> str:
        return "unused"


def test_healthz() -> None:
    settings = Settings(
        telegram_bot_token="123:fake-token",
        webhook_secret="secret",
    )

    with TestClient(create_app(settings, FakeTranscriber(), start_telegram=False)) as client:
        response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_rejects_wrong_webhook_secret() -> None:
    settings = Settings(
        telegram_bot_token="123:fake-token",
        webhook_secret="secret",
    )

    with TestClient(create_app(settings, FakeTranscriber(), start_telegram=False)) as client:
        response = client.post("/webhook/wrong", json={"update_id": 1})

    assert response.status_code == 404
