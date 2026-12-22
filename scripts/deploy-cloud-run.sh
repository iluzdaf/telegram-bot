#!/usr/bin/env bash
set -euo pipefail

SERVICE_NAME="${SERVICE_NAME:-telegram-bot}"
REGION="${REGION:-asia-southeast1}"
OP_VAULT="${OP_VAULT:-Development}"
ALLOWED_CHAT_IDS_ITEM="${ALLOWED_CHAT_IDS_ITEM:-Telegram Allowed Chat IDs}"
TELEGRAM_BOT_TOKEN_ITEM="${TELEGRAM_BOT_TOKEN_ITEM:-Telegram Bot Token}"
WEBHOOK_SECRET_ITEM="${WEBHOOK_SECRET_ITEM:-Telegram Webhook Secret}"
CLOUD_TASKS_TASK_SECRET_ITEM="${CLOUD_TASKS_TASK_SECRET_ITEM:-Telegram Cloud Tasks Task Secret}"
TELEGRAM_BOT_TOKEN_SECRET="${TELEGRAM_BOT_TOKEN_SECRET:-telegram-bot-token}"
WEBHOOK_SECRET_SECRET="${WEBHOOK_SECRET_SECRET:-telegram-webhook-secret}"
CLOUD_TASKS_TASK_SECRET_SECRET="${CLOUD_TASKS_TASK_SECRET_SECRET:-telegram-cloud-tasks-task-secret}"

# The model is read from gs://$MODEL_BUCKET/models (see scripts/upload-whisper-model.sh), mounted
# read-only at /models. It defaults to the production bucket, matching the MODEL_BUCKET repository
# variable the GitHub deploy uses. Set MODEL_BUCKET="" to download the model from Hugging Face into
# /tmp at startup instead, which on Cloud Run uses memory.
MODEL_BUCKET="${MODEL_BUCKET-cogent-silicon-274007-whisper-models}"
MODEL_VOLUME_ARGS=()
if [[ -n "${MODEL_BUCKET}" ]]; then
  WHISPER_MODEL_NAME="${WHISPER_MODEL_NAME:-/models/large-v3-turbo}"
  MODEL_VOLUME_ARGS=(
    --execution-environment gen2
    --clear-volumes
    --clear-volume-mounts
    --add-volume "name=models,type=cloud-storage,bucket=${MODEL_BUCKET},readonly=true,mount-options=only-dir=models"
    --add-volume-mount "volume=models,mount-path=/models"
  )
fi
WHISPER_MODEL_NAME="${WHISPER_MODEL_NAME:-large-v3-turbo}"
# With the model on the bucket mount the bot idles at ~2 GiB, so 4Gi is enough. Downloading it into
# the in-memory /tmp instead needs ~1.6 GiB more, so keep 8Gi there.
if [[ -n "${MODEL_BUCKET}" ]]; then
  CLOUD_RUN_MEMORY="${CLOUD_RUN_MEMORY:-4Gi}"
else
  CLOUD_RUN_MEMORY="${CLOUD_RUN_MEMORY:-8Gi}"
fi

ALLOWED_CHAT_IDS="${ALLOWED_CHAT_IDS:-$(op read "op://${OP_VAULT}/${ALLOWED_CHAT_IDS_ITEM}/allowed_chat_ids")}"
ENV_FILE="$(mktemp)"
CURL_CONFIG_FILE="$(mktemp)"
trap 'rm -f "${ENV_FILE}" "${CURL_CONFIG_FILE}"' EXIT
chmod 600 "${ENV_FILE}"
chmod 600 "${CURL_CONFIG_FILE}"

ensure_secret() {
  local secret_name="$1"
  if ! gcloud secrets describe "${secret_name}" >/dev/null 2>&1; then
    gcloud secrets create "${secret_name}" \
      --replication-policy=automatic \
      --labels=app=telegram-bot,env=prod
  fi
}

sync_secret_from_1password() {
  local op_ref="$1"
  local secret_name="$2"
  ensure_secret "${secret_name}"
  op read "${op_ref}" | gcloud secrets versions add "${secret_name}" --data-file=-
}

sync_secret_from_1password "op://${OP_VAULT}/${TELEGRAM_BOT_TOKEN_ITEM}/credential" "${TELEGRAM_BOT_TOKEN_SECRET}"
sync_secret_from_1password "op://${OP_VAULT}/${WEBHOOK_SECRET_ITEM}/credential" "${WEBHOOK_SECRET_SECRET}"
sync_secret_from_1password "op://${OP_VAULT}/${CLOUD_TASKS_TASK_SECRET_ITEM}/password" "${CLOUD_TASKS_TASK_SECRET_SECRET}"

