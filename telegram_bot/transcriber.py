from __future__ import annotations

import asyncio
import logging
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Protocol

logger = logging.getLogger(__name__)


class Transcriber(Protocol):
    async def transcribe(self, media_path: Path) -> str:
        """Return the transcript for a local media file."""


@dataclass
class LocalWhisperTranscriber:
    model_name: str = "small"
    device: str = "cpu"
    compute_type: str = "int8"
    download_root: str = "/tmp/whisper"
    task: str = "transcribe"
    language: str | None = None

    def __post_init__(self) -> None:
        self._model = None

    async def warm_up(self) -> None:
        await asyncio.to_thread(self._get_model)

    async def transcribe(self, media_path: Path) -> str:
        return await asyncio.to_thread(self._transcribe_sync, media_path)

    def _get_model(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.model_name,
                device=self.device,
                compute_type=self.compute_type,
                download_root=self.download_root,
            )
        return self._model

    def _transcribe_sync(self, media_path: Path) -> str:
        model = self._get_model()
        with NamedTemporaryFile(suffix=".wav", prefix="whisper-audio-") as wav_file:
            self._convert_to_wav(media_path, Path(wav_file.name))
            start = time.monotonic()
            transcribe_kwargs: dict[str, object] = {
                "vad_filter": True,
                "task": self.task,
            }
            if self.language:
                transcribe_kwargs["language"] = self.language

            segments, info = model.transcribe(str(wav_file.name), **transcribe_kwargs)
            transcript = " ".join(segment.text.strip() for segment in segments).strip()
            elapsed_seconds = time.monotonic() - start
            logger.info(
                "Transcribed media",
                extra={
                    "whisper_model_name": self.model_name,
                    "whisper_task": self.task,
                    "whisper_configured_language": self.language,
                    "whisper_detected_language": getattr(info, "language", None),
                    "whisper_language_probability": getattr(
                        info,
                        "language_probability",
                        None,
                    ),
                    "whisper_duration": getattr(info, "duration", None),
                    "transcription_elapsed_seconds": round(elapsed_seconds, 3),
                    "transcript_length": len(transcript),
                },
            )
            return transcript

    def _convert_to_wav(self, media_path: Path, wav_path: Path) -> None:
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(media_path),
                "-ac",
                "1",
                "-ar",
                "16000",
                str(wav_path),
            ],
            check=True,
        )
