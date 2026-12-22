import os
import re
import json
import uuid
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.core_utils import (
    TEMP_DIR,
    build_yt_dlp_base_opts,
    find_executable,
    get_ig_cookie_header,
    make_download_response,
    sanitize_filename,
)

logger = logging.getLogger("orbit.reels")
router = APIRouter(prefix="/api/download-reel", tags=["Reel Downloader"])

os.makedirs(TEMP_DIR, exist_ok=True)


class ReelInfoRequest(BaseModel):
    url: str


class ReelDownloadRequest(BaseModel):
    url: str
    format: str = "mp4"   # mp4 or mp3
    quality: str = "hd"   # hd, sd, audio


def detect_platform(url: str) -> str:
    url_low = (url or "").lower()
    if "instagram.com" in url_low or "instagr.am" in url_low:
        return "Instagram"
    if "facebook.com" in url_low or "fb.watch" in url_low or "fb.com" in url_low:
        return "Facebook"
    if "tiktok.com" in url_low:
        return "TikTok"
    if "youtube.com/shorts" in url_low or "youtu.be" in url_low:
        return "YouTube Shorts"
    return "Social Video"


def clean_reel_url(url: str) -> str:
    url = (url or "").strip()
    if "?" in url:
        base, _ = url.split("?", 1)
        if any(dom in base.lower() for dom in ("instagram.com", "tiktok.com", "facebook.com")):
            return base.rstrip("/")
    return url


def _format_reel_error(platform: str, err: Exception) -> str:
    msg = str(err)
    low = msg.lower()
    if "login" in low or "sign in" in low or "cookie" in low or "rate-limit" in low:
        return (
            f"{platform} requires authentication or rate-limited this server IP. "
            f"Ensure the reel is public or configure {'INSTAGRAM_COOKIE' if platform == 'Instagram' else 'YT_COOKIES_CONTENT'} in Render env vars."
        )
    if "private" in low:
        return f"This {platform} post is private and cannot be extracted."
    if "failed to resolve" in low or "name or service not known" in low:
        return f"Network/DNS error reaching {platform} from the backend server."
    return f"{platform} extraction failed: {msg[:240]}"


async def fetch_instagram_graphql(url: str) -> Optional[dict]:
    """Query Instagram GraphQL API via public doc_id endpoint."""
    try:
        import httpx

        match = re.search(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)", url)
        if not match:
            return None
        shortcode = match.group(1)

        api_url = "https://www.instagram.com/graphql/query/"
        params = {
            "doc_id": "8845758582119845",
            "variables": json.dumps({"shortcode": shortcode}),
        }
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "X-IG-App-ID": "936619743392459",
            "Accept": "*/*",
            "Referer": f"https://www.instagram.com/reel/{shortcode}/",
        }
        ig_cookie = get_ig_cookie_header()
        if ig_cookie:
            headers["Cookie"] = ig_cookie

        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            res = await client.get(api_url, params=params, headers=headers)
            if res.status_code == 200:
                data = res.json()
                media = (data.get("data") or {}).get("xdt_shortcode_media") or {}
                video_url = media.get("video_url")
                if video_url:
                    edges = (media.get("edge_media_to_caption") or {}).get("edges") or []
                    caption = edges[0].get("node", {}).get("text", "") if edges else ""
                    duration = media.get("video_duration") or 0
                    mins, secs = divmod(int(duration), 60)
                    owner = (media.get("owner") or {}).get("username") or "Instagram Creator"
                    return {
                        "download_url": video_url,
                        "title": (caption[:60].strip() if caption else "Instagram Reel"),
                        "thumbnail": media.get("display_url") or "",
                        "author": f"@{owner}",
                        "duration": f"{mins}:{secs:02d}" if duration else "—",
                    }
    except Exception as e:
        logger.debug(f"Direct Instagram GraphQL fallback skipped: {e}")
    return None


