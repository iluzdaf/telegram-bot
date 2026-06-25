from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class Transcriber(Protocol):
    async def transcribe(self, media_path: Path) -> str:
        """Return the transcript for a local media file."""


@dataclass
class LocalWhisperTranscriber:
    model_name: str = "small"
    device: str = "cpu"
    compute_type: str = "int8"
    download_root: str = "/tmp/whisper"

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
        segments, _info = model.transcribe(str(media_path), vad_filter=True)
        return " ".join(segment.text.strip() for segment in segments).strip()

