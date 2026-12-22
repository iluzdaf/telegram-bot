from __future__ import annotations

import asyncio
import logging
import subprocess
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Protocol, Sequence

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
    fallback_language: str | None = None
    language_switch_threshold: float = 0.8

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
            # Read the WAV ourselves rather than passing a path: faster-whisper's own
            # decoder goes through PyAV, whose API changes between releases.
            audio = read_wav(Path(wav_file.name))
            language_choice: dict[str, object] = {}
            if self.language:
                transcribe_kwargs["language"] = self.language
            elif self.fallback_language:
                detected, _, all_language_probs = model.detect_language(
                    audio=audio,
                    vad_filter=True,
                )
                chosen = choose_language(
                    all_language_probs,
                    fallback=self.fallback_language,
                    switch_threshold=self.language_switch_threshold,
                )
                language_choice = {
                    "whisper_raw_detected_language": detected,
                    "whisper_top_language_probs": {
                        code: round(prob, 4)
                        for code, prob in sorted(
                            all_language_probs, key=lambda item: item[1], reverse=True
                        )[:5]
                    },
                    "whisper_chosen_language": chosen,
                }
                if chosen:
                    transcribe_kwargs["language"] = chosen

            segments, info = model.transcribe(audio, **transcribe_kwargs)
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
                    **language_choice,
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
                "-c:a",
                "pcm_s16le",
                str(wav_path),
            ],
            check=True,
        )


# Languages Whisper splits the same speech between. Their probabilities are added up
# when judging how sure Whisper is: Malay speech is often scored as part "ms", part "id".
LANGUAGE_FAMILIES: tuple[frozenset[str], ...] = (
    frozenset({"ms", "id"}),
    frozenset({"zh", "yue"}),
)


def choose_language(
    all_language_probs: Sequence[tuple[str, float]],
    *,
    fallback: str,
    switch_threshold: float,
) -> str | None:
    """Use Whisper's top language only when it's sure; otherwise use `fallback`.

    Any language other than `fallback` has to clear the same bar: Whisper's
    probability for it, plus its close relatives in LANGUAGE_FAMILIES, must be at
    least `switch_threshold`. Otherwise the note is transcribed in `fallback`.
    Accented English that Whisper half-hears as Malay or Chinese stays English.

    Returns None when there are no probabilities, so the caller can fall back to
    Whisper's own guess.
    """
    if not all_language_probs:
        return None
    probs = dict(all_language_probs)
    top_language = max(probs, key=probs.__getitem__)
    if top_language == fallback:
        return fallback

    family = next(
        (members for members in LANGUAGE_FAMILIES if top_language in members),
        frozenset({top_language}),
    )
    confidence = sum(probs.get(code, 0.0) for code in family)
    if confidence >= switch_threshold:
        return top_language
    return fallback


def read_wav(wav_path: Path):
    """Return a 16-bit PCM WAV file as the float32 array Whisper expects."""
    import numpy as np

    with wave.open(str(wav_path), "rb") as wav:
        if wav.getsampwidth() != 2:
            raise ValueError(f"Expected 16-bit PCM audio, got {wav.getsampwidth() * 8}-bit")
        frames = wav.readframes(wav.getnframes())
        channels = wav.getnchannels()
    audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    return audio
