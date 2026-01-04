from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from urllib.parse import urlparse

import aiohttp

from .http import DownloadFailed, DownloadTooLarge, download_to_file


log = logging.getLogger(__name__)


class CobaltError(RuntimeError):
    pass


@dataclass(frozen=True)
class CobaltResult:
    filepath: str
    final_url: str


_SAFE_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _safe_name(s: str) -> str:
    s = (s or "file").strip()
    s = _SAFE_RE.sub("_", s)
    s = s.strip("._")
    return s[:80] if s else "file"


def _ext_from_url(url: str, fallback: str) -> str:
    try:
        path = urlparse(url).path
        base = os.path.basename(path)
        if "." in base:
            ext = base.rsplit(".", 1)[-1].lower()
            if 1 <= len(ext) <= 5 and ext.isalnum():
                return ext
    except Exception:
        pass
    return fallback


def _cobalt_payload(*, url: str, kind: str, quality: str, audio_fmt: str) -> dict:
    # cobalt API is intentionally minimal and may evolve.
    # We keep payload conservative and only add fields that are widely supported.
    payload: dict = {"url": url}

    # Try to ask cobalt for audio when requested.
    if kind == "audio":
        payload["downloadMode"] = "audio"
        payload["audioFormat"] = "mp3" if audio_fmt == "mp3" else "m4a"
    else:
        payload["downloadMode"] = "video"
        # Best-effort quality hint.
        payload["videoQuality"] = "1080" if quality == "hd" else "480"

    return payload


def _pick_from_picker(picker: list[dict], *, kind: str, quality: str) -> str | None:
    # Best-effort selection:
    # - prefer mp4 for video
    # - for sd prefer smaller
    def score(item: dict) -> tuple[int, int]:
        url = str(item.get("url") or "")
        mime = str(item.get("mime") or item.get("type") or "")
        q = str(item.get("quality") or "")

        s = 0
        if kind == "video":
            if "mp4" in mime or url.lower().endswith(".mp4"):
                s += 50
            if quality == "hd":
                if any(x in q for x in ["1080", "720", "hd"]):
                    s += 20
            else:
                if any(x in q for x in ["480", "360", "sd"]):
                    s += 20
        else:
            if any(x in mime for x in ["audio", "m4a", "mp3"]) or url.lower().endswith((".m4a", ".mp3", ".opus")):
                s += 40

        # If size present, prefer smaller for SD / bigger for HD
        size = item.get("size")
        size_int = int(size) if isinstance(size, int) or (isinstance(size, str) and size.isdigit()) else -1
        return (s, size_int)

    best_url: str | None = None
    best_key: tuple[int, int] | None = None
    for it in picker or []:
        u = it.get("url")
        if not u:
            continue
        k = score(it)
        if best_key is None:
            best_key = k
            best_url = u
            continue
        # HD: prefer bigger size when score equal; SD: prefer smaller size
        if k[0] > best_key[0]:
            best_key, best_url = k, u
        elif k[0] == best_key[0] and k[1] != -1 and best_key[1] != -1:
            if quality == "hd" and k[1] > best_key[1]:
                best_key, best_url = k, u
            if quality == "sd" and k[1] < best_key[1]:
                best_key, best_url = k, u

    return best_url


async def cobalt_resolve(
    *,
    api_url: str,
    api_key: str,
    url: str,
    kind: str,
    quality: str,
    audio_fmt: str,
    timeout_sec: int = 25,
) -> tuple[str, str | None]:
    """Returns (direct_url, suggested_filename).

    Raises CobaltError on any API-level failure.
    """

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    payload = _cobalt_payload(url=url, kind=kind, quality=quality, audio_fmt=audio_fmt)

    timeout = aiohttp.ClientTimeout(total=timeout_sec, connect=10, sock_connect=10, sock_read=timeout_sec)

    try:
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            async with session.post(api_url, json=payload, allow_redirects=False) as resp:
                if resp.status >= 400:
                    text = await resp.text()
                    raise CobaltError(f"cobalt_http_{resp.status}:{text[:200]}")

                data = await resp.json(content_type=None)

    except CobaltError:
        raise
    except Exception as e:
        raise CobaltError(f"cobalt_request_failed:{e}")

    status = str(data.get("status") or "")

    # Typical successful responses:
    # {status: "stream", url: "https://..."}
    # {status: "redirect", url: "https://..."}
    if status in {"stream", "redirect"}:
        direct = data.get("url")
        if not direct:
            raise CobaltError("cobalt_no_url")
        return str(direct), data.get("filename")

    # Picker: choose best option
    if status == "picker":
        picker = data.get("picker") or data.get("options") or []
        if not isinstance(picker, list):
            raise CobaltError("cobalt_bad_picker")
        chosen = _pick_from_picker(picker, kind=kind, quality=quality)
        if not chosen:
            raise CobaltError("cobalt_picker_empty")
        return str(chosen), data.get("filename")

    # Error
    if status == "error":
        err = data.get("error") or data.get("message") or "unknown"
        raise CobaltError(f"cobalt_error:{err}")

    raise CobaltError(f"cobalt_unexpected_status:{status}")


async def cobalt_download(
    *,
    api_url: str,
    api_key: str,
    url: str,
    outdir: str,
    filename_prefix: str,
    kind: str,
    quality: str,
    audio_fmt: str,
    max_bytes: int,
    timeout_sec: int,
) -> CobaltResult:
    direct_url, suggested = await cobalt_resolve(
        api_url=api_url,
        api_key=api_key,
        url=url,
        kind=kind,
        quality=quality,
        audio_fmt=audio_fmt,
        timeout_sec=timeout_sec,
    )

    # Determine extension
    if kind == "audio":
        fallback_ext = "mp3" if audio_fmt == "mp3" else "m4a"
    else:
        fallback_ext = "mp4"

    ext = _ext_from_url(direct_url, fallback=fallback_ext)

    base = _safe_name(suggested or filename_prefix)
    filepath = os.path.join(outdir, f"{base}.{ext}")

    try:
        res = await download_to_file(
            url=direct_url,
            filepath=filepath,
            max_bytes=max_bytes,
            timeout_total=max(90, timeout_sec * 10),
            timeout_connect=20,
            timeout_sock_read=60,
        )
        return CobaltResult(filepath=res.filepath, final_url=res.final_url)
    except DownloadTooLarge:
        raise CobaltError("file_too_big")
    except DownloadFailed as e:
        raise CobaltError(f"cobalt_download_failed:{e}")