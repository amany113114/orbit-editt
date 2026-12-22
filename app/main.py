import os
import asyncio
import logging
from contextlib import asynccontextmanager

# Prepend local ./bin (static FFmpeg, FFprobe, Deno) to PATH before importing route modules
from app.core_utils import ensure_local_bin_on_path, detect_media_runtime, TEMP_DIR
ensure_local_bin_on_path()

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.routes.youtube import router as youtube_router
from app.routes.reels import router as reels_router
from app.routes.bg_remover import router as bg_router
from app.routes.img_resizer import router as resizer_router
from app.routes.pdf_tools import router as pdf_router
from app.routes.invoice import router as invoice_router
from app.routes.cv_maker import router as cv_router
from app.routes.system import router as system_router, purge_expired_temp_files
from app.routes.stream_proxy import router as stream_proxy_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("orbit.main")

STATIC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../static"))
os.makedirs(TEMP_DIR, exist_ok=True)


async def hourly_cleanup_task():
    """Background task running every 3600 seconds (1 hour) to purge expired temp files."""
    while True:
        try:
            await asyncio.sleep(3600)
            logger.info("Running scheduled 1-hour storage cleanup job...")
            res = await purge_expired_temp_files(max_age_seconds=3600)
            logger.info(f"Cleanup finished: {res['message']}")
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Error in background storage cleanup task: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    diag = detect_media_runtime()
    logger.info(
        "Launching ORBIT 3.0 Engine | ffmpeg=%s deno=%s node=%s yt-dlp=%s cookies=%s po_token=%s",
        diag["ffmpeg_available"],
        diag["deno_available"],
        diag["node_available"],
        diag["yt_dlp_version"],
        diag["cookies_configured"],
        diag["po_token_configured"],
    )
    cleanup_task = asyncio.create_task(hourly_cleanup_task())
    yield
    logger.info("Shutting down ORBIT...")
    cleanup_task.cancel()


app = FastAPI(
    title="ORBIT Dynamic Web Platform",
    description="Unified multi-utility suite featuring YouTube extractor, Reel downloader, AI BG remover, Image Editor, PDF Suite, GST Invoice generator, and CV Maker.",
    version="3.0.0",
    lifespan=lifespan,
)

# Configurable CORS (valid per spec: allow_credentials=False when wildcard origins are used)
raw_origins = os.environ.get("CORS_ORIGINS", "*").strip()
if raw_origins == "*":
    allow_origins = ["*"]
    allow_credentials = False
else:
    allow_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
    allow_credentials = True

app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "Content-Length"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception(f"Unhandled error on {request.method} {request.url.path}: {exc}")
    return JSONResponse(
        status_code=500,
        content={"success": False, "detail": "Internal server error while processing your request."},
    )


# Mount Static Files (for local / container unified serving)
if os.path.isdir(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    css_dir = os.path.join(STATIC_DIR, "css")
    js_dir = os.path.join(STATIC_DIR, "js")
    if os.path.isdir(css_dir):
        app.mount("/css", StaticFiles(directory=css_dir), name="css")
    if os.path.isdir(js_dir):
        app.mount("/js", StaticFiles(directory=js_dir), name="js")

# Register API Routers
app.include_router(youtube_router)
app.include_router(reels_router)
app.include_router(bg_router)
app.include_router(resizer_router)
app.include_router(pdf_router)
app.include_router(invoice_router)
app.include_router(cv_router)
app.include_router(system_router)
app.include_router(stream_proxy_router)


@app.get("/")
async def serve_dashboard():
    index_path = os.path.join(STATIC_DIR, "index.html")
    return FileResponse(index_path)


@app.api_route("/api/health", methods=["GET", "HEAD"])
async def health_check():
    diag = detect_media_runtime()
    return {
        "status": "online",
        "app": "ORBIT Utility Engine",
        "version": "3.0.0",
        "environment": "active",
        "runtime": diag,
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, reload=True)
