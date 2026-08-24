from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from telegram_bot.features.video_transcription import VideoTranscriptionFeature
from telegram_bot.jobs import TranscriptionJob
from telegram_bot.text import split_telegram_text


class FakeTranscriber:
    def __init__(self, transcript: str = "hello world", fail: bool = False) -> None:
        self.transcript = transcript
        self.fail = fail
        self.paths: list[Path] = []

    async def transcribe(self, media_path: Path) -> str:
        self.paths.append(media_path)
        if self.fail:
            raise RuntimeError("transcription failed")
        return self.transcript


class FakeTelegramFile:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    async def download_to_drive(self, custom_path: Path) -> None:
        if self.fail:
            raise RuntimeError("download failed")
        custom_path.write_bytes(b"fake-video")


class FakeBot:
    def __init__(self, telegram_file: FakeTelegramFile) -> None:
        self.telegram_file = telegram_file

    async def get_file(self, file_id: str) -> FakeTelegramFile:
        assert file_id == "file-123"
        return self.telegram_file


class FakeMediaStore:
    def __init__(self) -> None:
        self.uploads: list[tuple[Path, str]] = []
        self.deleted: list[str] = []

    def upload(self, source_path: Path, object_name: str) -> None:
        self.uploads.append((source_path, object_name))

    def download(self, object_name: str, destination_path: Path) -> None:
        raise NotImplementedError

    def delete(self, object_name: str) -> None:
        self.deleted.append(object_name)


class FakeQueue:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.jobs: list[TranscriptionJob] = []

    def enqueue(self, job: TranscriptionJob) -> None:
        if self.fail:
            raise RuntimeError("enqueue failed")
        self.jobs.append(job)


class FakeMessage:
    def __init__(
        self,
        video_note: object | None = None,
        voice: object | None = None,
    ) -> None:
        self.video_note = video_note
        self.voice = voice
        self.message_id = 456
        self.replies: list[str] = []
        self.reply_kwargs: list[dict[str, object]] = []

    async def reply_text(self, text: str, **kwargs: object) -> None:
        self.replies.append(text)
        self.reply_kwargs.append(kwargs)


@pytest.mark.asyncio
async def test_transcribes_video_note(tmp_path: Path) -> None:
    message = FakeMessage(video_note=SimpleNamespace(file_id="file-123"))
    update = SimpleNamespace(
        effective_message=message,
        effective_chat=SimpleNamespace(id=123),
    )
    context = SimpleNamespace(bot=FakeBot(FakeTelegramFile()))
    transcriber = FakeTranscriber("a useful transcript")

    await VideoTranscriptionFeature(transcriber, tmp_path, frozenset()).handle_update(
        update, context
    )

    assert message.replies == ["a useful transcript"]
    assert message.reply_kwargs == [
        {
            "reply_to_message_id": 456,
            "allow_sending_without_reply": True,
        }
    ]
    assert len(transcriber.paths) == 1
    assert transcriber.paths[0].suffix == ".mp4"
    assert not transcriber.paths[0].exists()


@pytest.mark.asyncio
async def test_transcribes_voice_message(tmp_path: Path) -> None:
    message = FakeMessage(voice=SimpleNamespace(file_id="file-123"))
    update = SimpleNamespace(
        effective_message=message,
        effective_chat=SimpleNamespace(id=123),
    )
    context = SimpleNamespace(bot=FakeBot(FakeTelegramFile()))
    transcriber = FakeTranscriber("voice transcript")

    await VideoTranscriptionFeature(transcriber, tmp_path, frozenset()).handle_update(
        update, context
    )

    assert message.replies == ["voice transcript"]
    assert message.reply_kwargs == [
        {
            "reply_to_message_id": 456,
            "allow_sending_without_reply": True,
        }
    ]
    assert len(transcriber.paths) == 1
    assert transcriber.paths[0].suffix == ".ogg"
    assert not transcriber.paths[0].exists()


@pytest.mark.asyncio
async def test_queues_video_note_when_queue_is_configured(tmp_path: Path) -> None:
    message = FakeMessage(video_note=SimpleNamespace(file_id="file-123"))
    update = SimpleNamespace(
        update_id=42,
        effective_message=message,
        effective_chat=SimpleNamespace(id=123),
    )
    context = SimpleNamespace(bot=FakeBot(FakeTelegramFile()))
    transcriber = FakeTranscriber("should not run")
    media_store = FakeMediaStore()
    queue = FakeQueue()

    await VideoTranscriptionFeature(
        transcriber,
        tmp_path,
        frozenset(),
        media_store,
        queue,
        "queued-media",
    ).handle_update(update, context)

    assert message.replies == []
    assert transcriber.paths == []
    assert len(media_store.uploads) == 1
    uploaded_path, object_name = media_store.uploads[0]
    assert uploaded_path.suffix == ".mp4"
    assert not uploaded_path.exists()
    assert object_name.startswith("queued-media/42-456-")
    assert object_name.endswith(".mp4")
    assert queue.jobs == [
        TranscriptionJob(
            update_id=42,
            chat_id=123,
            message_id=456,
            object_name=object_name,
            media_suffix=".mp4",
        )
    ]


