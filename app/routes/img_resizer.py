import os
import io
import uuid
import logging
from typing import Optional

from fastapi import APIRouter, File, UploadFile, Form, HTTPException
from fastapi.concurrency import run_in_threadpool
from PIL import Image, ImageOps

from app.core_utils import TEMP_DIR, make_download_response, sanitize_filename

logger = logging.getLogger("orbit.img_resizer")
router = APIRouter(prefix="/api/resize-image", tags=["Image Editor"])

os.makedirs(TEMP_DIR, exist_ok=True)

CROP_RATIOS = {
    "1:1": 1.0,
    "16:9": 16.0 / 9.0,
    "4:3": 4.0 / 3.0,
    "9:16": 9.0 / 16.0,
}


def safe_float(val, default: float = 800.0) -> float:
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def safe_int(val, default: int = 0) -> int:
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return default


def safe_bool(val, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.strip().lower() in ("true", "1", "yes", "on")
    return default


def convert_to_pixels(val: float, unit: str, dpi: int) -> int:
    unit_low = str(unit).lower().strip()
    if unit_low in ("in", "inch", "inches"):
        return max(1, int(round(val * dpi)))
    if unit_low in ("cm", "centimeter", "centimeters"):
        return max(1, int(round((val / 2.54) * dpi)))
    return max(1, int(round(val)))


def _apply_center_ratio_crop(img: Image.Image, target_ratio: float) -> Image.Image:
    w, h = img.size
    current_ratio = w / float(h)
    if current_ratio > target_ratio:
        new_w = max(1, int(round(h * target_ratio)))
        left = (w - new_w) // 2
        return img.crop((left, 0, left + new_w, h))
    new_h = max(1, int(round(w / target_ratio)))
    top = (h - new_h) // 2
    return img.crop((0, top, w, top + new_h))


def _process_image_sync(
    contents: bytes,
    orig_filename: str,
    width: float,
    height: float,
    unit: str,
    dpi: int,
    maintain_aspect: bool,
    rotation: int,
    flip_h: bool,
    flip_v: bool,
    crop_enabled: bool,
    crop_preset: Optional[str],
    crop_x: int,
    crop_y: int,
    crop_w: int,
    crop_h: int,
    target_size_kb: Optional[int],
    output_format: str,
):
    img = Image.open(io.BytesIO(contents))
    img = ImageOps.exif_transpose(img)

    dpi_num = max(1, min(1200, safe_int(dpi, 96)))
    width_num = max(0.01, safe_float(width, 800.0))
    height_num = max(0.01, safe_float(height, 600.0))
    rotation_num = safe_int(rotation, 0) % 360

    # 1. Rotation & flips
    if rotation_num in (90, 180, 270):
        img = img.rotate(-rotation_num, expand=True)
    if safe_bool(flip_h, False):
        img = ImageOps.mirror(img)
    if safe_bool(flip_v, False):
        img = ImageOps.flip(img)

    # 2. Crop (ratio preset preferred, else explicit crop box)
    preset_key = (crop_preset or "").strip()
    if preset_key in CROP_RATIOS:
        img = _apply_center_ratio_crop(img, CROP_RATIOS[preset_key])
    elif safe_bool(crop_enabled, False) and crop_w > 0 and crop_h > 0:
        ow, oh = img.size
        left = max(0, min(safe_int(crop_x, 0), ow - 1))
        top = max(0, min(safe_int(crop_y, 0), oh - 1))
        right = max(left + 1, min(left + safe_int(crop_w, ow), ow))
        bottom = max(top + 1, min(top + safe_int(crop_h, oh), oh))
        img = img.crop((left, top, right, bottom))

    # 3. Target dimensions
    target_w_px = convert_to_pixels(width_num, unit, dpi_num)
    target_h_px = convert_to_pixels(height_num, unit, dpi_num)
    if target_w_px > 10000 or target_h_px > 10000:
        raise HTTPException(status_code=400, detail="Target dimensions cannot exceed 10,000 pixels.")

    ow, oh = img.size
    if safe_bool(maintain_aspect, True):
        ratio = min(target_w_px / ow, target_h_px / oh)
        final_w = max(1, int(round(ow * ratio)))
        final_h = max(1, int(round(oh * ratio)))
    else:
        final_w = target_w_px
        final_h = target_h_px

    resized_img = img.resize((final_w, final_h), Image.Resampling.LANCZOS)

    # 4. Format & color mode
    fmt = (output_format or "png").strip().upper()
    if fmt in ("JPG", "JPEG"):
        fmt, ext, mime = "JPEG", "jpg", "image/jpeg"
        if resized_img.mode in ("RGBA", "LA", "P"):
            rgba = resized_img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[3])
            resized_img = bg
        elif resized_img.mode != "RGB":
            resized_img = resized_img.convert("RGB")
    elif fmt == "WEBP":
        ext, mime = "webp", "image/webp"
        if resized_img.mode not in ("RGB", "RGBA"):
            resized_img = resized_img.convert("RGBA")
    else:
        fmt, ext, mime = "PNG", "png", "image/png"
        if resized_img.mode not in ("RGB", "RGBA"):
            resized_img = resized_img.convert("RGBA")

    output_filepath = os.path.join(TEMP_DIR, f"orbit_edited_{uuid.uuid4().hex[:8]}.{ext}")

    # 5. Optional target file size compression loop
    target_kb_num = safe_int(target_size_kb, 0) if target_size_kb is not None else 0
    if target_kb_num > 0 and fmt in ("JPEG", "WEBP"):
        target_bytes = target_kb_num * 1024
        quality = 95
        saved = False
        while quality >= 10:
            buf = io.BytesIO()
            resized_img.save(buf, format=fmt, quality=quality, dpi=(dpi_num, dpi_num))
            if buf.tell() <= target_bytes or quality <= 15:
                with open(output_filepath, "wb") as f_out:
                    f_out.write(buf.getvalue())
                saved = True
                break
            quality -= 5
        if not saved:
            resized_img.save(output_filepath, format=fmt, quality=15, dpi=(dpi_num, dpi_num))
    else:
        resized_img.save(output_filepath, format=fmt, quality=92, dpi=(dpi_num, dpi_num))

    stem = os.path.splitext(os.path.basename(orig_filename or "image"))[0]
    download_name = sanitize_filename(f"ORBIT_Edited_{final_w}x{final_h}_{stem}.{ext}")
    return output_filepath, download_name, mime


