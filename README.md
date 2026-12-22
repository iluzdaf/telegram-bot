# Telegram Bot

Python webhook bot for Google Cloud Run. The first supported feature transcribes Telegram video notes and voice messages with local Whisper via `faster-whisper` and replies with the plain transcript. Other message types are ignored.

## Configuration

Runtime environment variables:

- `TELEGRAM_BOT_TOKEN`: Telegram bot token.
- `WEBHOOK_SECRET`: random secret used in `/webhook/{WEBHOOK_SECRET}`.
- `WHISPER_MODEL_NAME`: defaults to `large-v3-turbo` in deploys (`/models/large-v3-turbo` with `MODEL_BUCKET`) and `small` in code. A model name downloads from Hugging Face; a directory path loads that converted model directly.
- `WHISPER_DEVICE`: defaults to `cpu`.
- `WHISPER_COMPUTE_TYPE`: defaults to `int8`.
- `WHISPER_CACHE_DIR`: defaults to `/tmp/whisper`.
- `WHISPER_TASK`: defaults to `transcribe`.
- `WHISPER_LANGUAGE`: optional language code. Leave empty for multilingual auto-detection.
- `WHISPER_FALLBACK_LANGUAGE`: defaults to `en`. When `WHISPER_LANGUAGE` is empty, the bot runs Whisper's language check itself and uses Whisper's top language only if Whisper is sure of it; otherwise it transcribes in this language. Set it empty to always use Whisper's own guess.
- `WHISPER_LANGUAGE_SWITCH_THRESHOLD`: defaults to `0.8`. How sure Whisper must be of a language other than the fallback before the bot uses it: its probability, counting close relatives together (Malay with Indonesian, Chinese with Cantonese, since Whisper splits the same speech between them). Malaysian-accented English is often guessed as Malay or Chinese with middling confidence; this keeps it in English. Raise it if English still comes out in another language, lower it if real Malay or Chinese notes come out as English.
- `TMP_DIR`: defaults to `/tmp/telegram-bot`.
- `LOG_LEVEL`: defaults to `INFO`.
- `ALLOWED_CHAT_IDS`: optional comma-separated Telegram chat IDs. When empty, all chats are allowed.
- `PORT`: defaults to `8080`.
- `MEDIA_BUCKET`: optional GCS bucket for durable queued media.
- `MEDIA_PREFIX`: defaults to `telegram-media`.
- `GCP_PROJECT`: required when durable queueing is enabled. Falls back to `GOOGLE_CLOUD_PROJECT`.
- `CLOUD_TASKS_LOCATION`: required when durable queueing is enabled.
- `CLOUD_TASKS_QUEUE`: required when durable queueing is enabled.
- `CLOUD_TASKS_TASK_SECRET`: required when durable queueing is enabled. The deploy script attaches it from Google Secret Manager.
- `CLOUD_TASKS_TASK_URL`: task callback URL. The deploy script sets this to `/tasks/transcribe` after it knows the Cloud Run URL.

Keep local secrets in `.env`; it is gitignored. Production secrets use 1Password as the source of truth and are synced into Google Secret Manager by the deploy script before being attached to Cloud Run.

## Local Development

```bash
UV_CACHE_DIR=.uv-cache uv sync --extra dev
cp .env.example .env
UV_CACHE_DIR=.uv-cache uv run python -m telegram_bot.main
```

The first transcription loads/downloads the Whisper model and can take a while.
Leave `WHISPER_LANGUAGE` empty for multilingual use; the bot logs Whisper's
detected language, language probability, audio duration, model name, and elapsed
transcription time for accuracy comparisons. With the fallback language set, it also
logs Whisper's raw guess (`whisper_raw_detected_language`), its five most likely
languages (`whisper_top_language_probs`) and the language it chose
(`whisper_chosen_language`), which is what to look at when tuning the threshold.

Logs are written as one JSON object per line, so Cloud Logging shows these fields
under `jsonPayload` and you can filter on them, for example
`jsonPayload.whisper_chosen_language="ms"`.

To find a private or group chat ID, send this command to the bot:

```text
/chatid
```

Store the allowed chat IDs in 1Password:

- Vault: `Development`
- Item: `Telegram Allowed Chat IDs`
- Field: `allowed_chat_ids`

## Secret Setup

Use the `Development` 1Password vault as the source of truth for deploy secrets. Do not pass raw token values on the command line when creating items.

Expected item names and fields:

- `Telegram Bot Token`: `credential`
- `Telegram Webhook Secret`: `credential`
- `Telegram Cloud Tasks Task Secret`: `password`
- `Telegram Allowed Chat IDs`: `allowed_chat_ids`

