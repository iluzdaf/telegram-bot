from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class TranscriptionJob:
    update_id: int | None
    chat_id: int
    message_id: int
    object_name: str
    media_suffix: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> "TranscriptionJob":
        update_id = payload.get("update_id")
        return cls(
            update_id=int(update_id) if update_id is not None else None,
            chat_id=int(payload["chat_id"]),
            message_id=int(payload["message_id"]),
            object_name=str(payload["object_name"]),
            media_suffix=str(payload["media_suffix"]),
        )
