from __future__ import annotations

import asyncio
import logging
import os
import shutil

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.types import FSInputFile
from redis.asyncio import Redis

from .cobalt import CobaltError, cobalt_download
from .config import settings
from .jobs import JobStore
from .models import DownloadJob
from .queue import RedisQueue
from .security import detect_platform
from .storage import RedisStorage
from .utils import ensure_dir, loads, setup_logging
from .yt import ytdlp_download


log = logging.getLogger(__name__)


def _job_workdir(base: str, job_id: str) -> str:
    return os.path.join(base, "jobs", job_id)


async def _run_ytdlp(job: DownloadJob, workdir: str) -> str:
    # yt-dlp is sync; run in a thread
    result = await asyncio.to_thread(
        ytdlp_download,
        url=job.url,
        workdir=workdir,
        kind=job.kind,
        quality=job.quality,
        audio_fmt=job.audio_fmt,
        max_filesize_bytes=settings.max_file_bytes,
    )
    return result.filepath


def _cobalt_allowed(platform: str) -> bool:
    # cobalt.tools is particularly useful on these.
    # Keep allowlist conservative to avoid surprising behavior on random sites.
    return platform in {"tiktok", "douyin", "kuaishou", "instagram"} 


async def _run_download(job: DownloadJob, workdir: str) -> str:
    platform = detect_platform(job.url)

    # First try yt-dlp (broad support).
    try:
        return await _run_ytdlp(job, workdir)
    except Exception as e:
        log.warning("yt-dlp failed for %s (%s): %s", job.job_id, platform, e)

    # Optional cobalt fallback
    if not settings.cobalt_enabled:
        raise
    if not _cobalt_allowed(platform):
        raise

    res = await cobalt_download(
        api_url=settings.cobalt_api_url,
        api_key=settings.cobalt_api_key,
        url=job.url,
        outdir=workdir,
        filename_prefix=f"{job.job_id[:8]}_{job.kind}",
        kind=job.kind,
        quality=job.quality,
        audio_fmt=job.audio_fmt,
        max_bytes=settings.max_file_bytes,
        timeout_sec=settings.cobalt_timeout_sec,
    )
    return res.filepath


async def _safe_cleanup(path: str) -> None:
    try:
        shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


async def process_job(*, bot: Bot, redis: Redis, storage: RedisStorage, payload: str, from_priority: bool) -> None:
    job_store = JobStore(redis)

    try:
        data = loads(payload)
        job = DownloadJob(**data)
    except Exception:
        log.exception("Bad payload")
        return

    workdir = _job_workdir(settings.downloads_dir, job.job_id)
    ensure_dir(workdir)

    try:
        await job_store.set_status(job.job_id, "downloading")

        # Timeouts + retry
        last_err: Exception | None = None
        filepath: str | None = None

        for attempt in range(1, 4):
            try:
                filepath = await asyncio.wait_for(_run_download(job, workdir), timeout=settings.job_timeout_sec)
                break
            except (asyncio.TimeoutError,) as e:
                last_err = e
                backoff = min(10, 2 * attempt)
                log.warning("Job %s attempt %s timeout", job.job_id, attempt)
                await asyncio.sleep(backoff)
            except (CobaltError,) as e:
                last_err = e
                backoff = min(10, 2 * attempt)
                log.warning("Job %s attempt %s cobalt failed: %s", job.job_id, attempt, e)
                await asyncio.sleep(backoff)
            except Exception as e:
                last_err = e
                backoff = min(10, 2 * attempt)
                log.warning("Job %s attempt %s failed: %s", job.job_id, attempt, e)
                await asyncio.sleep(backoff)

        if not filepath:
            raise RuntimeError(f"download_failed: {last_err}")

        if not os.path.exists(filepath):
            raise FileNotFoundError("file_missing")

        size = os.path.getsize(filepath)
        if size > settings.max_file_bytes:
            raise RuntimeError("file_too_big")

        await job_store.set_status(job.job_id, "uploading")

        input_file = FSInputFile(filepath)
        caption = f"Ready • {job.kind.upper()} • {job.job_id[:8]}"

        if job.kind == "audio":
            await bot.send_audio(
                chat_id=job.chat_id,
                audio=input_file,
                caption=caption,
                reply_to_message_id=job.reply_to_message_id,
            )
        else:
            await bot.send_video(
                chat_id=job.chat_id,
                video=input_file,
                caption=caption,
                reply_to_message_id=job.reply_to_message_id,
                supports_streaming=True,
            )

        await job_store.set_status(job.job_id, "done")

    except Exception as e:
        log.exception("Job failed: %s", job.job_id)
        await job_store.set_status(job.job_id, "failed", error=str(e))
        try:
            await bot.send_message(job.chat_id, f"❌ Failed: {str(e)[:120]}", reply_to_message_id=job.reply_to_message_id)
        except Exception:
            pass
    finally:
        await storage.remove_user_job(job.user_id, job.job_id)
        await _safe_cleanup(workdir)


async def worker_loop() -> None:
    setup_logging(settings.log_level)

    redis = Redis.from_url(settings.redis_url, decode_responses=False)
    queue = RedisQueue(redis)
    storage = RedisStorage(redis)
    bot = Bot(settings.bot_token, parse_mode=ParseMode.HTML)

    sem = asyncio.Semaphore(settings.max_concurrent_jobs)

    async def _guarded(payload: str, from_priority: bool) -> None:
        async with sem:
            await process_job(
                bot=bot,
                redis=redis,
                storage=storage,
                payload=payload,
                from_priority=from_priority,
            )

    try:
        while True:
            item = await queue.dequeue(timeout=5)
            if not item:
                continue
            from_priority, payload = item
            asyncio.create_task(_guarded(payload, from_priority))
    finally:
        await redis.aclose()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(worker_loop())