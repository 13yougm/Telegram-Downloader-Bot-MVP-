from __future__ import annotations

from redis.asyncio import Redis

from .models import DownloadJob
from .utils import dumps


class RedisQueue:
    """Redis queue based on lists.

    - enqueue: LPUSH
    - dequeue: BRPOP

    Two queues: priority + normal.
    """

    def __init__(self, redis: Redis, *, normal_key: str = "dlq:normal", priority_key: str = "dlq:priority"):
        self.redis = redis
        self.normal_key = normal_key
        self.priority_key = priority_key

    def key_for(self, priority: bool) -> str:
        return self.priority_key if priority else self.normal_key

    async def enqueue(self, job: DownloadJob, *, priority: bool) -> int:
        key = self.key_for(priority)
        await self.redis.lpush(key, dumps(job))
        return await self.redis.llen(key)

    async def dequeue(self, timeout: int = 5) -> tuple[bool, str] | None:
        # First key has higher priority
        res = await self.redis.brpop([self.priority_key, self.normal_key], timeout=timeout)
        if not res:
            return None
        key, payload = res
        from_priority = key.decode() == self.priority_key
        return from_priority, payload.decode()

    async def length(self) -> tuple[int, int]:
        p = await self.redis.llen(self.priority_key)
        n = await self.redis.llen(self.normal_key)
        return p, n