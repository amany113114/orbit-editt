import logging
import urllib.parse

import httpx
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse, Response

from app.core_utils import sanitize_filename, validate_public_http_url

logger = logging.getLogger("orbit.proxy")
router = APIRouter(prefix="/api", tags=["Stream Proxy"])

CONTENT_TYPE_MAP = {
    "mp4": "video/mp4",
    "webm": "video/webm",
    "mkv": "video/x-matroska",
    "mov": "video/quicktime",
    "mp3": "audio/mpeg",
    "m4a": "audio/mp4",
    "aac": "audio/aac",
    "ogg": "audio/ogg",
    "wav": "audio/wav",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}


def _pick_referer(url: str) -> str:
    low = url.lower()
    if "googlevideo.com" in low or "youtube.com" in low or "ytimg.com" in low:
        return "https://www.youtube.com/"
    if "fbcdn.net" in low or "facebook.com" in low:
        return "https://www.facebook.com/"
    if "tiktok" in low:
        return "https://www.tiktok.com/"
    if "instagram" in low or "cdninstagram" in low:
        return "https://www.instagram.com/"
    return ""


@router.options("/stream-proxy")
async def stream_proxy_options():
    return Response(
        status_code=204,
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
            "Access-Control-Allow-Headers": "*",
        },
    )


@router.get("/stream-proxy")
async def stream_proxy(
    url: str = Query(..., description="Target public media stream URL"),
    filename: str = Query("ORBIT_Download.mp4", description="Custom download filename"),
):
    """
    Secure media stream proxy: validates public HTTPS/HTTP targets (SSRF guard),
    verifies TLS certificates, and pipes upstream bytes with Content-Disposition: attachment.
    """
    raw_url = urllib.parse.unquote(url.strip())
    try:
        target_url = validate_public_http_url(raw_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    safe_filename = sanitize_filename(filename, default="ORBIT_Download.mp4")
    encoded_filename = urllib.parse.quote(safe_filename)
    ext = safe_filename.lower().rsplit(".", 1)[-1] if "." in safe_filename else "mp4"
    default_media_type = CONTENT_TYPE_MAP.get(ext, "application/octet-stream")

    req_headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "*/*",
        "Accept-Encoding": "identity",
    }
    referer = _pick_referer(target_url)
    if referer:
        req_headers["Referer"] = referer

    client = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=15.0), follow_redirects=False, verify=True)

    # Resolve up to 3 redirects manually so every redirect hop passes SSRF validation
    resp = None
    try:
        current_url = target_url
        for _ in range(4):
            req = client.build_request("GET", current_url, headers=req_headers)
            resp = await client.send(req, stream=True)
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = resp.headers.get("location")
                await resp.aclose()
                if not loc:
                    break
                next_url = urllib.parse.urljoin(current_url, loc)
                current_url = validate_public_http_url(next_url)
                continue
            break
    except ValueError as exc:
        await client.aclose()
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        await client.aclose()
        logger.error(f"Stream proxy connection error: {exc}")
        raise HTTPException(status_code=502, detail="Unable to connect to upstream media stream.")

    if resp is None or resp.status_code >= 400:
        status = resp.status_code if resp is not None else 502
        if resp is not None:
            await resp.aclose()
        await client.aclose()
        raise HTTPException(status_code=502, detail=f"Upstream media server returned HTTP {status}.")

    upstream_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
    media_type = upstream_type if upstream_type and upstream_type != "text/html" else default_media_type
    resp_headers = {
        "Content-Disposition": f'attachment; filename="{safe_filename}"; filename*=UTF-8\'\'{encoded_filename}',
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Expose-Headers": "Content-Disposition, Content-Length",
    }
    content_length = resp.headers.get("content-length")
    if content_length and content_length.isdigit():
        resp_headers["Content-Length"] = content_length

    async def stream_generator():
        try:
            async for chunk in resp.aiter_bytes(chunk_size=65536):
                yield chunk
        except Exception as exc:
            logger.error(f"Stream proxy piping error: {exc}")
        finally:
            await resp.aclose()
            await client.aclose()

    return StreamingResponse(stream_generator(), media_type=media_type, headers=resp_headers)
