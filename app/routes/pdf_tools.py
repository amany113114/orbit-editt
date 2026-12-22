import os
import io
import zipfile
import uuid
import logging
from typing import List, Optional

from fastapi import APIRouter, File, UploadFile, Form, HTTPException
from fastapi.concurrency import run_in_threadpool
from PIL import Image, ImageOps

from app.core_utils import TEMP_DIR, make_download_response, sanitize_filename

logger = logging.getLogger("orbit.pdf_tools")
router = APIRouter(prefix="/api/convert-pdf", tags=["PDF Suite"])

os.makedirs(TEMP_DIR, exist_ok=True)


def _is_pdf_file(file: UploadFile) -> bool:
    name = (file.filename or "").lower()
    ctype = (file.content_type or "").lower()
    return name.endswith(".pdf") or ctype == "application/pdf"


def _parse_page_range(page_range: Optional[str], total_pages: int) -> list[int]:
    if not page_range or not page_range.strip():
        return list(range(total_pages))
    indices: list[int] = []
    for part in page_range.split(","):
        p = part.strip()
        if not p:
            continue
        if "-" in p:
            pieces = p.split("-", 1)
            try:
                start = max(1, int(pieces[0].strip()))
                end = min(total_pages, int(pieces[1].strip()))
                for i in range(start, end + 1):
                    idx = i - 1
                    if idx not in indices:
                        indices.append(idx)
            except ValueError:
                continue
        else:
            try:
                idx = int(p) - 1
                if 0 <= idx < total_pages and idx not in indices:
                    indices.append(idx)
            except ValueError:
                continue
    return indices if indices else list(range(total_pages))


# 1. Images to PDF
def _img2pdf_sync(raw_images: list[tuple[str, bytes]]) -> str:
    pil_images = []
    for name, contents in raw_images:
        try:
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(contents))).convert("RGB")
            pil_images.append(img)
        except Exception as e:
            logger.warning(f"Skipping invalid image {name}: {e}")
    if not pil_images:
        raise HTTPException(status_code=400, detail="No valid images were uploaded.")
    output_filepath = os.path.join(TEMP_DIR, f"orbit_converted_{uuid.uuid4().hex[:8]}.pdf")
    pil_images[0].save(output_filepath, "PDF", resolution=100.0, save_all=True, append_images=pil_images[1:])
    return output_filepath


@router.post("/img2pdf")
async def images_to_pdf(files: List[UploadFile] = File(...)):
    if not files:
        raise HTTPException(status_code=400, detail="Please upload at least one image file.")
    raw_images = [(f.filename or "image", await f.read()) for f in files]
    output_filepath = await run_in_threadpool(_img2pdf_sync, raw_images)
    return make_download_response(output_filepath, "ORBIT_Converted_Document.pdf", "application/pdf")