During deploy, the script creates missing Google Secret Manager resources and
adds fresh versions for the Telegram bot token, webhook secret, and Cloud Tasks
task secret. Cloud Run consumes those values from Secret Manager.

## Cloud Run Deploy

Build and deploy with Google Cloud tooling configured:

```bash
./scripts/deploy-cloud-run.sh
```

The script reads deploy config and secrets from the 1Password `Development` vault, syncs runtime secrets into Google Secret Manager, deploys to Cloud Run, then sets the Telegram webhook. Deploy defaults favor transcription accuracy with `WHISPER_MODEL_NAME=large-v3-turbo`, `4Gi` memory with the model bucket mounted (`8Gi` with `MODEL_BUCKET=""`, since the model then sits in memory-backed `/tmp`), `4` CPU, concurrency `1`, and a `3600` second Cloud Run timeout. Override defaults with environment variables:

```bash
SERVICE_NAME=my-service REGION=us-central1 ./scripts/deploy-cloud-run.sh
```

Pushes to `main` that change the bot's code or dependencies also redeploy it from
GitHub Actions (`.github/workflows/deploy.yml`), after the tests pass. That
deploy only changes the code: the service keeps its env vars, secrets and
resources, so use the script above to change those or to rotate a secret. It
needs a `GCP_SA_KEY` repository secret holding a service account key JSON for
the project.

### Whisper model from Cloud Storage

By default the bot downloads the Whisper model from Hugging Face into
`WHISPER_CACHE_DIR` (`/tmp/whisper`) at startup. On Cloud Run, files in `/tmp`
live in memory, so the 1.6 GB `large-v3-turbo` model uses 1.6 GB of the
instance's memory, and every cold start depends on Hugging Face being up.

To read the model from your own bucket instead, do this one-time setup, then let
the deploy workflow handle the rest:

```bash
BUCKET=cogent-silicon-274007-whisper-models
gcloud storage buckets create "gs://$BUCKET" --location asia-southeast1 --uniform-bucket-level-access
# The GitHub deploy account uploads the model.
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" \
  --member serviceAccount:github-deploy@cogent-silicon-274007.iam.gserviceaccount.com \
  --role roles/storage.objectAdmin
# The bot's runtime account reads it. Find it with:
#   gcloud run services describe telegram-bot --region asia-southeast1 --format 'value(spec.template.spec.serviceAccountName)'
# (empty means the default PROJECT_NUMBER-compute@developer.gserviceaccount.com).
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" \
  --member serviceAccount:RUNTIME_SERVICE_ACCOUNT \
  --role roles/storage.objectViewer
# Tell the deploy workflow which bucket to use.
gh variable set MODEL_BUCKET --repo iluzdaf/telegram-bot --body "$BUCKET"
```

From then on, every deploy from `main` (or a manual run of the Deploy workflow)
uploads the model to `gs://$MODEL_BUCKET/models/large-v3-turbo` if it isn't there
yet, mounts `gs://$MODEL_BUCKET/models` read-only at `/models` (Cloud Storage
FUSE, second generation execution environment), and sets
`WHISPER_MODEL_NAME=/models/large-v3-turbo`. Without the `MODEL_BUCKET`
variable, deploys work as before.

With the model on the mount the bot idles at about 2 GiB (24–25% of 8 GiB in
production), so 4 GiB is enough. Deploys from `main` keep the service's memory
setting; `scripts/deploy-cloud-run.sh` sets it, to `4Gi` with the mount and `8Gi`
without.

`scripts/deploy-cloud-run.sh` does the same mount, using
`cogent-silicon-274007-whisper-models` unless `MODEL_BUCKET` says otherwise
(`MODEL_BUCKET=""` turns the mount off), and `scripts/upload-whisper-model.sh` uploads the model by hand.

### Durable queueing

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

The default Secret Manager resources are `telegram-bot-token`,
`telegram-webhook-secret`, and `telegram-cloud-tasks-task-secret`. Override them
for one deploy if needed:

```bash
TELEGRAM_BOT_TOKEN_SECRET=my-bot-token-secret \
WEBHOOK_SECRET_SECRET=my-webhook-secret \
CLOUD_TASKS_TASK_SECRET_SECRET=my-task-secret \
./scripts/deploy-cloud-run.sh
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

GitHub Actions (`.github/workflows/ci.yml`) runs the same tests with `uv` on every
pull request and push to `main`, and checks that the Docker image builds and
imports cleanly. It needs no secrets and deploys nothing.
