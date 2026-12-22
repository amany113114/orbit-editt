import os
import re
import uuid
import logging
import urllib.parse
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.core_utils import (
    TEMP_DIR,
    build_yt_dlp_base_opts,
    find_executable,
    make_download_response,
    sanitize_filename,
)

logger = logging.getLogger("orbit.youtube")
router = APIRouter(prefix="/api/download-yt", tags=["YouTube Downloader"])

os.makedirs(TEMP_DIR, exist_ok=True)


class VideoInfoRequest(BaseModel):
    url: str


class DownloadRequest(BaseModel):
    url: str
    format: str = "mp4"   # mp4, mp3, m4a
    quality: str = "720p" # 1080p, 720p, 480p, 360p, audio, audio_m4a


def extract_youtube_id(url: str) -> Optional[str]:
    if not url:
        return None
    try:
        parsed = urllib.parse.urlparse(url.strip())
        host = (parsed.hostname or "").lower()
        if host in ("youtu.be", "www.youtu.be"):
            vid = parsed.path.lstrip("/").split("/")[0]
            return vid if re.match(r"^[A-Za-z0-9_-]{6,20}$", vid) else None
        if "youtube.com" in host or "youtube-nocookie.com" in host:
            qs = urllib.parse.parse_qs(parsed.query)
            if "v" in qs and qs["v"]:
                vid = qs["v"][0]
                return vid if re.match(r"^[A-Za-z0-9_-]{6,20}$", vid) else None
            m = re.search(r"/(?:shorts|live|embed|v)/([A-Za-z0-9_-]{6,20})", parsed.path)
            if m:
                return m.group(1)
    except Exception:
        pass
    m = re.search(r"(?:v=|youtu\.be/|shorts/|live/|embed/)([A-Za-z0-9_-]{6,20})", url)
    return m.group(1) if m else None


def clean_youtube_url(url: str) -> str:
    url = (url or "").strip()
    vid = extract_youtube_id(url)
    if vid:
        return f"https://www.youtube.com/watch?v={vid}"
    return url


def _format_human_error(err: Exception) -> str:
    msg = str(err)
    low = msg.lower()
    if "sign in to confirm" in low or "bot" in low:
        return (
            "YouTube requested bot verification from this server IP. "
            "Configure YT_COOKIES_CONTENT (or YT_PO_TOKEN) in your Render environment variables and redeploy."
        )
    if "private video" in low:
        return "This YouTube video is private and cannot be downloaded."
    if "age" in low and ("confirm" in low or "restricted" in low):
        return "This video is age-restricted. Configure YT_COOKIES_CONTENT on the backend to download it."
    if "video unavailable" in low or "not available" in low:
        return "This YouTube video is unavailable or region-restricted."
    if "failed to resolve" in low or "name or service not known" in low:
        return "Network/DNS error reaching YouTube from the backend server."
    return f"YouTube extraction failed: {msg[:240]}"


