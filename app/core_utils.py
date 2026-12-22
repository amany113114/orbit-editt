import os
import re
import ipaddress
import socket
import shutil
import logging
import urllib.parse
from typing import Optional
from xml.sax.saxutils import escape as xml_escape

from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

logger = logging.getLogger("orbit.core")

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BIN_DIR = os.path.join(ROOT_DIR, "bin")
TEMP_DIR = os.path.join(ROOT_DIR, "storage", "temp")
COOKIES_DIR = os.path.join(ROOT_DIR, "storage", "cookies")

os.makedirs(TEMP_DIR, exist_ok=True)
os.makedirs(COOKIES_DIR, exist_ok=True)


def ensure_local_bin_on_path() -> str:
    """Ensure ./bin (static FFmpeg, FFprobe, Deno) is prepended to PATH."""
    if os.path.isdir(BIN_DIR):
        current_path = os.environ.get("PATH", "")
        parts = current_path.split(os.pathsep) if current_path else []
        if BIN_DIR not in parts:
            os.environ["PATH"] = f"{BIN_DIR}{os.pathsep}{current_path}" if current_path else BIN_DIR
    return BIN_DIR


def find_executable(name: str) -> Optional[str]:
    ensure_local_bin_on_path()
    local_candidate = os.path.join(BIN_DIR, name)
    if os.path.isfile(local_candidate) and os.access(local_candidate, os.X_OK):
        return local_candidate
    return shutil.which(name)


def cleanup_file(filepath: str) -> None:
    try:
        if filepath and os.path.exists(filepath):
            os.remove(filepath)
            logger.debug(f"Cleaned up temp file: {filepath}")
    except Exception as e:
        logger.error(f"Error removing temp file {filepath}: {e}")


def sanitize_filename(name: str, default: str = "ORBIT_File", max_len: int = 80) -> str:
    base = os.path.basename(name or "").strip()
    base = re.sub(r'[\r\n"\'\\/:*?<>|]+', "_", base)
    base = re.sub(r"\s+", "_", base)
    base = re.sub(r"_+", "_", base).strip("._ ")
    if not base:
        base = default
    return base[:max_len]


def make_download_response(filepath: str, filename: str, media_type: str) -> FileResponse:
    safe_name = sanitize_filename(filename)
    encoded_name = urllib.parse.quote(safe_name)
    return FileResponse(
        path=filepath,
        filename=safe_name,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"; filename*=UTF-8\'\'{encoded_name}',
            "Access-Control-Expose-Headers": "Content-Disposition, Content-Length",
        },
        background=BackgroundTask(cleanup_file, filepath),
    )


def escape_pdf_text(value: Optional[str]) -> str:
    if value is None:
        return ""
    return xml_escape(str(value))


def get_yt_cookies_path() -> Optional[str]:
    """Return path to YouTube cookies file from env content or env file path."""
    cookies_content = (
        os.environ.get("YT_COOKIES_CONTENT")
        or os.environ.get("YT_COOKIES_TEXT")
        or os.environ.get("YOUTUBE_COOKIES")
    )
    if cookies_content and cookies_content.strip():
        cookie_path = os.path.join(COOKIES_DIR, "yt_cookies.txt")
        try:
            with open(cookie_path, "w", encoding="utf-8") as cf:
                cf.write(cookies_content.strip() + "\n")
            return cookie_path
        except Exception as exc:
            logger.warning(f"Failed writing YT cookies from env: {exc}")

    cookies_file = os.environ.get("YT_COOKIES_FILE") or os.environ.get("YOUTUBE_COOKIES_FILE")
    if cookies_file and os.path.isfile(cookies_file):
        return cookies_file
    return None


def get_ig_cookie_header() -> Optional[str]:
    ig_cookie = os.environ.get("INSTAGRAM_COOKIE") or os.environ.get("INSTAGRAM_SESSION_ID")
    if not ig_cookie or not ig_cookie.strip():
        return None
    val = ig_cookie.strip()
    return val if "sessionid=" in val or ";" in val else f"sessionid={val}"


def get_available_js_runtimes() -> dict:
    """Detect available JS runtimes for yt-dlp EJS challenge solving."""
    runtimes = {}
    for rt in ("deno", "node", "bun", "quickjs"):
        exe = find_executable(rt)
        if exe:
            runtimes[rt] = {"path": exe}
    return runtimes


