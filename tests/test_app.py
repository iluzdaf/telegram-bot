from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from telegram_bot.app import RecentlySeenUpdateIds, create_app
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


def test_accepts_webhook_secret_with_slash() -> None:
    settings = Settings(
        telegram_bot_token="123:fake-token",
        webhook_secret="alpha/beta",
    )

    with TestClient(create_app(settings, FakeTranscriber(), start_telegram=False)) as client:
        response = client.post("/webhook/alpha/beta", json={"update_id": 1})

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_rejects_wrong_webhook_secret_with_slash_route() -> None:
    settings = Settings(
        telegram_bot_token="123:fake-token",
        webhook_secret="alpha/beta",
    )

    with TestClient(create_app(settings, FakeTranscriber(), start_telegram=False)) as client:
        response = client.post("/webhook/alpha/wrong", json={"update_id": 1})

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_recently_seen_update_ids_suppresses_duplicates() -> None:
    seen_update_ids = RecentlySeenUpdateIds(max_size=2)

    assert await seen_update_ids.mark_if_new(1) is True
    assert await seen_update_ids.mark_if_new(1) is False
    assert await seen_update_ids.mark_if_new(2) is True
    assert await seen_update_ids.mark_if_new(3) is True
    assert await seen_update_ids.mark_if_new(1) is True
