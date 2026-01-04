from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass

import aiohttp


class DownloadTooLarge(RuntimeError):
    pass


class DownloadFailed(RuntimeError):
    pass


@dataclass(frozen=True)
class HttpDownloadResult:
    filepath: str
    bytes_written: int
    final_url: str
    content_type: str | None


async def download_to_file(
    *,
    url: str,
    filepath: str,
    max_bytes: int,
    timeout_total: int = 300,
    timeout_connect: int = 20,
    timeout_sock_read: int = 60,
    chunk_size: int = 1024 * 1024,
    user_agent: str = "Mozilla/5.0 (compatible; TelegramDownloaderBot/1.0)",
) -> HttpDownloadResult:
    """Stream-download URL to filepath with strict size and timeouts.

    - Follow redirects
    - Aborts if bytes exceed max_bytes
    - Removes partial file on failure
    """

    os.makedirs(os.path.dirname(filepath), exist_ok=True)

    timeout = aiohttp.ClientTimeout(
        total=timeout_total,
        connect=timeout_connect,
        sock_connect=timeout_connect,
        sock_read=timeout_sock_read,
    )

    headers = {"User-Agent": user_agent, "Accept": "*/*"}

    bytes_written = 0
    final_url = url
    content_type: str | None = None

    try:
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            async with session.get(url, allow_redirects=True) as resp:
                if resp.status >= 400:
                    raise DownloadFailed(f"http_{resp.status}")
                final_url = str(resp.url)
                content_type = resp.headers.get("Content-Type")

                with open(filepath, "wb") as f:
                    async for chunk in resp.content.iter_chunked(chunk_size):
                        if not chunk:
                            continue
                        bytes_written += len(chunk)
                        if bytes_written > max_bytes:
                            raise DownloadTooLarge("file_too_big")
                        f.write(chunk)

        if bytes_written == 0:
            raise DownloadFailed("empty_download")

        return HttpDownloadResult(
            filepath=filepath,
            bytes_written=bytes_written,
            final_url=final_url,
            content_type=content_type,
        )

    except (asyncio.CancelledError, DownloadTooLarge):
        try:
            if os.path.exists(filepath):
                os.remove(filepath)
        except Exception:
            pass
        raise
    except Exception as e:
        try:
            if os.path.exists(filepath):
                os.remove(filepath)
        except Exception:
            pass
        raise DownloadFailed(str(e))