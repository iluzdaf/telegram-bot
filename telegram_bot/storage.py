from __future__ import annotations

from pathlib import Path
from typing import Protocol


class MediaStore(Protocol):
    def upload(self, source_path: Path, object_name: str) -> None:
        """Store local media under object_name."""

    def download(self, object_name: str, destination_path: Path) -> None:
        """Download stored media to destination_path."""

    def delete(self, object_name: str) -> None:
        """Delete stored media if it exists."""


class GcsMediaStore:
    def __init__(self, bucket_name: str) -> None:
        from google.cloud import storage

        self.bucket = storage.Client().bucket(bucket_name)

    def upload(self, source_path: Path, object_name: str) -> None:
        self.bucket.blob(object_name).upload_from_filename(str(source_path))

    def download(self, object_name: str, destination_path: Path) -> None:
        self.bucket.blob(object_name).download_to_filename(str(destination_path))

    def delete(self, object_name: str) -> None:
        self.bucket.blob(object_name).delete()
