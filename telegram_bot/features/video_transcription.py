from __future__ import annotations

import logging
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from telegram import Update
from telegram.ext import ContextTypes

from telegram_bot.jobs import TranscriptionJob
from telegram_bot.queue import TranscriptionQueue
from telegram_bot.storage import MediaStore
from telegram_bot.text import split_telegram_text
from telegram_bot.transcriber import Transcriber

logger = logging.getLogger(__name__)


class VideoTranscriptionFeature:
    MEDIA_FIELDS = ("video_note", "voice")
    MEDIA_SUFFIXES = {
        "video_note": ".mp4",
        "voice": ".ogg",
    }

    def __init__(
        self,
        transcriber: Transcriber,
        tmp_dir: str | Path,
        allowed_chat_ids: frozenset[int],
        media_store: MediaStore | None = None,
        transcription_queue: TranscriptionQueue | None = None,
        media_prefix: str = "telegram-media",
    ) -> None:
        self.transcriber = transcriber
        self.tmp_dir = Path(tmp_dir)
        self.allowed_chat_ids = allowed_chat_ids
        self.media_store = media_store
        self.transcription_queue = transcription_queue
        self.media_prefix = media_prefix.strip("/")

    async def handle_update(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.effective_message
        if message is None:
            return

        media_field, media = self._get_media(message)
        if media_field is None or media is None:
            return
        if not self._is_allowed(update):
            return

        media_path: Path | None = None
        stored_object_name: str | None = None
        try:
            self.tmp_dir.mkdir(parents=True, exist_ok=True)
            telegram_file = await context.bot.get_file(media.file_id)
            with NamedTemporaryFile(
                suffix=self.MEDIA_SUFFIXES[media_field],
                prefix="telegram-media-",
                dir=self.tmp_dir,
                delete=False,
            ) as tmp_file:
                media_path = Path(tmp_file.name)

            await telegram_file.download_to_drive(custom_path=media_path)
            if self.media_store is not None and self.transcription_queue is not None:
                job = self._build_job(update, message, media_path.suffix)
                stored_object_name = job.object_name
                self.media_store.upload(media_path, stored_object_name)
                self.transcription_queue.enqueue(job)
                logger.info(
                    "Queued Telegram media for transcription",
                    extra={
                        "telegram_update_id": update.update_id,
                        "telegram_chat_id": update.effective_chat.id
                        if update.effective_chat is not None
                        else None,
                        "telegram_message_id": message.message_id,
                        "media_object_name": stored_object_name,
                    },
                )
                return

            transcript = await self.transcriber.transcribe(media_path)
            for chunk in split_telegram_text(transcript):
                await message.reply_text(
                    chunk,
                    reply_to_message_id=message.message_id,
                    allow_sending_without_reply=True,
                )
        except Exception:
            logger.exception("Failed to transcribe Telegram message")
            if stored_object_name is not None and self.media_store is not None:
                try:
                    self.media_store.delete(stored_object_name)
                except Exception:
                    logger.exception("Failed to delete queued media after enqueue failure")
            await message.reply_text(
                "Sorry, I couldn't transcribe that message.",
                reply_to_message_id=message.message_id,
                allow_sending_without_reply=True,
            )
        finally:
            if media_path is not None:
                media_path.unlink(missing_ok=True)

    def _is_allowed(self, update: Update) -> bool:
        if not self.allowed_chat_ids:
            return True

        chat = update.effective_chat
        return chat is not None and chat.id in self.allowed_chat_ids

    def _get_media(self, message: object) -> tuple[str | None, object | None]:
        for field in self.MEDIA_FIELDS:
            media = getattr(message, field, None)
            if media is not None:
                return field, media
        return None, None

    def _build_job(
        self,
        update: Update,
        message: object,
        media_suffix: str,
    ) -> TranscriptionJob:
        chat = update.effective_chat
        if chat is None:
            raise ValueError("Cannot queue transcription without a chat id")

        object_name = (
            f"{self.media_prefix}/"
            f"{update.update_id or 'unknown'}-"
            f"{getattr(message, 'message_id')}-"
            f"{uuid4().hex}{media_suffix}"
        )
        return TranscriptionJob(
            update_id=update.update_id,
            chat_id=chat.id,
            message_id=getattr(message, "message_id"),
            object_name=object_name,
            media_suffix=media_suffix,
        )
