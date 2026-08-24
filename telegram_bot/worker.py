from __future__ import annotations

import logging
from pathlib import Path
from tempfile import NamedTemporaryFile

from telegram import Bot

from telegram_bot.jobs import TranscriptionJob
from telegram_bot.storage import MediaStore
from telegram_bot.text import split_telegram_text
from telegram_bot.transcriber import Transcriber

logger = logging.getLogger(__name__)


class TranscriptionWorker:
    def __init__(
        self,
        transcriber: Transcriber,
        media_store: MediaStore,
        bot: Bot,
    ) -> None:
        self.transcriber = transcriber
        self.media_store = media_store
        self.bot = bot

    async def process(self, job: TranscriptionJob) -> None:
        with NamedTemporaryFile(
            suffix=job.media_suffix,
            prefix="queued-telegram-media-",
        ) as media_file:
            media_path = Path(media_file.name)
            self.media_store.download(job.object_name, media_path)
            transcript = await self.transcriber.transcribe(media_path)
            for chunk in split_telegram_text(transcript):
                await self.bot.send_message(
                    chat_id=job.chat_id,
                    text=chunk,
                    reply_to_message_id=job.message_id,
                    allow_sending_without_reply=True,
                )

        self.media_store.delete(job.object_name)
        logger.info(
            "Processed queued transcription",
            extra={
                "telegram_update_id": job.update_id,
                "telegram_chat_id": job.chat_id,
                "telegram_message_id": job.message_id,
                "media_object_name": job.object_name,
            },
        )