def _extract_reel_info_sync(url: str, platform: str) -> dict:
    import yt_dlp

    ydl_platform = "instagram" if platform == "Instagram" else ("youtube" if platform == "YouTube Shorts" else "generic")
    ydl_opts = build_yt_dlp_base_opts(platform=ydl_platform)
    ydl_opts["skip_download"] = True

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    title = info.get("title") or f"{platform} Reel"
    thumbnail = info.get("thumbnail") or ""
    duration = info.get("duration") or 0
    author = info.get("uploader") or info.get("channel") or f"{platform} Creator"

    mins, secs = divmod(int(duration), 60)
    duration_str = f"{mins}:{secs:02d}" if duration else "—"

    raw_formats = info.get("formats") or []
    best_prog_url = None
    best_audio_url = None
    for f in raw_formats:
        u = f.get("url")
        if not u or not str(u).startswith("http"):
            continue
        proto = (f.get("protocol") or "").lower()
        if "m3u8" in proto:
            continue
        has_v = (f.get("vcodec") or "none") != "none"
        has_a = (f.get("acodec") or "none") != "none"
        if has_v and has_a and (best_prog_url is None or (f.get("height") or 0) >= 720):
            best_prog_url = u
        if has_a and not has_v:
            best_audio_url = u

    direct_dl = best_prog_url or (info.get("url") if str(info.get("url", "")).startswith("http") else None)

    return {
        "success": True,
        "fallback": False,
        "platform": platform,
        "title": title,
        "author": author,
        "thumbnail": thumbnail,
        "duration": duration_str,
        "downloadUrl": direct_dl,
        "ffmpegAvailable": bool(find_executable("ffmpeg")),
        "formats": [
            {"quality": "hd", "format": "mp4", "label": f"{platform} HD Video (1080p Original)", "downloadUrl": direct_dl},
            {"quality": "sd", "format": "mp4", "label": f"{platform} Standard (720p Fast)", "downloadUrl": direct_dl},
            {"quality": "audio", "format": "mp3", "label": f"{platform} Audio / Sound (320kbps MP3)", "downloadUrl": best_audio_url},
        ],
    }


@router.post("/info")
async def get_reel_info(req: ReelInfoRequest):
    url = clean_reel_url(req.url)
    if not url or not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Please provide a valid http/https Reel URL.")

    platform = detect_platform(url)

    # 1. For Instagram, try direct GraphQL doc_id endpoint first
    if platform == "Instagram":
        ig_data = await fetch_instagram_graphql(url)
        if ig_data and ig_data.get("download_url"):
            direct_stream = ig_data["download_url"]
            return {
                "success": True,
                "fallback": False,
                "platform": "Instagram",
                "title": ig_data["title"],
                "author": ig_data["author"],
                "thumbnail": ig_data["thumbnail"],
                "duration": ig_data["duration"],
                "downloadUrl": direct_stream,
                "ffmpegAvailable": bool(find_executable("ffmpeg")),
                "formats": [
                    {"quality": "hd", "format": "mp4", "label": "Instagram HD Video (1080p Original)", "downloadUrl": direct_stream},
                    {"quality": "sd", "format": "mp4", "label": "Instagram Standard (720p Fast)", "downloadUrl": direct_stream},
                    {"quality": "audio", "format": "mp3", "label": "Extract Audio / Song (320kbps MP3)", "downloadUrl": None},
                ],
            }

    # 2. yt-dlp extraction (non-blocking threadpool)
    try:
        return await run_in_threadpool(_extract_reel_info_sync, url, platform)
    except Exception as e:
        human_error = _format_reel_error(platform, e)
        logger.warning(f"yt-dlp reel info extraction failed ({platform}): {e}")
        return {
            "success": True,
            "fallback": True,
            "error": human_error,
            "platform": platform,
            "title": f"{platform} Reel / Short Video",
            "author": f"{platform} Creator",
            "thumbnail": "",
            "duration": "—",
            "downloadUrl": None,
            "ffmpegAvailable": bool(find_executable("ffmpeg")),
            "formats": [
                {"quality": "hd", "format": "mp4", "label": f"{platform} HD Video (1080p Original)", "downloadUrl": None},
                {"quality": "sd", "format": "mp4", "label": f"{platform} Standard (720p Fast)", "downloadUrl": None},
                {"quality": "audio", "format": "mp3", "label": f"{platform} Audio / Sound (320kbps MP3)", "downloadUrl": None},
            ],
        }


