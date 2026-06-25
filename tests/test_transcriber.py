from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from telegram_bot.transcriber import LocalWhisperTranscriber


def test_local_whisper_transcriber_joins_segments(monkeypatch, tmp_path: Path) -> None:
    class FakeWhisperModel:
        def __init__(self, *args, **kwargs) -> None:
            self.args = args
            self.kwargs = kwargs

        def transcribe(self, media_path: str, vad_filter: bool):
            assert media_path.endswith("note.mp4")
            assert vad_filter is True
            return [SimpleNamespace(text=" hello "), SimpleNamespace(text="world")], object()

    monkeypatch.setitem(
        __import__("sys").modules,
        "faster_whisper",
        SimpleNamespace(WhisperModel=FakeWhisperModel),
    )

    media_path = tmp_path / "note.mp4"
    media_path.write_bytes(b"fake")
    transcriber = LocalWhisperTranscriber(
        model_name="small",
        device="cpu",
        compute_type="int8",
        download_root="/tmp/whisper",
    )

    assert transcriber._transcribe_sync(media_path) == "hello world"
