from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from telegram import Update
from telegram.ext import Application

from telegram_bot.bot import TelegramBot
from telegram_bot.config import Settings
from telegram_bot.jobs import TranscriptionJob
from telegram_bot.logs import configure_logging
from telegram_bot.queue import CloudTasksTranscriptionQueue
from telegram_bot.storage import GcsMediaStore
from telegram_bot.transcriber import LocalWhisperTranscriber, Transcriber
from telegram_bot.worker import TranscriptionWorker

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
    configure_logging(settings.log_level)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("huggingface_hub").setLevel(logging.WARNING)

    whisper = transcriber or LocalWhisperTranscriber(
        model_name=settings.whisper_model_name,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
        download_root=settings.whisper_cache_dir,
        task=settings.whisper_task,
        language=settings.whisper_language,
        candidate_languages=settings.whisper_candidate_languages,
        preferred_language=settings.whisper_preferred_language,
        language_switch_threshold=settings.whisper_language_switch_threshold,
    )
    media_store = (
        GcsMediaStore(settings.media_bucket or "")
        if settings.durable_queue_enabled
        else None
    )
    transcription_queue = (
        CloudTasksTranscriptionQueue(
            project=settings.gcp_project or "",
            location=settings.cloud_tasks_location or "",
            queue_name=settings.cloud_tasks_queue or "",
            task_url=settings.cloud_tasks_task_url or "",
            task_secret=settings.cloud_tasks_task_secret or "",
        )
        if settings.durable_queue_enabled
        else None
    )
    bot = TelegramBot(
        whisper,
        settings.tmp_dir,
        settings.allowed_chat_ids,
        media_store,
        transcription_queue,
        settings.media_prefix,
    )
    telegram_app = Application.builder().token(settings.telegram_bot_token).build()
    bot.register_handlers(telegram_app)
    seen_update_ids = RecentlySeenUpdateIds()
    transcription_worker = (
        TranscriptionWorker(whisper, media_store, telegram_app.bot)
        if media_store is not None
        else None
    )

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

    @app.post("/webhook/{secret:path}")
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

    @app.post("/tasks/transcribe")
    async def transcribe_task(
        request: Request,
        x_task_secret: str | None = Header(default=None),
    ) -> dict[str, bool]:
        if (
            settings.cloud_tasks_task_secret is None
            or x_task_secret != settings.cloud_tasks_task_secret
        ):
            raise HTTPException(status_code=404, detail="Not found")
        if transcription_worker is None:
            raise HTTPException(status_code=503, detail="Media store not configured")

        payload = await request.json()
        job = TranscriptionJob.from_dict(payload)
        await transcription_worker.process(job)
        return {"ok": True}

    return app
