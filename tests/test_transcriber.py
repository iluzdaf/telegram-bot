from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import wave

import numpy as np

from telegram_bot.transcriber import LocalWhisperTranscriber, read_wav


def _write_wav(path: Path, samples=(0, 16384, -16384, 32767), channels: int = 1) -> None:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(np.array(samples, dtype=np.int16).tobytes())


def test_local_whisper_transcriber_joins_segments(monkeypatch, tmp_path: Path) -> None:
    ffmpeg_commands: list[list[str]] = []

    class FakeWhisperModel:
        def __init__(self, *args, **kwargs) -> None:
            self.args = args
            self.kwargs = kwargs

        def transcribe(self, audio, vad_filter: bool, task: str):
            assert isinstance(audio, np.ndarray)
            assert audio.dtype == np.float32
            assert vad_filter is True
            assert task == "transcribe"
            return [SimpleNamespace(text=" hello "), SimpleNamespace(text="world")], object()

    def fake_run(command: list[str], check: bool) -> None:
        ffmpeg_commands.append(command)
        assert check is True
        assert command[:7] == [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(media_path),
        ]
        _write_wav(Path(command[-1]))

    monkeypatch.setitem(
        __import__("sys").modules,
        "faster_whisper",
        SimpleNamespace(WhisperModel=FakeWhisperModel),
    )
    monkeypatch.setattr("telegram_bot.transcriber.subprocess.run", fake_run)

    media_path = tmp_path / "note.mp4"
    media_path.write_bytes(b"fake")
    transcriber = LocalWhisperTranscriber(
        model_name="small",
        device="cpu",
        compute_type="int8",
        download_root="/tmp/whisper",
    )

    assert transcriber._transcribe_sync(media_path) == "hello world"
    assert len(ffmpeg_commands) == 1


def test_local_whisper_transcriber_passes_configured_language(
    monkeypatch,
    tmp_path: Path,
) -> None:
    seen_kwargs: dict[str, object] = {}

    class FakeWhisperModel:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def transcribe(self, media_path: str, **kwargs):
            seen_kwargs.update(kwargs)
            return [], SimpleNamespace(
                language="zh",
                language_probability=0.95,
                duration=3.0,
            )

    def fake_run(command: list[str], check: bool) -> None:
        _write_wav(Path(command[-1]))

    monkeypatch.setitem(
        __import__("sys").modules,
        "faster_whisper",
        SimpleNamespace(WhisperModel=FakeWhisperModel),
    )
    monkeypatch.setattr("telegram_bot.transcriber.subprocess.run", fake_run)

    media_path = tmp_path / "note.ogg"
    media_path.write_bytes(b"fake")
    transcriber = LocalWhisperTranscriber(
        model_name="large-v3",
        task="transcribe",
        language="zh",
    )

    assert transcriber._transcribe_sync(media_path) == ""
    assert seen_kwargs["vad_filter"] is True
    assert seen_kwargs["task"] == "transcribe"
    assert seen_kwargs["language"] == "zh"


def test_local_whisper_transcriber_forces_chosen_language(
    monkeypatch,
    tmp_path: Path,
) -> None:
    seen: dict[str, object] = {}

    class FakeWhisperModel:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def detect_language(self, audio, vad_filter: bool):
            assert isinstance(audio, np.ndarray)
            assert vad_filter is True
            return "ms", 0.6, [("ms", 0.6), ("en", 0.35), ("id", 0.05)]

        def transcribe(self, audio, **kwargs):
            seen["audio"] = audio
            seen.update(kwargs)
            return [SimpleNamespace(text="hello")], SimpleNamespace(language="en")

    def fake_run(command: list[str], check: bool) -> None:
        _write_wav(Path(command[-1]))

    monkeypatch.setitem(
        __import__("sys").modules,
        "faster_whisper",
        SimpleNamespace(WhisperModel=FakeWhisperModel),
    )
    monkeypatch.setattr("telegram_bot.transcriber.subprocess.run", fake_run)

    media_path = tmp_path / "note.ogg"
    media_path.write_bytes(b"fake")
    transcriber = LocalWhisperTranscriber(fallback_language="en")

    assert transcriber._transcribe_sync(media_path) == "hello"
    assert isinstance(seen["audio"], np.ndarray)
    assert seen["language"] == "en"
    assert seen["vad_filter"] is True


def test_read_wav_scales_16_bit_pcm(tmp_path: Path) -> None:
    wav_path = tmp_path / "audio.wav"
    _write_wav(wav_path)

    audio = read_wav(wav_path)

    assert audio.dtype == np.float32
    assert audio.tolist() == [0.0, 0.5, -0.5, 32767 / 32768]


def test_read_wav_mixes_down_stereo(tmp_path: Path) -> None:
    wav_path = tmp_path / "stereo.wav"
    _write_wav(wav_path, samples=(16384, 0, -16384, -16384), channels=2)

    assert read_wav(wav_path).tolist() == [0.25, -0.5]



def _choose(probs, threshold=0.8):
    from telegram_bot.transcriber import choose_language

    return choose_language(probs, fallback="en", switch_threshold=threshold)


def test_choose_language_keeps_english() -> None:
    assert _choose([("en", 0.6), ("ms", 0.3), ("zh", 0.1)]) == "en"


def test_choose_language_falls_back_to_english_when_malay_is_unsure() -> None:
    assert _choose([("ms", 0.55), ("en", 0.30), ("id", 0.10), ("ja", 0.05)]) == "en"


def test_choose_language_keeps_malay_when_sure_counting_indonesian() -> None:
    # Malay speech split between "ms" and "id" still counts together.
    assert _choose([("ms", 0.50), ("id", 0.42), ("en", 0.05), ("ja", 0.03)]) == "ms"


def test_choose_language_keeps_chinese_when_sure() -> None:
    assert _choose([("zh", 0.92), ("yue", 0.03), ("en", 0.05)]) == "zh"


def test_choose_language_counts_cantonese_with_chinese() -> None:
    assert _choose([("yue", 0.5), ("zh", 0.4), ("en", 0.1)]) == "yue"


def test_choose_language_falls_back_to_english_when_chinese_is_unsure() -> None:
    assert _choose([("zh", 0.45), ("en", 0.40), ("ms", 0.15)]) == "en"


def test_choose_language_treats_every_other_language_the_same() -> None:
    assert _choose([("ja", 0.85), ("en", 0.15)]) == "ja"
    assert _choose([("ja", 0.6), ("en", 0.4)]) == "en"


def test_choose_language_returns_none_without_probabilities() -> None:
    assert _choose([]) is None