def _extract_info_sync(url: str) -> dict:
    import yt_dlp

    ydl_opts = build_yt_dlp_base_opts(platform="youtube")
    ydl_opts["skip_download"] = True

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    title = info.get("title") or "YouTube Media"
    thumbnail = info.get("thumbnail") or ""
    duration = info.get("duration") or 0
    author = info.get("uploader") or info.get("channel") or "YouTube Creator"
    views = info.get("view_count")
    raw_formats = info.get("formats") or []

    def pick_stream(target_h: Optional[int] = None, is_audio: bool = False):
        matches = []
        for f in raw_formats:
            u = f.get("url")
            if not u or not str(u).startswith("http"):
                continue
            h = f.get("height") or 0
            acodec = f.get("acodec") or "none"
            vcodec = f.get("vcodec") or "none"
            ext = (f.get("ext") or "").lower()
            proto = (f.get("protocol") or "").lower()
            # Skip m3u8 manifest URLs for direct browser downloads
            if "m3u8" in proto:
                continue

            if is_audio:
                if vcodec == "none" and acodec != "none":
                    abr = f.get("abr") or 0
                    score = abr + (50 if ext == "m4a" else 0)
                    matches.append((score, u, True, False, f.get("filesize") or f.get("filesize_approx")))
            else:
                if vcodec == "none":
                    continue
                if target_h is None or h <= target_h:
                    has_audio = acodec != "none"
                    score = h * 10
                    if has_audio:
                        score += 2000
                    if ext == "mp4":
                        score += 50
                    matches.append((score, u, has_audio, not has_audio, f.get("filesize") or f.get("filesize_approx")))

        if matches:
            matches.sort(key=lambda x: x[0], reverse=True)
            _, u, has_audio, req_merge, fsize = matches[0]
            return {"url": u, "hasAudio": has_audio, "requiresMerge": req_merge, "filesize": fsize}
        return {"url": None, "hasAudio": False, "requiresMerge": True, "filesize": None}

    p1080 = pick_stream(1080)
    p720 = pick_stream(720)
    p480 = pick_stream(480)
    p360 = pick_stream(360)
    paud = pick_stream(is_audio=True)

    def make_fmt(quality: str, fmt: str, label: str, picked: dict):
        return {
            "quality": quality,
            "format": fmt,
            "label": label,
            "downloadUrl": picked["url"] if picked["hasAudio"] else None,
            "hasAudio": picked["hasAudio"],
            "requiresMerge": picked["requiresMerge"],
            "filesize": picked["filesize"],
        }

    formats_list = [
        make_fmt("1080p", "mp4", "MP4 1080p (Full HD)", p1080),
        make_fmt("720p", "mp4", "MP4 720p (HD Quality)", p720),
        make_fmt("480p", "mp4", "MP4 480p (Standard)", p480),
        make_fmt("360p", "mp4", "MP4 360p (Data Saver)", p360),
        make_fmt("audio", "mp3", "MP3 Audio (320kbps HD)", paud),
        make_fmt("audio_m4a", "m4a", "M4A Audio (AAC Stream)", paud),
    ]

    mins, secs = divmod(int(duration), 60)
    hrs, mins = divmod(mins, 60)
    if duration:
        duration_str = f"{hrs}:{mins:02d}:{secs:02d}" if hrs else f"{mins}:{secs:02d}"
    else:
        duration_str = "Live / Unknown"

    return {
        "success": True,
        "fallback": False,
        "videoId": info.get("id") or extract_youtube_id(url),
        "title": title,
        "author": author,
        "thumbnail": thumbnail,
        "duration": duration_str,
        "views": f"{views:,}" if isinstance(views, int) else "N/A",
        "downloadUrl": p720["url"] if p720["hasAudio"] else None,
        "ffmpegAvailable": bool(find_executable("ffmpeg")),
        "formats": formats_list,
    }


@router.post("/info")
async def get_video_info(req: VideoInfoRequest):
    url = clean_youtube_url(req.url)
    video_id = extract_youtube_id(url)
    if not url or not video_id:
        raise HTTPException(status_code=400, detail="Please provide a valid YouTube video, Shorts, or music URL.")

    try:
        return await run_in_threadpool(_extract_info_sync, url)
    except Exception as e:
        human_error = _format_human_error(e)
        logger.warning(f"yt-dlp info extraction failed for {video_id}: {e}")
        return {
            "success": True,
            "fallback": True,
            "error": human_error,
            "videoId": video_id,
            "title": f"YouTube Video ({video_id})",
            "author": "YouTube Creator",
            "thumbnail": f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg",
            "duration": "—",
            "views": "—",
            "downloadUrl": None,
            "ffmpegAvailable": bool(find_executable("ffmpeg")),
            "formats": [
                {"quality": "1080p", "format": "mp4", "label": "MP4 1080p (Full HD)", "downloadUrl": None, "hasAudio": False, "requiresMerge": True},
                {"quality": "720p", "format": "mp4", "label": "MP4 720p (HD Quality)", "downloadUrl": None, "hasAudio": False, "requiresMerge": True},
                {"quality": "480p", "format": "mp4", "label": "MP4 480p (Standard)", "downloadUrl": None, "hasAudio": False, "requiresMerge": True},
                {"quality": "360p", "format": "mp4", "label": "MP4 360p (Data Saver)", "downloadUrl": None, "hasAudio": False, "requiresMerge": True},
                {"quality": "audio", "format": "mp3", "label": "MP3 Audio (320kbps HD)", "downloadUrl": None, "hasAudio": True, "requiresMerge": False},
                {"quality": "audio_m4a", "format": "m4a", "label": "M4A Audio (AAC Stream)", "downloadUrl": None, "hasAudio": True, "requiresMerge": False},
            ],
        }


