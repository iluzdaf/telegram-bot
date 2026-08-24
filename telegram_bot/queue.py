from __future__ import annotations

import json
import logging
from typing import Protocol

from telegram_bot.jobs import TranscriptionJob

logger = logging.getLogger(__name__)


class TranscriptionQueue(Protocol):
    def enqueue(self, job: TranscriptionJob) -> None:
        """Enqueue a transcription job for later processing."""


class CloudTasksTranscriptionQueue:
    def __init__(
        self,
        project: str,
        location: str,
        queue_name: str,
        task_url: str,
        task_secret: str,
        dispatch_deadline_seconds: int = 1800,
    ) -> None:
        from google.api_core.exceptions import AlreadyExists
        from google.cloud import tasks_v2
        from google.protobuf import duration_pb2

        self.already_exists_error = AlreadyExists
        self.client = tasks_v2.CloudTasksClient()
        self.parent = self.client.queue_path(project, location, queue_name)
        self.task_url = task_url
        self.task_secret = task_secret
        self.dispatch_deadline = duration_pb2.Duration(seconds=dispatch_deadline_seconds)

    def enqueue(self, job: TranscriptionJob) -> None:
        body = json.dumps(job.to_dict()).encode("utf-8")
        task: dict[str, object] = {
            "http_request": {
                "http_method": "POST",
                "url": self.task_url,
                "headers": {
                    "Content-Type": "application/json",
                    "X-Task-Secret": self.task_secret,
                },
                "body": body,
            }
        }
        task["dispatch_deadline"] = self.dispatch_deadline
        if job.update_id is not None:
            task["name"] = f"{self.parent}/tasks/telegram-update-{job.update_id}"

        try:
            self.client.create_task(parent=self.parent, task=task)
        except self.already_exists_error:
            logger.info(
                "Skipped duplicate transcription task",
                extra={"telegram_update_id": job.update_id},
            )
