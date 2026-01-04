from __future__ import annotations

import uuid

from redis.asyncio import Redis

from .models import DownloadJob
from .utils import now_ts


class JobStore:
    def __init__(self, redis: Redis):
        self.redis = redis

    def new_id(self) -> str:
        return uuid.uuid4().hex

    def _job_key(self, job_id: str) -> str:
        return f"job:{job_id}"

    async def put(self, job: DownloadJob, status: str) -> None:
        key = self._job_key(job.job_id)
        await self.redis.hset(
            key,
            mapping={
                "job_id": job.job_id,
                "user_id": str(job.user_id),
                "chat_id": str(job.chat_id),
                "reply_to_message_id": str(job.reply_to_message_id),
                "url": job.url,
                "kind": job.kind,
                "quality": job.quality,
                "audio_fmt": job.audio_fmt,
                "created_at": str(job.created_at),
                "status": status,
                "updated_at": str(now_ts()),
            },
        )
        await self.redis.expire(key, 24 * 3600)

    async def set_status(self, job_id: str, status: str, *, error: str | None = None) -> None:
        key = self._job_key(job_id)
        mapping = {"status": status, "updated_at": str(now_ts())}
        if error:
            mapping["error"] = error
        await self.redis.hset(key, mapping=mapping)

    async def get(self, job_id: str) -> dict[str, str]:
        key = self._job_key(job_id)
        data = await self.redis.hgetall(key)
        return {k.decode(): v.decode() for k, v in data.items()}


class PendingStore:
    def __init__(self, redis: Redis):
        self.redis = redis

    def _key(self, pending_id: str) -> str:
        return f"pending:{pending_id}"

    async def put(self, pending_id: str, url: str, *, ttl_sec: int = 900) -> None:
        await self.redis.set(self._key(pending_id), url, ex=ttl_sec)

    async def pop(self, pending_id: str) -> str | None:
        key = self._key(pending_id)
        pipe = self.redis.pipeline()
        pipe.get(key)
        pipe.delete(key)
        res = await pipe.execute()
        val = res[0]
        return val.decode() if val else None