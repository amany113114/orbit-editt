import os
import io
import uuid
import logging
import numpy as np
from typing import Optional

from fastapi import APIRouter, File, UploadFile, Form, HTTPException
from fastapi.concurrency import run_in_threadpool
from PIL import Image, ImageOps, ImageFilter

from app.core_utils import TEMP_DIR, make_download_response, sanitize_filename

try:
    from skimage import color, filters, morphology
    from skimage.util import img_as_float
    SKIMAGE_AVAILABLE = True
except ImportError:
    SKIMAGE_AVAILABLE = False

logger = logging.getLogger("orbit.bg_remover")
router = APIRouter(prefix="/api/remove-bg", tags=["Background Remover"])

os.makedirs(TEMP_DIR, exist_ok=True)


def hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    hex_str = (hex_str or "").strip().lstrip("#")
    if len(hex_str) == 3:
        hex_str = "".join(c * 2 for c in hex_str)
    if len(hex_str) != 6:
        return (255, 255, 255)
    try:
        return tuple(int(hex_str[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return (255, 255, 255)


def _remove_small_holes_compat(mask, size: int = 150):
    try:
        return morphology.remove_small_holes(mask, max_size=size)
    except TypeError:
        return morphology.remove_small_holes(mask, area_threshold=size)


def _make_cosmic_gradient(width: int, height: int) -> Image.Image:
    """Fast vectorized NumPy cosmic vertical gradient."""
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    r = (11 + y * 30).astype(np.uint8)
    g = (13 + y * 20).astype(np.uint8)
    b = (35 + y * 80).astype(np.uint8)
    arr = np.empty((height, width, 4), dtype=np.uint8)
    arr[:, :, 0] = r
    arr[:, :, 1] = g
    arr[:, :, 2] = b
    arr[:, :, 3] = 255
    return Image.fromarray(arr, mode="RGBA")


def process_removebg_skimage(img_pil: Image.Image, sensitivity: int = 50) -> Image.Image:
    """Edge-aware background removal engine using CIELAB saliency + Sobel matting."""
    img_rgba = img_pil.convert("RGBA")
    width, height = img_rgba.size
    sens = max(5, min(95, int(sensitivity or 50)))

    img_np = np.array(img_rgba)
    rgb = img_np[:, :, :3]
    lab = color.rgb2lab(img_as_float(rgb))

    border_width = max(2, min(width, height) // 20)
    border_pixels = np.vstack([
        lab[:border_width, :, :].reshape(-1, 3),
        lab[-border_width:, :, :].reshape(-1, 3),
        lab[:, :border_width, :].reshape(-1, 3),
        lab[:, -border_width:, :].reshape(-1, 3),
    ])
    bg_mean_lab = np.mean(border_pixels, axis=0)
    delta_e = np.sqrt(np.sum((lab - bg_mean_lab) ** 2, axis=2))

    try:
        otsu_val = filters.threshold_otsu(delta_e)
        thresh_base = otsu_val * (sens / 50.0)
    except Exception:
        thresh_base = (sens / 50.0) * 18.0

    gray = color.rgb2gray(img_as_float(rgb))
    edges = filters.sobel(gray)

    raw_mask = (delta_e > thresh_base) | (edges > 0.08)
    cleaned_mask = _remove_small_holes_compat(raw_mask, size=150)
    cleaned_mask = morphology.closing(cleaned_mask, morphology.disk(3))

    feather_radius = max(1.0, float(sens) / 35.0)
    smooth_mask = filters.gaussian(cleaned_mask.astype(np.float32), sigma=feather_radius)
    alpha = (np.clip(smooth_mask, 0.0, 1.0) * 255.0).astype(np.uint8)

    out_np = img_np.copy()
    out_np[:, :, 3] = alpha
    return Image.fromarray(out_np, mode="RGBA")


def remove_bg_engine(input_image: Image.Image, sensitivity: int = 50) -> Image.Image:
    """Master background removal engine: ONNX rembg -> scikit-image CIELAB -> luminance fallback."""
    img = ImageOps.exif_transpose(input_image).convert("RGBA")

    # 1. Attempt ONNX rembg model if runtime is installed & model loads
    try:
        from rembg import remove  # type: ignore
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        output_bytes = remove(buf.getvalue())
        return Image.open(io.BytesIO(output_bytes)).convert("RGBA")
    except Exception as e:
        logger.debug(f"ONNX rembg bypass: {e}")

    # 2. scikit-image CIELAB saliency + Sobel edge matting
    if SKIMAGE_AVAILABLE:
        try:
            return process_removebg_skimage(img, sensitivity=sensitivity)
        except Exception as err:
            logger.warning(f"skimage processing exception: {err}")

    # 3. Luminance threshold fallback
    sens = max(5, min(95, int(sensitivity or 50)))
    grayscale = ImageOps.grayscale(img)
    threshold = int(255 - (sens / 100.0) * 80)
    mask = grayscale.point(lambda p: 255 if p < threshold else 0).filter(ImageFilter.GaussianBlur(radius=1.5))
    out = img.copy()
    out.putalpha(mask)
    return out


def _process_bg_sync(contents: bytes, orig_filename: str, bg_type: str, custom_color: Optional[str], sensitivity: int):
    input_image = Image.open(io.BytesIO(contents))
    output_image = remove_bg_engine(input_image, sensitivity=sensitivity)
    width, height = output_image.size
    mode = (bg_type or "transparent").lower().strip()

    if mode == "white":
        bg = Image.new("RGBA", (width, height), (255, 255, 255, 255))
        bg.paste(output_image, (0, 0), output_image)
        final_img, img_format, ext, mime = bg.convert("RGB"), "JPEG", "jpg", "image/jpeg"
    elif mode == "black":
        bg = Image.new("RGBA", (width, height), (11, 13, 23, 255))
        bg.paste(output_image, (0, 0), output_image)
        final_img, img_format, ext, mime = bg.convert("RGB"), "JPEG", "jpg", "image/jpeg"
    elif mode == "cosmic":
        bg = _make_cosmic_gradient(width, height)
        bg.paste(output_image, (0, 0), output_image)
        final_img, img_format, ext, mime = bg.convert("RGB"), "JPEG", "jpg", "image/jpeg"
    elif mode == "custom":
        rgb = hex_to_rgb(custom_color or "#00F0FF")
        bg = Image.new("RGBA", (width, height), (*rgb, 255))
        bg.paste(output_image, (0, 0), output_image)
        final_img, img_format, ext, mime = bg.convert("RGB"), "JPEG", "jpg", "image/jpeg"
    else:
        final_img, img_format, ext, mime = output_image, "PNG", "png", "image/png"

    output_filepath = os.path.join(TEMP_DIR, f"orbit_nobg_{uuid.uuid4().hex[:8]}.{ext}")
    final_img.save(output_filepath, format=img_format, quality=95)
    stem = os.path.splitext(os.path.basename(orig_filename or "image"))[0]
    download_name = sanitize_filename(f"ORBIT_NoBG_{stem}.{ext}", default=f"ORBIT_NoBG.{ext}")
    return output_filepath, download_name, mime


@router.post("")
async def remove_background(
    file: UploadFile = File(...),
    bg_type: str = Form("transparent"),
    custom_color: Optional[str] = Form("#00F0FF"),
    sensitivity: int = Form(50),
):
    content_type = (file.content_type or "").lower()
    if content_type and not content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file must be a valid image (PNG, JPG, WEBP).")

    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded image file is empty.")

    try:
        output_filepath, download_name, mime = await run_in_threadpool(
            _process_bg_sync, contents, file.filename or "image.png", bg_type, custom_color, sensitivity
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid image or processing failed: {e}")

    return make_download_response(output_filepath, download_name, mime)
