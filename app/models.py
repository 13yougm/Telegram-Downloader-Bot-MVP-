from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DownloadJob:
    job_id: str
    user_id: int
    chat_id: int
    reply_to_message_id: int

    url: str

    # kind: video | audio
    kind: str

    # quality: hd | sd (for video)
    quality: str = "hd"

    # audio_fmt: mp3 | m4a
    audio_fmt: str = "m4a"

    created_at: int = 0