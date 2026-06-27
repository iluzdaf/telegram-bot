from __future__ import annotations

import logging
from pathlib import Path
from tempfile import NamedTemporaryFile

from telegram import Update
from telegram.ext import ContextTypes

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
    ) -> None:
        self.transcriber = transcriber
        self.tmp_dir = Path(tmp_dir)
        self.allowed_chat_ids = allowed_chat_ids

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
            transcript = await self.transcriber.transcribe(media_path)
            for chunk in split_telegram_text(transcript):
                await message.reply_text(
                    chunk,
                    reply_to_message_id=message.message_id,
                    allow_sending_without_reply=True,
                )
        except Exception:
            logger.exception("Failed to transcribe Telegram message")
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
