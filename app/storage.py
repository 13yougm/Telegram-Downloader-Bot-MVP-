from __future__ import annotations

from dataclasses import dataclass

from redis.asyncio import Redis

from .utils import now_ts


@dataclass
class UserPrefs:
    # auto_mode: auto | ask | audio | video
    auto_mode: str = "ask"
    default_video_quality: str = "hd"
    default_audio_fmt: str = "m4a"


class RedisStorage:
    def __init__(self, redis: Redis):
        self.redis = redis

    def _prefs_key(self, user_id: int) -> str:
        return f"prefs:{user_id}"

    def _rate_key(self, user_id: int, window_start: int) -> str:
        return f"rate:{user_id}:{window_start}"

    def _user_jobs_key(self, user_id: int) -> str:
        return f"userjobs:{user_id}"

    async def get_prefs(self, user_id: int) -> UserPrefs:
        data = await self.redis.hgetall(self._prefs_key(user_id))
        if not data:
            return UserPrefs()
        # redis returns bytes
        decoded = {k.decode(): v.decode() for k, v in data.items()}
        return UserPrefs(
            auto_mode=decoded.get("auto_mode", "ask"),
            default_video_quality=decoded.get("default_video_quality", "hd"),
            default_audio_fmt=decoded.get("default_audio_fmt", "m4a"),
        )

    async def set_prefs(self, user_id: int, prefs: UserPrefs) -> None:
        await self.redis.hset(
            self._prefs_key(user_id),
            mapping={
                "auto_mode": prefs.auto_mode,
                "default_video_quality": prefs.default_video_quality,
                "default_audio_fmt": prefs.default_audio_fmt,
            },
        )

    async def touch_rate_limit(self, user_id: int, max_per_hour: int) -> tuple[bool, int]:
        """Returns (allowed, remaining).

        Implements a fixed window per hour (simple, stable).
        """
        now = now_ts()
        window_start = now - (now % 3600)
        key = self._rate_key(user_id, window_start)
        current = await self.redis.incr(key)
        if current == 1:
            await self.redis.expire(key, 3700)
        allowed = current <= max_per_hour
        remaining = max(0, max_per_hour - current)
        return allowed, remaining

    async def add_user_job(self, user_id: int, job_id: str) -> None:
        key = self._user_jobs_key(user_id)
        await self.redis.sadd(key, job_id)
        await self.redis.expire(key, 24 * 3600)

    async def remove_user_job(self, user_id: int, job_id: str) -> None:
        await self.redis.srem(self._user_jobs_key(user_id), job_id)