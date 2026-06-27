# Telegram Bot

Python webhook bot for Google Cloud Run. The first supported feature transcribes Telegram video notes and voice messages with local Whisper via `faster-whisper` and replies with the plain transcript. Other message types are ignored.

## Configuration

Runtime environment variables:

- `TELEGRAM_BOT_TOKEN`: Telegram bot token.
- `WEBHOOK_SECRET`: random secret used in `/webhook/{WEBHOOK_SECRET}`.
- `WHISPER_MODEL_NAME`: defaults to `small`.
- `WHISPER_DEVICE`: defaults to `cpu`.
- `WHISPER_COMPUTE_TYPE`: defaults to `int8`.
- `WHISPER_CACHE_DIR`: defaults to `/tmp/whisper`.
- `TMP_DIR`: defaults to `/tmp/telegram-bot`.
- `LOG_LEVEL`: defaults to `INFO`.
- `ALLOWED_CHAT_IDS`: optional comma-separated Telegram chat IDs. When empty, all chats are allowed.
- `PORT`: defaults to `8080`.

Keep local secrets in `.env`; it is gitignored. Production secrets should be retrieved locally from 1Password and injected into Cloud Run environment variables during deploy.

## Local Development

```bash
UV_CACHE_DIR=.uv-cache uv sync --extra dev
cp .env.example .env
UV_CACHE_DIR=.uv-cache uv run python -m telegram_bot.main
```

The first transcription loads/downloads the Whisper model and can take a while.

To find a private or group chat ID, send this command to the bot:

```text
/chatid
```

Store the allowed chat IDs in 1Password:

- Vault: `Development`
- Item: `Telegram Allowed Chat IDs`
- Field: `allowed_chat_ids`

The deployment script reads that field by default. To override it for one deploy:

```bash
ALLOWED_CHAT_IDS="123456789,-1001234567890" ./scripts/deploy-cloud-run.sh
```

## 1Password Setup

Use the `Development` vault. Do not pass raw token values on the command line when creating items.

Suggested item names:

- `Telegram Bot Token`
- `Telegram Webhook Secret`
- `Telegram Allowed Chat IDs`

Example retrieval for deployment:

```bash
export TELEGRAM_BOT_TOKEN="$(op read 'op://Development/Telegram Bot Token/credential')"
export WEBHOOK_SECRET="$(op read 'op://Development/Telegram Webhook Secret/credential')"
export ALLOWED_CHAT_IDS="$(op read 'op://Development/Telegram Allowed Chat IDs/allowed_chat_ids')"
```

## Cloud Run Deploy

Build and deploy with Google Cloud tooling configured:

```bash
./scripts/deploy-cloud-run.sh
```

The script reads secrets from the 1Password `Development` vault, deploys to Cloud Run, then sets the Telegram webhook. Override defaults with environment variables:

```bash
SERVICE_NAME=my-service REGION=us-central1 ./scripts/deploy-cloud-run.sh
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