def build_yt_dlp_base_opts(platform: str = "youtube") -> dict:
    """
    Build hardened yt-dlp options aligned with modern yt-dlp (2025/2026):
    - Prepends ./bin to PATH and wires ffmpeg_location if static FFmpeg is present.
    - Detects Deno / Node.js runtimes for YouTube EJS signature/n-challenge solving.
    - Uses cookie-compatible player clients when cookies are provided (since `ios` ignores cookies).
    - Supports optional YT_PO_TOKEN, YT_PLAYER_CLIENTS, and PROXY_URL/YT_PROXY env vars.
    """
    ensure_local_bin_on_path()
    ffmpeg_exe = find_executable("ffmpeg")
    js_runtimes = get_available_js_runtimes()
    cookie_path = get_yt_cookies_path()
    po_token = os.environ.get("YT_PO_TOKEN", "").strip()
    proxy_url = (os.environ.get("YT_PROXY") or os.environ.get("PROXY_URL") or "").strip()

    opts = {
        "quiet": True,
        "no_warnings": True,
        "nocheckcertificate": False,
        "geo_bypass": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 5,
        "fragment_retries": 5,
        "concurrent_fragment_downloads": 4,
        "merge_output_format": "mp4",
        "http_headers": {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    }

    if ffmpeg_exe:
        opts["ffmpeg_location"] = os.path.dirname(ffmpeg_exe)

    if js_runtimes:
        opts["js_runtimes"] = js_runtimes
        opts["remote_components"] = ["ejs:github"]

    if proxy_url:
        opts["proxy"] = proxy_url

    if cookie_path:
        opts["cookiefile"] = cookie_path

    if platform == "youtube":
        env_clients = os.environ.get("YT_PLAYER_CLIENTS", "").strip()
        if env_clients:
            clients = [c.strip() for c in env_clients.split(",") if c.strip()]
        elif cookie_path:
            # ios client silently ignores cookies; prioritize cookie-compatible clients
            clients = ["web", "mweb", "android", "tv"]
        else:
            clients = ["android", "ios", "web"]

        yt_args = {
            "player_client": clients,
        }
        if po_token:
            yt_args["po_token"] = [f"web+{po_token}", f"mweb+{po_token}", f"ios+{po_token}"]

        opts["extractor_args"] = {"youtube": yt_args}
    elif platform == "instagram":
        opts["http_headers"]["X-IG-App-ID"] = "936619743392459"
        ig_cookie = get_ig_cookie_header()
        if ig_cookie:
            opts["http_headers"]["Cookie"] = ig_cookie
    else:
        # Generic reel/shorts extractor (also carry YouTube mobile client args for Shorts)
        clients = ["web", "mweb", "android"] if cookie_path else ["android", "ios", "web"]
        opts["extractor_args"] = {"youtube": {"player_client": clients}}
        ig_cookie = get_ig_cookie_header()
        if ig_cookie:
            opts["http_headers"]["Cookie"] = ig_cookie

    return opts


def validate_public_http_url(url: str) -> str:
    """
    Validate URL scheme and block private/loopback/link-local/metadata IP targets (SSRF guard).
    Returns normalized URL string or raises ValueError.
    """
    parsed = urllib.parse.urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Only http and https URLs are allowed.")
    host = parsed.hostname
    if not host:
        raise ValueError("URL is missing a valid hostname.")

    host_low = host.lower()
    if host_low in ("localhost", "localhost.localdomain") or host_low.endswith(".local"):
        raise ValueError("Localhost targets are not allowed.")

    try:
        ip = ipaddress.ip_address(host_low)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise ValueError("Private or internal IP addresses are not allowed.")
    except ValueError as exc:
        if "not allowed" in str(exc):
            raise
        # Hostname is a domain name; resolve and verify IPs
        try:
            infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
            for info in infos:
                resolved_ip = ipaddress.ip_address(info[4][0])
                if (
                    resolved_ip.is_private
                    or resolved_ip.is_loopback
                    or resolved_ip.is_link_local
                    or resolved_ip.is_multicast
                    or resolved_ip.is_reserved
                    or resolved_ip.is_unspecified
                ):
                    raise ValueError("Target hostname resolves to a restricted internal IP.")
        except socket.gaierror:
            # Let upstream HTTP client report DNS resolution error cleanly
            pass

    return parsed.geturl()


def detect_media_runtime() -> dict:
    """Collect safe runtime diagnostics without exposing secret values."""
    ffmpeg_path = find_executable("ffmpeg")
    deno_path = find_executable("deno")
    node_path = find_executable("node")

    def pkg_version(module_name: str) -> Optional[str]:
        try:
            mod = __import__(module_name)
            ver = getattr(mod, "__version__", None)
            if ver is None and hasattr(mod, "version"):
                ver = getattr(mod.version, "__version__", None)
            return str(ver) if ver else "installed"
        except Exception:
            return None

    return {
        "ffmpeg_available": bool(ffmpeg_path),
        "ffmpeg_path": ffmpeg_path,
        "deno_available": bool(deno_path),
        "node_available": bool(node_path),
        "yt_dlp_version": pkg_version("yt_dlp"),
        "skimage_available": bool(pkg_version("skimage")),
        "pypdf_version": pkg_version("pypdf"),
        "reportlab_version": pkg_version("reportlab"),
        "pillow_version": pkg_version("PIL"),
        "cookies_configured": bool(get_yt_cookies_path()),
        "po_token_configured": bool(os.environ.get("YT_PO_TOKEN", "").strip()),
        "instagram_cookie_configured": bool(get_ig_cookie_header()),
        "mock_fallback_enabled": os.environ.get("ORBIT_ALLOW_MOCK_FALLBACK", "0") == "1",
    }
