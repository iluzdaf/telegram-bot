FROM python:3.12-slim

# MALLOC_ARENA_MAX: fewer glibc malloc arenas for CTranslate2's worker threads. Measured
# ~470 MiB lower peak and ~125 MiB less memory kept after transcribing.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_CACHE_DIR=/tmp/uv-cache \
    MALLOC_ARENA_MAX=2

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock README.md ./
COPY telegram_bot ./telegram_bot

# Install the exact versions in uv.lock, so a rebuild can't pick up a new release
# of a dependency (as happened with PyAV 19, which broke faster-whisper).
RUN uv export --locked --no-dev --no-emit-project -o /tmp/requirements.txt \
    && uv pip install --system -r /tmp/requirements.txt \
    && uv pip install --system --no-deps .

CMD ["python", "-m", "telegram_bot.main"]
