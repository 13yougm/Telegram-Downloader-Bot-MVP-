from __future__ import annotations

import glob
import logging
import os
from dataclasses import dataclass

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError


log = logging.getLogger(__name__)


@dataclass(frozen=True)
class YtResult:
    filepath: str
    kind: str  # video|audio


def _pick_output_file(workdir: str) -> str:
    # choose the largest media file in workdir
    candidates = []
    for ext in ("mp4", "mkv", "webm", "m4a", "mp3", "opus"):
        candidates.extend(glob.glob(os.path.join(workdir, f"*.{ext}")))
    if not candidates:
        # fallback: any file
        candidates = glob.glob(os.path.join(workdir, "*"))

    if not candidates:
        raise FileNotFoundError("yt-dlp produced no files")

    candidates.sort(key=lambda p: os.path.getsize(p), reverse=True)
    return candidates[0]


def _video_format(quality: str) -> str:
    # Stable defaults: constrain height; merge bestvideo+bestaudio when possible
    if quality == "sd":
        return "bestvideo[height<=480]+bestaudio/best[height<=480]/best"
    # hd
    return "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best"


def build_ydl_opts(*, kind: str, quality: str, audio_fmt: str, outtmpl: str, max_filesize_bytes: int) -> dict:
    # yt-dlp max_filesize expects bytes (int)
    opts: dict = {
        "outtmpl": outtmpl,
        "noplaylist": True,
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 15,
        "concurrent_fragment_downloads": 4,
        "overwrites": True,
        "restrictfilenames": True,
        "nocheckcertificate": False,
        "max_filesize": max_filesize_bytes,
        "quiet": True,
        "no_warnings": True,
        "merge_output_format": "mp4",
        "postprocessors": [],
        # Redirects are handled by underlying extractor/http.
    }

    if kind == "audio":
        # Download best audio and extract
        opts["format"] = "bestaudio/best"
        if audio_fmt not in {"mp3", "m4a"}:
            audio_fmt = "m4a"
        if audio_fmt == "mp3":
            opts["postprocessors"].append({
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "0",
            })
        else:
            opts["postprocessors"].append({
                "key": "FFmpegExtractAudio",
                "preferredcodec": "m4a",
                "preferredquality": "0",
            })
    else:
        opts["format"] = _video_format(quality)

    return opts


def ytdlp_download(*, url: str, workdir: str, kind: str, quality: str, audio_fmt: str, max_filesize_bytes: int) -> YtResult:
    os.makedirs(workdir, exist_ok=True)

    outtmpl = os.path.join(workdir, "%(title).120s-%(id)s.%(ext)s")
    opts = build_ydl_opts(
        kind=kind,
        quality=quality,
        audio_fmt=audio_fmt,
        outtmpl=outtmpl,
        max_filesize_bytes=max_filesize_bytes,
    )

    try:
        with YoutubeDL(opts) as ydl:
            ydl.download([url])
    except DownloadError as e:
        raise RuntimeError(f"yt-dlp failed: {e}")

    filepath = _pick_output_file(workdir)
    return YtResult(filepath=filepath, kind=kind)