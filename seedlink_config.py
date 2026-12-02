"""Environment configuration helpers for the SeedLink ingestion client."""

from __future__ import annotations

import os

DEFAULT_STREAMS = (("IU", "ANMO", "BHZ"), ("IU", "ADK", "BHZ"))


def configured_streams(value: str | None = None) -> tuple[tuple[str, str, str], ...]:
    """Parse comma-separated NET.STA.CHA streams from SEEDLINK_STREAMS."""
    raw = os.environ.get("SEEDLINK_STREAMS", "") if value is None else value
    if not raw.strip():
        return DEFAULT_STREAMS

    streams: list[tuple[str, str, str]] = []
    for item in raw.split(","):
        parts = tuple(part.strip() for part in item.split("."))
        if len(parts) != 3 or any(not part for part in parts):
            raise ValueError(
                "SEEDLINK_STREAMS entries must use NET.STA.CHA, separated by commas"
            )
        streams.append(parts)
    return tuple(streams)
