#!/usr/bin/env bash
set -euo pipefail

SERVICE_NAME="${SERVICE_NAME:-telegram-bot}"
REGION="${REGION:-asia-southeast1}"
OP_VAULT="${OP_VAULT:-Development}"
ALLOWED_CHAT_IDS_ITEM="${ALLOWED_CHAT_IDS_ITEM:-Telegram Allowed Chat IDs}"
TELEGRAM_BOT_TOKEN_SECRET="${TELEGRAM_BOT_TOKEN_SECRET:-telegram-bot-token}"
WEBHOOK_SECRET_SECRET="${WEBHOOK_SECRET_SECRET:-telegram-webhook-secret}"

ALLOWED_CHAT_IDS="${ALLOWED_CHAT_IDS:-$(op read "op://${OP_VAULT}/${ALLOWED_CHAT_IDS_ITEM}/allowed_chat_ids")}"
ENV_FILE="$(mktemp)"
CURL_CONFIG_FILE="$(mktemp)"
trap 'rm -f "${ENV_FILE}" "${CURL_CONFIG_FILE}"' EXIT
chmod 600 "${ENV_FILE}"
chmod 600 "${CURL_CONFIG_FILE}"

{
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
  --env-vars-file "${ENV_FILE}" \
  --set-secrets "TELEGRAM_BOT_TOKEN=${TELEGRAM_BOT_TOKEN_SECRET}:latest,WEBHOOK_SECRET=${WEBHOOK_SECRET_SECRET}:latest"

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --region "${REGION}" --format 'value(status.url)')"
printf 'Confirmed Cloud Run URL: %s\n' "${SERVICE_URL}"
TELEGRAM_BOT_TOKEN="$(gcloud secrets versions access latest --secret "${TELEGRAM_BOT_TOKEN_SECRET}")"
WEBHOOK_SECRET="$(gcloud secrets versions access latest --secret "${WEBHOOK_SECRET_SECRET}")"
{
  printf 'url = "https://api.telegram.org/bot%s/setWebhook"\n' "${TELEGRAM_BOT_TOKEN}"
  printf 'data = "url=%s/webhook/%s"\n' "${SERVICE_URL}" "${WEBHOOK_SECRET}"
} > "${CURL_CONFIG_FILE}"
curl --config "${CURL_CONFIG_FILE}"