@pytest.mark.asyncio
async def test_deletes_uploaded_media_when_enqueue_fails(tmp_path: Path) -> None:
    message = FakeMessage(voice=SimpleNamespace(file_id="file-123"))
    update = SimpleNamespace(
        update_id=43,
        effective_message=message,
        effective_chat=SimpleNamespace(id=123),
    )
    context = SimpleNamespace(bot=FakeBot(FakeTelegramFile()))
    media_store = FakeMediaStore()

    await VideoTranscriptionFeature(
        FakeTranscriber("should not run"),
        tmp_path,
        frozenset(),
        media_store,
        FakeQueue(fail=True),
    ).handle_update(update, context)

    assert message.replies == ["Sorry, I couldn't transcribe that message."]
    assert media_store.deleted == [media_store.uploads[0][1]]


@pytest.mark.asyncio
async def test_ignores_empty_transcript(tmp_path: Path) -> None:
    message = FakeMessage(voice=SimpleNamespace(file_id="file-123"))
    update = SimpleNamespace(
        effective_message=message,
        effective_chat=SimpleNamespace(id=123),
    )
    context = SimpleNamespace(bot=FakeBot(FakeTelegramFile()))
    transcriber = FakeTranscriber("  \n ")

    await VideoTranscriptionFeature(transcriber, tmp_path, frozenset()).handle_update(
        update, context
    )

    assert message.replies == []
    assert len(transcriber.paths) == 1
    assert not transcriber.paths[0].exists()


@pytest.mark.asyncio
async def test_ignores_non_video_note_messages(tmp_path: Path) -> None:
    message = FakeMessage()
    update = SimpleNamespace(
        effective_message=message,
        effective_chat=SimpleNamespace(id=123),
    )
    context = SimpleNamespace(bot=FakeBot(FakeTelegramFile()))

    await VideoTranscriptionFeature(
        FakeTranscriber(),
        tmp_path,
        frozenset(),
    ).handle_update(update, context)

    assert message.replies == []


@pytest.mark.asyncio
async def test_ignores_video_note_from_unallowed_chat(tmp_path: Path) -> None:
    message = FakeMessage(video_note=SimpleNamespace(file_id="file-123"))
    update = SimpleNamespace(
        effective_message=message,
        effective_chat=SimpleNamespace(id=999),
    )
    context = SimpleNamespace(bot=FakeBot(FakeTelegramFile()))
    transcriber = FakeTranscriber("a useful transcript")

    await VideoTranscriptionFeature(
        transcriber,
        tmp_path,
        frozenset({123}),
    ).handle_update(update, context)

    assert message.replies == []
    assert transcriber.paths == []


@pytest.mark.asyncio
async def test_replies_on_download_failure(tmp_path: Path) -> None:
    message = FakeMessage(video_note=SimpleNamespace(file_id="file-123"))
    update = SimpleNamespace(
        effective_message=message,
        effective_chat=SimpleNamespace(id=123),
    )
    context = SimpleNamespace(bot=FakeBot(FakeTelegramFile(fail=True)))

    await VideoTranscriptionFeature(
        FakeTranscriber(),
        tmp_path,
        frozenset({123}),
    ).handle_update(update, context)

    assert message.replies == ["Sorry, I couldn't transcribe that message."]


@pytest.mark.asyncio
async def test_replies_on_transcription_failure(tmp_path: Path) -> None:
    message = FakeMessage(video_note=SimpleNamespace(file_id="file-123"))
    update = SimpleNamespace(
        effective_message=message,
        effective_chat=SimpleNamespace(id=123),
    )
    context = SimpleNamespace(bot=FakeBot(FakeTelegramFile()))

    await VideoTranscriptionFeature(
        FakeTranscriber(fail=True),
        tmp_path,
        frozenset({123}),
    ).handle_update(update, context)

    assert message.replies == ["Sorry, I couldn't transcribe that message."]


def test_split_telegram_text_chunks_long_transcripts() -> None:
    text = "alpha " * 900

    chunks = split_telegram_text(text, limit=100)

    assert len(chunks) > 1
    assert all(len(chunk) <= 100 for chunk in chunks)
    assert " ".join(chunks).replace("  ", " ") == text.strip()


def test_split_telegram_text_ignores_empty_text() -> None:
    assert split_telegram_text(" \n ") == []


def test_split_telegram_text_ignores_no_speech_marker() -> None:
    assert split_telegram_text("[No speech detected]") == []
