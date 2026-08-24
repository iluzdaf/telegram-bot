from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from telegram_bot.transcriber import LocalWhisperTranscriber


def test_local_whisper_transcriber_joins_segments(monkeypatch, tmp_path: Path) -> None:
    ffmpeg_commands: list[list[str]] = []

    class FakeWhisperModel:
        def __init__(self, *args, **kwargs) -> None:
            self.args = args
            self.kwargs = kwargs

        def transcribe(self, media_path: str, vad_filter: bool, task: str):
            assert media_path.endswith(".wav")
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
        Path(command[-1]).write_bytes(b"fake-wav")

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
        Path(command[-1]).write_bytes(b"fake-wav")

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
