from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from telegram import Update
from telegram.ext import Application

from telegram_bot.bot import TelegramBot
from telegram_bot.config import Settings
from telegram_bot.transcriber import LocalWhisperTranscriber, Transcriber

logger = logging.getLogger(__name__)
MAX_SEEN_UPDATE_IDS = 1000


class RecentlySeenUpdateIds:
    def __init__(self, max_size: int = MAX_SEEN_UPDATE_IDS) -> None:
        self.max_size = max_size
        self.update_ids: OrderedDict[int, None] = OrderedDict()
        self.lock = asyncio.Lock()

    async def mark_if_new(self, update_id: int | None) -> bool:
        if update_id is None:
            return True

        async with self.lock:
            if update_id in self.update_ids:
                return False

            self.update_ids[update_id] = None
            self.update_ids.move_to_end(update_id)
            while len(self.update_ids) > self.max_size:
                self.update_ids.popitem(last=False)
            return True


def create_app(
    settings: Settings | None = None,
    transcriber: Transcriber | None = None,
    start_telegram: bool = True,
) -> FastAPI:
    settings = settings or Settings.from_env()
    logging.basicConfig(level=settings.log_level)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("huggingface_hub").setLevel(logging.WARNING)

    whisper = transcriber or LocalWhisperTranscriber(
        model_name=settings.whisper_model_name,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
        download_root=settings.whisper_cache_dir,
    )
    bot = TelegramBot(whisper, settings.tmp_dir, settings.allowed_chat_ids)
    telegram_app = Application.builder().token(settings.telegram_bot_token).build()
    bot.register_handlers(telegram_app)
    seen_update_ids = RecentlySeenUpdateIds()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if hasattr(whisper, "warm_up"):
            await whisper.warm_up()
        if start_telegram:
            await telegram_app.initialize()
            await telegram_app.start()
        try:
            yield
        finally:
            if start_telegram:
                await telegram_app.stop()
                await telegram_app.shutdown()

    app = FastAPI(lifespan=lifespan)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    async def process_update_safely(update: Update) -> None:
        try:
            await telegram_app.process_update(update)
        except Exception:
            logger.exception("Failed to process Telegram update")

    @app.post("/webhook/{secret}")
    async def telegram_webhook(
        secret: str,
        request: Request,
        background_tasks: BackgroundTasks,
    ) -> dict[str, bool]:
        if secret != settings.webhook_secret:
            raise HTTPException(status_code=404, detail="Not found")

        payload = await request.json()
        update = Update.de_json(payload, telegram_app.bot)
        if await seen_update_ids.mark_if_new(update.update_id):
            background_tasks.add_task(process_update_safely, update)
        return {"ok": True}

    return app
