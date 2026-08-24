from __future__ import annotations

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from telegram_bot.features.video_transcription import VideoTranscriptionFeature
from telegram_bot.queue import TranscriptionQueue
from telegram_bot.storage import MediaStore
from telegram_bot.transcriber import Transcriber


class TelegramBot:
    def __init__(
        self,
        transcriber: Transcriber,
        tmp_dir: str,
        allowed_chat_ids: frozenset[int],
        media_store: MediaStore | None = None,
        transcription_queue: TranscriptionQueue | None = None,
        media_prefix: str = "telegram-media",
    ) -> None:
        self.video_transcription = VideoTranscriptionFeature(
            transcriber,
            tmp_dir,
            allowed_chat_ids,
            media_store,
            transcription_queue,
            media_prefix,
        )

    def register_handlers(self, application: Application) -> None:
        application.add_handler(CommandHandler("chatid", self.reply_chat_id))
        application.add_handler(
            MessageHandler(
                filters.VIDEO_NOTE | filters.VOICE,
                self.video_transcription.handle_update,
            )
        )

    async def reply_chat_id(
        self,
        update: Update,
        _context: ContextTypes.DEFAULT_TYPE,
    ) -> None:
        message = update.effective_message
        chat = update.effective_chat
        if message is None or chat is None:
            return

        await message.reply_text(str(chat.id))