def build_reel_file(url: str, fmt: str, quality: str) -> tuple[str, str, str]:
    clean_url = clean_reel_url(url)
    if not clean_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Please provide a valid Reel URL.")

    file_id = uuid.uuid4().hex[:8]
    has_ffmpeg = find_executable("ffmpeg") is not None
    base_out = os.path.join(TEMP_DIR, f"orbit_reel_{file_id}")
    reel_title_clean = "Reel_Video"
    platform = detect_platform(clean_url)
    fmt_low = (fmt or "mp4").lower().strip()
    qual_low = (quality or "hd").lower().strip()
    last_error: Optional[Exception] = None

    try:
        import yt_dlp

        ydl_platform = "instagram" if platform == "Instagram" else ("youtube" if platform == "YouTube Shorts" else "generic")
        ydl_opts = build_yt_dlp_base_opts(platform=ydl_platform)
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
        else:
            if qual_low == "sd":
                ydl_opts["format"] = "best[height<=720][ext=mp4]/best[height<=720]/best[ext=mp4]/best"
            else:
                ydl_opts["format"] = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best[ext=mp4]/best"
            ydl_opts["merge_output_format"] = "mp4"

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(clean_url, download=True)
            if info and info.get("title"):
                reel_title_clean = sanitize_filename(info["title"], default="Reel_Video", max_len=40)

        downloaded_files = [
            os.path.join(TEMP_DIR, f)
            for f in os.listdir(TEMP_DIR)
            if f.startswith(f"orbit_reel_{file_id}") and not f.endswith(".part")
        ]
        if downloaded_files:
            downloaded_files.sort(key=lambda p: os.path.getsize(p), reverse=True)
            target_path = downloaded_files[0]
            if os.path.getsize(target_path) > 1024:
                actual_ext = os.path.splitext(target_path)[1].lstrip(".").lower() or "mp4"
                if actual_ext in ("m4a", "mp3", "aac", "ogg", "wav", "opus"):
                    mime = "audio/mp4" if actual_ext == "m4a" else ("audio/mpeg" if actual_ext == "mp3" else f"audio/{actual_ext}")
                else:
                    mime = f"video/{actual_ext}" if actual_ext in ("mp4", "webm", "mov") else "video/mp4"
                out_filename = sanitize_filename(f"ORBIT_{platform}_{reel_title_clean}.{actual_ext}")
                return target_path, out_filename, mime
    except Exception as e:
        last_error = e
        logger.error(f"Reel download stream error ({platform}): {e}")

    if os.environ.get("ORBIT_ALLOW_MOCK_FALLBACK", "0") == "1":
        ext = "mp3" if fmt_low in ("mp3", "audio") else "mp4"
        out_filename = sanitize_filename(f"ORBIT_{platform}_{reel_title_clean}_{file_id}.{ext}")
        out_filepath = os.path.join(TEMP_DIR, out_filename)
        if ext == "mp3":
            payload = b"ID3\x04\x00\x00\x00\x00\x00\x00TIT2\x00\x00\x00\x10\x00\x00\x00ORBIT Reel Test" + (b"\xff\xfb\x90\x44" + b"\x00" * 414) * 10
            mime = "audio/mpeg"
        else:
            payload = b"\x00\x00\x00\x1cftypisom\x00\x00\x02\x00isomiso2avc1mp41\x00\x00\x01\x00mdat" + b"\x00" * 1500
            mime = "video/mp4"
        with open(out_filepath, "wb") as f:
            f.write(payload)
        return out_filepath, out_filename, mime

    detail = _format_reel_error(platform, last_error) if last_error else f"Unable to download {platform} reel."
    raise HTTPException(status_code=502, detail=detail)


@router.get("/file")
async def stream_download_reel(
    url: str = Query(...),
    format: str = Query("mp4"),
    quality: str = Query("hd"),
):
    filepath, filename, mime = await run_in_threadpool(build_reel_file, url, format, quality)
    return make_download_response(filepath, filename, mime)


@router.post("/download")
async def download_reel(req: ReelDownloadRequest):
    filepath, filename, mime = await run_in_threadpool(build_reel_file, req.url, req.format, req.quality)
    return make_download_response(filepath, filename, mime)