# 2. PDF to Images (ZIP)
def _pdf2img_sync(contents: bytes, orig_filename: str) -> tuple[str, str]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(contents))
    extracted_images = []
    count = 0
    for i, page in enumerate(reader.pages):
        try:
            for img_file in page.images:
                count += 1
                safe_img = sanitize_filename(img_file.name or f"img_{count}.png", default=f"img_{count}.png")
                extracted_images.append((f"page_{i+1}_image_{count}_{safe_img}", img_file.data))
        except Exception as exc:
            logger.warning(f"Skipping image extraction on page {i+1}: {exc}")

    if not extracted_images:
        raise HTTPException(
            status_code=422,
            detail="No embedded raster images found in this PDF. Use client-side page rendering to convert vector/text pages to PNG.",
        )

    zip_filepath = os.path.join(TEMP_DIR, f"orbit_pdf_pages_{uuid.uuid4().hex[:8]}.zip")
    with zipfile.ZipFile(zip_filepath, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, img_bytes in extracted_images:
            zf.writestr(name, img_bytes)

    stem = os.path.splitext(os.path.basename(orig_filename or "document"))[0]
    return zip_filepath, sanitize_filename(f"ORBIT_PDF_Images_{stem}.zip")


@router.post("/pdf2img")
async def pdf_to_images(file: UploadFile = File(...)):
    if not _is_pdf_file(file):
        raise HTTPException(status_code=400, detail="File must be a PDF document.")
    contents = await file.read()
    try:
        zip_filepath, dl_name = await run_in_threadpool(_pdf2img_sync, contents, file.filename or "document.pdf")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to extract images from PDF: {e}")
    return make_download_response(zip_filepath, dl_name, "application/zip")


# 3. PDF Merger (pypdf 5+/6+ compatible using PdfWriter.append)
def _merge_pdfs_sync(raw_pdfs: list[bytes]) -> str:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for content in raw_pdfs:
        writer.append(io.BytesIO(content))

    output_filepath = os.path.join(TEMP_DIR, f"orbit_merged_{uuid.uuid4().hex[:8]}.pdf")
    with open(output_filepath, "wb") as out:
        writer.write(out)
    writer.close()
    return output_filepath


@router.post("/merge")
async def merge_pdfs(files: List[UploadFile] = File(...)):
    if len(files) < 2:
        raise HTTPException(status_code=400, detail="Please upload at least 2 PDF files to merge.")
    raw_pdfs = [await f.read() for f in files]
    try:
        output_filepath = await run_in_threadpool(_merge_pdfs_sync, raw_pdfs)
    except Exception as e:
        logger.error(f"PDF Merger error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to merge PDF files: {e}")
    return make_download_response(output_filepath, "ORBIT_Merged_Documents.pdf", "application/pdf")


# 4. PDF Splitter (supports optional page_range e.g. "1-3,5")
def _split_pdf_sync(contents: bytes, orig_filename: str, page_range: Optional[str]) -> tuple[str, str]:
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(io.BytesIO(contents))
    selected = _parse_page_range(page_range, len(reader.pages))
    stem = os.path.splitext(os.path.basename(orig_filename or "document"))[0]

    # If a range subset was specified, emit a single extracted PDF; otherwise zip individual pages
    if page_range and page_range.strip():
        writer = PdfWriter()
        for idx in selected:
            writer.add_page(reader.pages[idx])
        out_path = os.path.join(TEMP_DIR, f"orbit_split_{uuid.uuid4().hex[:8]}.pdf")
        with open(out_path, "wb") as out:
            writer.write(out)
        return out_path, sanitize_filename(f"ORBIT_Split_{stem}.pdf"), "application/pdf"

    zip_filepath = os.path.join(TEMP_DIR, f"orbit_split_pdf_{uuid.uuid4().hex[:8]}.zip")
    with zipfile.ZipFile(zip_filepath, "w", zipfile.ZIP_DEFLATED) as zf:
        for idx in selected:
            writer = PdfWriter()
            writer.add_page(reader.pages[idx])
            page_buf = io.BytesIO()
            writer.write(page_buf)
            zf.writestr(f"Page_{idx+1}.pdf", page_buf.getvalue())
    return zip_filepath, sanitize_filename(f"ORBIT_Split_{stem}.zip"), "application/zip"


@router.post("/split")
async def split_pdf(file: UploadFile = File(...), page_range: Optional[str] = Form(None)):
    if not _is_pdf_file(file):
        raise HTTPException(status_code=400, detail="File must be a PDF document.")
    contents = await file.read()
    try:
        out_path, dl_name, mime = await run_in_threadpool(
            _split_pdf_sync, contents, file.filename or "document.pdf", page_range
        )
    except Exception as e:
        logger.error(f"PDF Split error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to split PDF: {e}")
    return make_download_response(out_path, dl_name, mime)


# 5. PDF Compressor
def _compress_pdf_sync(contents: bytes, orig_filename: str) -> tuple[str, str]:
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(io.BytesIO(contents))
    writer = PdfWriter()
    for page in reader.pages:
        new_page = writer.add_page(page)
        try:
            new_page.compress_content_streams()
        except Exception as ce:
            logger.debug(f"Page stream compression skipped: {ce}")

    if reader.metadata:
        writer.add_metadata(reader.metadata)

    try:
        writer.compress_identical_objects(remove_identicals=True, remove_orphans=True)
    except Exception:
        pass

    output_filepath = os.path.join(TEMP_DIR, f"orbit_compressed_{uuid.uuid4().hex[:8]}.pdf")
    with open(output_filepath, "wb") as out:
        writer.write(out)

    stem = os.path.splitext(os.path.basename(orig_filename or "document"))[0]
    return output_filepath, sanitize_filename(f"ORBIT_Compressed_{stem}.pdf")


@router.post("/compress")
async def compress_pdf(file: UploadFile = File(...)):
    if not _is_pdf_file(file):
        raise HTTPException(status_code=400, detail="File must be a PDF document.")
    contents = await file.read()
    try:
        output_filepath, dl_name = await run_in_threadpool(
            _compress_pdf_sync, contents, file.filename or "document.pdf"
        )
    except Exception as e:
        logger.error(f"PDF Compress error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to compress PDF: {e}")
    return make_download_response(output_filepath, dl_name, "application/pdf")
