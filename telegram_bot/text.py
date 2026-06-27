from __future__ import annotations

TELEGRAM_MESSAGE_LIMIT = 4096
SAFE_MESSAGE_LIMIT = 4000


def split_telegram_text(text: str, limit: int = SAFE_MESSAGE_LIMIT) -> list[str]:
    stripped = text.strip()
    if not stripped or stripped.strip("[]").lower() == "no speech detected":
        return []

    chunks: list[str] = []
    remaining = stripped
    while len(remaining) > limit:
        split_at = remaining.rfind("\n", 0, limit)
        if split_at <= 0:
            split_at = remaining.rfind(" ", 0, limit)
        if split_at <= 0:
            split_at = limit

        chunk = remaining[:split_at].strip()
        if chunk:
            chunks.append(chunk)
        remaining = remaining[split_at:].strip()

    if remaining:
        chunks.append(remaining)

    return chunks
