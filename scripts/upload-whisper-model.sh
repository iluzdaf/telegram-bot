#!/usr/bin/env bash
# Copies a faster-whisper model from Hugging Face into a Cloud Storage bucket, so Cloud Run can
# mount it read-only instead of downloading it into its in-memory /tmp on every cold start.
#
#   MODEL_BUCKET=my-models-bucket ./scripts/upload-whisper-model.sh
#
# Run it once per model. The deploy script mounts gs://$MODEL_BUCKET/models at /models.
set -euo pipefail

MODEL_BUCKET="${MODEL_BUCKET:?Set MODEL_BUCKET to the Cloud Storage bucket for models}"
REGION="${REGION:-asia-southeast1}"
WHISPER_MODEL="${WHISPER_MODEL:-large-v3-turbo}"
# The Hugging Face repo faster-whisper uses for that model name.
WHISPER_MODEL_REPO="${WHISPER_MODEL_REPO:-mobiuslabsgmbh/faster-whisper-large-v3-turbo}"

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "${WORK_DIR}"' EXIT

# Listing needs only object access, so this also works for a deploy account that can't manage buckets.
if ! gcloud storage ls "gs://${MODEL_BUCKET}" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://${MODEL_BUCKET}" \
    --location "${REGION}" \
    --uniform-bucket-level-access
fi

uv run --no-project --with huggingface-hub python -c "
import sys
from huggingface_hub import snapshot_download
snapshot_download(sys.argv[1], local_dir=sys.argv[2])
" "${WHISPER_MODEL_REPO}" "${WORK_DIR}/${WHISPER_MODEL}"
rm -rf "${WORK_DIR}/${WHISPER_MODEL}/.cache"

gcloud storage rsync --recursive --delete-unmatched-destination-objects \
  "${WORK_DIR}/${WHISPER_MODEL}" "gs://${MODEL_BUCKET}/models/${WHISPER_MODEL}"
printf 'Uploaded %s to gs://%s/models/%s\n' "${WHISPER_MODEL_REPO}" "${MODEL_BUCKET}" "${WHISPER_MODEL}"
