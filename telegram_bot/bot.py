from __future__ import annotations

from telegram.ext import Application, MessageHandler, filters

from telegram_bot.features.video_transcription import VideoTranscriptionFeature
from telegram_bot.transcriber import Transcriber


class TelegramBot:
    def __init__(self, transcriber: Transcriber, tmp_dir: str) -> None:
        self.video_transcription = VideoTranscriptionFeature(transcriber, tmp_dir)

    def register_handlers(self, application: Application) -> None:
        application.add_handler(
            MessageHandler(filters.VIDEO_NOTE, self.video_transcription.handle_update)
        )