def build_media_stream_file(url: str, fmt: str, quality: str) -> tuple[str, str, str]:
    """Download YouTube media via yt-dlp + FFmpeg merge. Raises HTTPException on failure unless mock fallback is explicitly enabled."""
    clean_url = clean_youtube_url(url)
    if not extract_youtube_id(clean_url):
        raise HTTPException(status_code=400, detail="Please provide a valid YouTube link.")

    file_id = uuid.uuid4().hex[:8]
    has_ffmpeg = find_executable("ffmpeg") is not None
    base_out = os.path.join(TEMP_DIR, f"orbit_yt_{file_id}")
    video_title_clean = "YouTube_Video"
    fmt_low = (fmt or "mp4").lower().strip()
    qual_low = (quality or "720p").lower().strip()
    last_error: Optional[Exception] = None

    try:
        import yt_dlp

        ydl_opts = build_yt_dlp_base_opts(platform="youtube")
        ydl_opts["outtmpl"] = f"{base_out}.%(ext)s"

        if fmt_low in ("mp3", "audio"):
            ydl_opts["format"] = "bestaudio/best"
            if has_ffmpeg:
                ydl_opts["postprocessors"] = [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": "320",
                    }
                ]
        elif fmt_low == "m4a":
            ydl_opts["format"] = "bestaudio[ext=m4a]/bestaudio/best"
        else:
            height_match = re.search(r"(\d{3,4})", qual_low)
            height = height_match.group(1) if height_match else "720"
            if has_ffmpeg:
                ydl_opts["format"] = (
                    f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/"
                    f"bestvideo[height<={height}]+bestaudio/"
                    f"bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                    f"best[height<={height}][ext=mp4]/best[ext=mp4]/best"
                )
            else:
                ydl_opts["format"] = (
                    f"best[height<={height}][ext=mp4]/best[ext=mp4]/best"
                )
            ydl_opts["merge_output_format"] = "mp4"

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(clean_url, download=True)
            if info and info.get("title"):
                video_title_clean = sanitize_filename(info["title"], default="YouTube_Video", max_len=45)

        downloaded_files = [
            os.path.join(TEMP_DIR, f)
            for f in os.listdir(TEMP_DIR)
            if f.startswith(f"orbit_yt_{file_id}") and not f.endswith(".part")
        ]
        if downloaded_files:
            # Prefer merged mp4/mp3/m4a file with largest size
            downloaded_files.sort(key=lambda p: os.path.getsize(p), reverse=True)
            target_path = downloaded_files[0]
            if os.path.getsize(target_path) > 1024:
                actual_ext = os.path.splitext(target_path)[1].lstrip(".").lower() or "mp4"
                if actual_ext in ("m4a", "mp3", "aac", "ogg", "wav", "opus"):
                    mime = "audio/mp4" if actual_ext == "m4a" else ("audio/mpeg" if actual_ext == "mp3" else f"audio/{actual_ext}")
                else:
                    mime = f"video/{actual_ext}" if actual_ext in ("mp4", "webm", "mkv") else "video/mp4"
                out_filename = sanitize_filename(f"ORBIT_{video_title_clean}_{qual_low.upper()}.{actual_ext}")
                return target_path, out_filename, mime
    except Exception as e:
        last_error = e
        logger.error(f"YouTube download stream error: {e}")

    # Only generate synthetic placeholder files when explicitly enabled (offline unit test mode)
    if os.environ.get("ORBIT_ALLOW_MOCK_FALLBACK", "0") == "1":
        ext = "mp3" if fmt_low in ("mp3", "audio") else ("m4a" if fmt_low == "m4a" else "mp4")
        out_filename = sanitize_filename(f"ORBIT_{video_title_clean}_{qual_low.upper()}_{file_id}.{ext}")
        out_filepath = os.path.join(TEMP_DIR, out_filename)
        if ext == "mp3":
            payload = b"ID3\x04\x00\x00\x00\x00\x00\x00TIT2\x00\x00\x00\x10\x00\x00\x00ORBIT Audio Test" + (b"\xff\xfb\x90\x44" + b"\x00" * 414) * 10
            mime = "audio/mpeg"
        elif ext == "m4a":
            payload = b"\x00\x00\x00\x20ftypM4A \x00\x00\x00\x00M4A mp42isom\x00\x00\x00\x00" + b"\x00" * 1500
            mime = "audio/mp4"
        else:
            payload = b"\x00\x00\x00\x1cftypisom\x00\x00\x02\x00isomiso2avc1mp41\x00\x00\x01\x00mdat" + b"\x00" * 1500
            mime = "video/mp4"
        with open(out_filepath, "wb") as f:
            f.write(payload)
        return out_filepath, out_filename, mime

    detail = _format_human_error(last_error) if last_error else "Unable to download video stream."
    raise HTTPException(status_code=502, detail=detail)


@router.get("/file")
async def stream_download_file(
    url: str = Query(...),
    format: str = Query("mp4"),
    quality: str = Query("720p"),
):
    filepath, filename, mime = await run_in_threadpool(build_media_stream_file, url, format, quality)
    return make_download_response(filepath, filename, mime)


@router.post("/download")
async def download_media(req: DownloadRequest):
    filepath, filename, mime = await run_in_threadpool(build_media_stream_file, req.url, req.format, req.quality)
    return make_download_response(filepath, filename, mime)
