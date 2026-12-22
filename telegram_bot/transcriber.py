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
    candidate_languages: tuple[str, ...] = ()
    preferred_language: str = "en"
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
            elif self.candidate_languages:
                detected, _, all_language_probs = model.detect_language(
                    audio=audio,
                    vad_filter=True,
                )
                chosen = choose_language(
                    all_language_probs,
                    candidates=self.candidate_languages,
                    preferred=self.preferred_language,
                    switch_threshold=self.language_switch_threshold,
                )
                language_choice = {
                    "whisper_raw_detected_language": detected,
                    "whisper_candidate_language_probs": {
                        code: round(prob, 4)
                        for code, prob in all_language_probs
                        if code in self.candidate_languages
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


def choose_language(
    all_language_probs: Sequence[tuple[str, float]],
    *,
    candidates: Sequence[str],
    preferred: str,
    switch_threshold: float,
) -> str | None:
    """Pick a language from Whisper's probabilities, leaning towards `preferred`.

    Only the candidate languages are considered, and their probabilities are
    rescaled to add up to 1. The preferred language wins unless the other
    candidates together hold at least `switch_threshold` of that share, in which
    case the most likely of them wins. Grouping the others matters because
    Whisper splits Malay speech between "ms" and "id".

    When Whisper's top guess is not a candidate at all (say Chinese or Cantonese),
    the candidates are only being compared against each other, so that guess is
    returned as it is.

    Returns None when Whisper gives no weight to any candidate, so the caller can
    fall back to Whisper's own guess.
    """
    if all_language_probs:
        top_language = max(all_language_probs, key=lambda item: item[1])[0]
        if top_language not in candidates:
            return top_language

    candidate_probs = {
        code: prob for code, prob in all_language_probs if code in candidates
    }
    total = sum(candidate_probs.values())
    if total <= 0:
        return None

    others = {code: prob for code, prob in candidate_probs.items() if code != preferred}
    if not others:
        return preferred
    if sum(others.values()) / total >= switch_threshold:
        return max(others, key=others.__getitem__)
    return preferred if preferred in candidates else max(others, key=others.__getitem__)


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