{
  printf 'WHISPER_MODEL_NAME: "%s"\n' "${WHISPER_MODEL_NAME}"
  printf 'WHISPER_DEVICE: "%s"\n' "${WHISPER_DEVICE:-cpu}"
  printf 'WHISPER_COMPUTE_TYPE: "%s"\n' "${WHISPER_COMPUTE_TYPE:-int8}"
  printf 'WHISPER_TASK: "%s"\n' "${WHISPER_TASK:-transcribe}"
  printf 'ALLOWED_CHAT_IDS: "%s"\n' "${ALLOWED_CHAT_IDS}"
  [[ -n "${WHISPER_LANGUAGE:-}" ]] && printf 'WHISPER_LANGUAGE: "%s"\n' "${WHISPER_LANGUAGE}"
  [[ -n "${WHISPER_CANDIDATE_LANGUAGES+set}" ]] && printf 'WHISPER_CANDIDATE_LANGUAGES: "%s"\n' "${WHISPER_CANDIDATE_LANGUAGES}"
  [[ -n "${WHISPER_PREFERRED_LANGUAGE:-}" ]] && printf 'WHISPER_PREFERRED_LANGUAGE: "%s"\n' "${WHISPER_PREFERRED_LANGUAGE}"
  [[ -n "${WHISPER_LANGUAGE_SWITCH_THRESHOLD:-}" ]] && printf 'WHISPER_LANGUAGE_SWITCH_THRESHOLD: "%s"\n' "${WHISPER_LANGUAGE_SWITCH_THRESHOLD}"
  [[ -n "${MEDIA_BUCKET:-}" ]] && printf 'MEDIA_BUCKET: "%s"\n' "${MEDIA_BUCKET}"
  printf 'MEDIA_PREFIX: "%s"\n' "${MEDIA_PREFIX:-telegram-media}"
  [[ -n "${GCP_PROJECT:-}" ]] && printf 'GCP_PROJECT: "%s"\n' "${GCP_PROJECT}"
  [[ -n "${CLOUD_TASKS_LOCATION:-}" ]] && printf 'CLOUD_TASKS_LOCATION: "%s"\n' "${CLOUD_TASKS_LOCATION}"
  [[ -n "${CLOUD_TASKS_QUEUE:-}" ]] && printf 'CLOUD_TASKS_QUEUE: "%s"\n' "${CLOUD_TASKS_QUEUE}"
} > "${ENV_FILE}"

gcloud run deploy "${SERVICE_NAME}" \
  --source . \
  --region "${REGION}" \
  --allow-unauthenticated \
  --memory "${CLOUD_RUN_MEMORY}" \
  --cpu "${CLOUD_RUN_CPU:-4}" \
  --concurrency "${CLOUD_RUN_CONCURRENCY:-1}" \
  --timeout "${CLOUD_RUN_TIMEOUT:-3600}" \
  --no-cpu-throttling \
  --env-vars-file "${ENV_FILE}" \
  ${MODEL_VOLUME_ARGS[@]+"${MODEL_VOLUME_ARGS[@]}"} \
  --set-secrets "TELEGRAM_BOT_TOKEN=${TELEGRAM_BOT_TOKEN_SECRET}:latest,WEBHOOK_SECRET=${WEBHOOK_SECRET_SECRET}:latest,CLOUD_TASKS_TASK_SECRET=${CLOUD_TASKS_TASK_SECRET_SECRET}:latest"

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --region "${REGION}" --format 'value(status.url)')"
printf 'Confirmed Cloud Run URL: %s\n' "${SERVICE_URL}"
if [[ -n "${MEDIA_BUCKET:-}" && -n "${GCP_PROJECT:-}" && -n "${CLOUD_TASKS_LOCATION:-}" && -n "${CLOUD_TASKS_QUEUE:-}" ]]; then
  gcloud run services update "${SERVICE_NAME}" \
    --region "${REGION}" \
    --update-env-vars "CLOUD_TASKS_TASK_URL=${SERVICE_URL}/tasks/transcribe"
fi
TELEGRAM_BOT_TOKEN="$(op read "op://${OP_VAULT}/${TELEGRAM_BOT_TOKEN_ITEM}/credential")"
WEBHOOK_SECRET="$(op read "op://${OP_VAULT}/${WEBHOOK_SECRET_ITEM}/credential")"
{
  printf 'url = "https://api.telegram.org/bot%s/setWebhook"\n' "${TELEGRAM_BOT_TOKEN}"
  printf 'data = "url=%s/webhook/%s"\n' "${SERVICE_URL}" "${WEBHOOK_SECRET}"
} > "${CURL_CONFIG_FILE}"
curl --config "${CURL_CONFIG_FILE}"
