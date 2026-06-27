#!/usr/bin/env bash
set -euo pipefail

SERVICE_NAME="${SERVICE_NAME:-telegram-bot}"
REGION="${REGION:-asia-southeast1}"
OP_VAULT="${OP_VAULT:-Development}"
TOKEN_ITEM="${TOKEN_ITEM:-Telegram Bot Token}"
WEBHOOK_SECRET_ITEM="${WEBHOOK_SECRET_ITEM:-Telegram Webhook Secret}"
ALLOWED_CHAT_IDS_ITEM="${ALLOWED_CHAT_IDS_ITEM:-Telegram Allowed Chat IDs}"

TELEGRAM_BOT_TOKEN="$(op read "op://${OP_VAULT}/${TOKEN_ITEM}/credential")"
WEBHOOK_SECRET="$(op read "op://${OP_VAULT}/${WEBHOOK_SECRET_ITEM}/credential")"
ALLOWED_CHAT_IDS="${ALLOWED_CHAT_IDS:-$(op read "op://${OP_VAULT}/${ALLOWED_CHAT_IDS_ITEM}/allowed_chat_ids")}"
ENV_FILE="$(mktemp)"
trap 'rm -f "${ENV_FILE}"' EXIT
chmod 600 "${ENV_FILE}"

{
  printf 'TELEGRAM_BOT_TOKEN: "%s"\n' "${TELEGRAM_BOT_TOKEN}"
  printf 'WEBHOOK_SECRET: "%s"\n' "${WEBHOOK_SECRET}"
  printf 'WHISPER_MODEL_NAME: "small"\n'
  printf 'WHISPER_DEVICE: "cpu"\n'
  printf 'WHISPER_COMPUTE_TYPE: "int8"\n'
  printf 'ALLOWED_CHAT_IDS: "%s"\n' "${ALLOWED_CHAT_IDS}"
} > "${ENV_FILE}"

gcloud run deploy "${SERVICE_NAME}" \
  --source . \
  --region "${REGION}" \
  --allow-unauthenticated \
  --memory 2Gi \
  --cpu 1 \
  --no-cpu-throttling \
  --env-vars-file "${ENV_FILE}"

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --region "${REGION}" --format 'value(status.url)')"
printf 'Confirmed Cloud Run URL: %s\n' "${SERVICE_URL}"
curl "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/setWebhook" \
  -d "url=${SERVICE_URL}/webhook/${WEBHOOK_SECRET}"
