# Telegram Bot

Python webhook bot for Google Cloud Run. The first supported feature transcribes Telegram video notes and voice messages with local Whisper via `faster-whisper` and replies with the plain transcript. Other message types are ignored.

## Configuration

Runtime environment variables:

- `TELEGRAM_BOT_TOKEN`: Telegram bot token.
- `WEBHOOK_SECRET`: random secret used in `/webhook/{WEBHOOK_SECRET}`.
- `WHISPER_MODEL_NAME`: defaults to `large-v3` in deploys and `small` in code.
- `WHISPER_DEVICE`: defaults to `cpu`.
- `WHISPER_COMPUTE_TYPE`: defaults to `int8`.
- `WHISPER_CACHE_DIR`: defaults to `/tmp/whisper`.
- `WHISPER_TASK`: defaults to `transcribe`.
- `WHISPER_LANGUAGE`: optional language code. Leave empty for multilingual auto-detection.
- `TMP_DIR`: defaults to `/tmp/telegram-bot`.
- `LOG_LEVEL`: defaults to `INFO`.
- `ALLOWED_CHAT_IDS`: optional comma-separated Telegram chat IDs. When empty, all chats are allowed.
- `PORT`: defaults to `8080`.
- `MEDIA_BUCKET`: optional GCS bucket for durable queued media.
- `MEDIA_PREFIX`: defaults to `telegram-media`.
- `GCP_PROJECT`: required when durable queueing is enabled. Falls back to `GOOGLE_CLOUD_PROJECT`.
- `CLOUD_TASKS_LOCATION`: required when durable queueing is enabled.
- `CLOUD_TASKS_QUEUE`: required when durable queueing is enabled.
- `CLOUD_TASKS_TASK_SECRET`: required when durable queueing is enabled.
- `CLOUD_TASKS_TASK_URL`: task callback URL. The deploy script sets this to `/tasks/transcribe` after it knows the Cloud Run URL.

Keep local secrets in `.env`; it is gitignored. Production bot/webhook secrets are stored in Google Secret Manager and attached to Cloud Run during deploy.

## Local Development

```bash
UV_CACHE_DIR=.uv-cache uv sync --extra dev
cp .env.example .env
UV_CACHE_DIR=.uv-cache uv run python -m telegram_bot.main
```

The first transcription loads/downloads the Whisper model and can take a while.
Leave `WHISPER_LANGUAGE` empty for multilingual use; the bot logs Whisper's
detected language, language probability, audio duration, model name, and elapsed
transcription time for accuracy comparisons.

To find a private or group chat ID, send this command to the bot:

```text
/chatid
```

Store the allowed chat IDs in 1Password:

- Vault: `Development`
- Item: `Telegram Allowed Chat IDs`
- Field: `allowed_chat_ids`

## Secret Setup

Use the `Development` 1Password vault as the source for initial secret values. Do not pass raw token values on the command line when creating items.

Suggested item names:

- `Telegram Bot Token`
- `Telegram Webhook Secret`
- `Telegram Allowed Chat IDs`

Create the Google Secret Manager resources once:

```bash
gcloud secrets create telegram-bot-token --replication-policy=automatic --labels=app=telegram-bot,env=prod,purpose=bot-token
gcloud secrets create telegram-webhook-secret --replication-policy=automatic --labels=app=telegram-bot,env=prod,purpose=webhook-auth
```

Add or rotate secret versions only when the values change:

```bash
op read 'op://Development/Telegram Bot Token/credential' \
  | gcloud secrets versions add telegram-bot-token --data-file=-

op read 'op://Development/Telegram Webhook Secret/credential' \
  | gcloud secrets versions add telegram-webhook-secret --data-file=-
```

Allowed chat IDs are read from 1Password during deploy.

## Cloud Run Deploy

Build and deploy with Google Cloud tooling configured:

```bash
./scripts/deploy-cloud-run.sh
```

The script reads non-secret deploy config from the 1Password `Development` vault, attaches bot/webhook secrets from Google Secret Manager, deploys to Cloud Run, then sets the Telegram webhook. Deploy defaults favor transcription accuracy with `WHISPER_MODEL_NAME=large-v3`, `8Gi` memory, `4` CPU, concurrency `1`, and a `3600` second Cloud Run timeout. Override defaults with environment variables:

```bash
SERVICE_NAME=my-service REGION=us-central1 ./scripts/deploy-cloud-run.sh
```

To enable durable queueing, create a GCS bucket and Cloud Tasks queue, then pass
the queue settings at deploy time:

```bash
MEDIA_BUCKET=my-transcription-media \
GCP_PROJECT=my-project \
CLOUD_TASKS_LOCATION=asia-southeast1 \
CLOUD_TASKS_QUEUE=telegram-transcriptions \
./scripts/deploy-cloud-run.sh
```

With durable queueing enabled, the webhook downloads Telegram media promptly,
stores it in GCS, enqueues a Cloud Tasks job, and returns quickly. The task worker
then downloads the media, transcribes it with Whisper, replies to the original
Telegram message, and deletes the stored media after a successful reply.
The deploy script reads `CLOUD_TASKS_TASK_SECRET` from the `Telegram Cloud Tasks
Task Secret` 1Password item in the `Development` vault by default. Override
`CLOUD_TASKS_TASK_SECRET_ITEM`, `OP_VAULT`, or `CLOUD_TASKS_TASK_SECRET` if needed.

The default Secret Manager resources are `telegram-bot-token` and `telegram-webhook-secret`. Override them for one deploy if needed:

```bash
TELEGRAM_BOT_TOKEN_SECRET=my-bot-token-secret WEBHOOK_SECRET_SECRET=my-webhook-secret ./scripts/deploy-cloud-run.sh
```

## Tests

Run tests in Docker when you want the closest match to the Cloud Run Linux runtime:

```bash
docker build -t telegram-bot:test .
docker run --rm -v "$PWD:/src" -w /src telegram-bot:test sh -lc 'uv pip install --system -e ".[dev]" && pytest -q'
```

Local tests are also supported:

```bash
UV_CACHE_DIR=.uv-cache uv sync --extra dev
UV_CACHE_DIR=.uv-cache uv run pytest
```