@router.post("")
async def resize_and_edit_image(
    file: UploadFile = File(...),
    width: float = Form(800.0),
    height: float = Form(600.0),
    unit: str = Form("px"),
    dpi: int = Form(96),
    maintain_aspect: bool = Form(True),
    rotation: int = Form(0),
    flip_h: bool = Form(False),
    flip_v: bool = Form(False),
    crop_enabled: bool = Form(False),
    crop_preset: Optional[str] = Form(None),
    crop_x: int = Form(0),
    crop_y: int = Form(0),
    crop_w: int = Form(0),
    crop_h: int = Form(0),
    target_size_kb: Optional[int] = Form(None),
    output_format: str = Form("png"),
):
    content_type = (file.content_type or "").lower()
    if content_type and not content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file must be a valid image.")

    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded image file is empty.")

    try:
        output_filepath, download_name, mime = await run_in_threadpool(
            _process_image_sync,
            contents,
            file.filename or "image.png",
            width,
            height,
            unit,
            dpi,
            maintain_aspect,
            rotation,
            flip_h,
            flip_v,
            crop_enabled,
            crop_preset,
            crop_x,
            crop_y,
            crop_w,
            crop_h,
            target_size_kb,
            output_format,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to edit image: {e}")

    return make_download_response(output_filepath, download_name, mime)
