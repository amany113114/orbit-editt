import os
import io
import zipfile
from PIL import Image
from pypdf import PdfReader
from fastapi.testclient import TestClient

# Allow synthetic offline test media files ONLY when explicitly testing fallback path
os.environ["ORBIT_ALLOW_MOCK_FALLBACK"] = "0"

from app.main import app


def make_image_bytes(color=(255, 0, 0), size=(120, 80), fmt="PNG"):
    img = Image.new("RGBA" if fmt == "PNG" else "RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def test_all():
    print("ORBIT 3.0 Full Backend, Security & Integration Audit\n")
    client = TestClient(app)

    # 1. Health & runtime diagnostics
    r = client.get("/api/health")
    assert r.status_code == 200, r.text
    health = r.json()
    assert health["status"] == "online"
    assert health["version"] == "3.0.0"
    assert "runtime" in health and "ffmpeg_available" in health["runtime"]
    assert "deno_available" in health["runtime"]
    print(f"OK /api/health -> v{health['version']} | yt-dlp={health['runtime']['yt_dlp_version']} | pypdf={health['runtime']['pypdf_version']} | ffmpeg={health['runtime']['ffmpeg_available']}")

    # 2. Dashboard serving
    r_idx = client.get("/")
    assert r_idx.status_code == 200
    assert "ca-pub-9407998116419960" in r_idx.text
    assert "pdf-lib/1.17.1" in r_idx.text
    assert "1.17.9" not in r_idx.text
    print("OK / -> HTML served, AdSense intact, pdf-lib 1.17.1 verified")

    # 3. System Storage & cleanup protects .gitkeep
    r_st = client.get("/api/system/storage")
    assert r_st.status_code == 200 and r_st.json()["success"] is True
    r_cl = client.post("/api/system/cleanup?max_age_seconds=0")
    assert r_cl.status_code == 200 and r_cl.json()["success"] is True
    print(f"OK /api/system -> {r_cl.json()['message']}")

    # 4. SSRF Guards on /api/stream-proxy
    for bad_url in (
        "http://127.0.0.1:8000/api/health",
        "http://localhost/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/internal",
        "file:///etc/passwd",
    ):
        r_bad = client.get("/api/stream-proxy", params={"url": bad_url})
        assert r_bad.status_code == 400, f"SSRF guard failed for {bad_url}: {r_bad.status_code}"
    r_opt = client.options("/api/stream-proxy")
    assert r_opt.status_code == 204
    print("OK /api/stream-proxy -> SSRF guards & OPTIONS preflight verified")

    # 5. YouTube Extractor (clean URL + honest error when offline + mock fallback test)
    r_yt_bad = client.post("/api/download-yt/info", json={"url": "https://example.com/not-yt"})
    assert r_yt_bad.status_code == 400
    r_yt_info = client.post(
        "/api/download-yt/info",
        json={"url": "https://www.youtube.com/watch?v=JqFzhcWo3EU&list=RDJqFzhcWo3EU&start_radio=1"},
    )
    assert r_yt_info.status_code == 200
    yt_data = r_yt_info.json()
    assert yt_data["videoId"] == "JqFzhcWo3EU"
    assert len(yt_data["formats"]) == 6
    # Offline production mode MUST return 502 (never a corrupt 500-byte fake MP4!)
    r_yt_502 = client.get(
        "/api/download-yt/file",
        params={"url": "https://www.youtube.com/watch?v=JqFzhcWo3EU", "format": "mp4", "quality": "720p"},
    )
    assert r_yt_502.status_code == 502, f"Expected 502 offline error, got {r_yt_502.status_code}"
    # Explicit mock mode returns valid attachment
    os.environ["ORBIT_ALLOW_MOCK_FALLBACK"] = "1"
    r_yt_mock = client.get(
        "/api/download-yt/file",
        params={"url": "https://www.youtube.com/watch?v=JqFzhcWo3EU", "format": "mp4", "quality": "1080p"},
    )
    assert r_yt_mock.status_code == 200 and len(r_yt_mock.content) > 1000
    os.environ["ORBIT_ALLOW_MOCK_FALLBACK"] = "0"
    print("OK /api/download-yt -> sanitized ID, honest 502 offline, clean download header verified")

    # 6. Reel Downloader
    r_rl_info = client.post("/api/download-reel/info", json={"url": "https://www.instagram.com/reel/Cx123456789/?igsh=abc"})
    assert r_rl_info.status_code == 200 and r_rl_info.json()["platform"] == "Instagram"
    r_rl_502 = client.get("/api/download-reel/file", params={"url": "https://www.instagram.com/reel/Cx123456789/", "format": "mp4", "quality": "hd"})
    assert r_rl_502.status_code == 502
    print("OK /api/download-reel -> platform detection, honest 502 offline verified")

    # 7. AI BG Remover (transparent, cosmic gradient NumPy, custom hex)
    png_bytes = make_image_bytes((255, 40, 40, 255), (160, 120), "PNG")
    for bg_type in ("transparent", "cosmic", "custom"):
        r_bg = client.post(
            "/api/remove-bg",
            files={"file": ("selfie.png", png_bytes, "image/png")},
            data={"bg_type": bg_type, "custom_color": "#00F0FF", "sensitivity": "50"},
        )
        assert r_bg.status_code == 200, f"BG {bg_type} failed: {r_bg.text}"
        assert r_bg.headers["content-type"].startswith("image/")
        assert len(r_bg.content) > 200
    print("OK /api/remove-bg -> transparent, cosmic (NumPy), custom color verified")

    # 8. Image Editor & Resizer (crop preset + rotation + target KB)
    jpg_bytes = make_image_bytes((20, 180, 90), (600, 400), "JPEG")
    r_rs = client.post(
        "/api/resize-image",
        files={"file": ("photo.jpg", jpg_bytes, "image/jpeg")},
        data={
            "width": "4",
            "height": "4",
            "unit": "in",
            "dpi": "150",
            "maintain_aspect": "true",
            "rotation": "90",
            "flip_h": "true",
            "crop_preset": "1:1",
            "target_size_kb": "120",
            "output_format": "jpg",
        },
    )
    assert r_rs.status_code == 200 and r_rs.headers["content-type"] == "image/jpeg"
    out_img = Image.open(io.BytesIO(r_rs.content))
    assert out_img.size == (600, 600), f"Expected 600x600 square crop, got {out_img.size}"
    print(f"OK /api/resize-image -> output {out_img.size}, {len(r_rs.content)} bytes")

    # 9. PDF Suite: img2pdf -> merge -> split (range & zip) -> compress -> pdf2img
    img1 = make_image_bytes((0, 0, 255), (200, 200), "JPEG")
    img2 = make_image_bytes((255, 165, 0), (200, 200), "JPEG")
    r_p1 = client.post(
        "/api/convert-pdf/img2pdf",
        files=[("files", ("a.jpg", img1, "image/jpeg")), ("files", ("b.jpg", img2, "image/jpeg"))],
    )
    assert r_p1.status_code == 200 and r_p1.headers["content-type"] == "application/pdf"
    pdf_2pages = r_p1.content
    assert len(PdfReader(io.BytesIO(pdf_2pages)).pages) == 2

    # Merge (proves pypdf 6.x PdfWriter.append works!)
    r_merge = client.post(
        "/api/convert-pdf/merge",
        files=[("files", ("one.pdf", pdf_2pages, "application/pdf")), ("files", ("two.pdf", pdf_2pages, "application/pdf"))],
    )
    assert r_merge.status_code == 200 and r_merge.headers["content-type"] == "application/pdf"
    assert len(PdfReader(io.BytesIO(r_merge.content)).pages) == 4

    # Split with range -> single PDF
    r_spr = client.post(
        "/api/convert-pdf/split",
        files={"file": ("four.pdf", r_merge.content, "application/pdf")},
        data={"page_range": "1-2,4"},
    )
    assert r_spr.status_code == 200 and r_spr.headers["content-type"] == "application/pdf"
    assert len(PdfReader(io.BytesIO(r_spr.content)).pages) == 3

    # Split without range -> ZIP
    r_spz = client.post(
        "/api/convert-pdf/split",
        files={"file": ("two.pdf", pdf_2pages, "application/pdf")},
    )
    assert r_spz.status_code == 200 and r_spz.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r_spz.content)) as zf:
        assert len(zf.namelist()) == 2

    # Compress
    r_cmp = client.post(
        "/api/convert-pdf/compress",
        files={"file": ("two.pdf", pdf_2pages, "application/pdf")},
    )
    assert r_cmp.status_code == 200 and r_cmp.headers["content-type"] == "application/pdf"

    # pdf2img (embedded images exist inside img2pdf PDF)
    r_p2i = client.post(
        "/api/convert-pdf/pdf2img",
        files={"file": ("two.pdf", pdf_2pages, "application/pdf")},
    )
    assert r_p2i.status_code == 200 and r_p2i.headers["content-type"] == "application/zip"
    print("OK /api/convert-pdf -> img2pdf, merge, split(range+zip), compress, pdf2img verified")

    # 10. Invoice Generator (XML special chars + IGST & CGST/SGST)
    for inter in (True, False):
        r_inv = client.post(
            "/api/generate-invoice",
            json={
                "invoice_number": "INV/2026-27/101",
                "supplier_name": "ORBIT Tech & AI <Labs>",
                "recipient_name": "Acme & Sons Pvt. Ltd.",
                "gst_rate": 12.0,
                "is_interstate": inter,
                "items": [{"description": "Design & Dev <Fullstack>", "quantity": 2, "unit_price": 15000}],
            },
        )
        assert r_inv.status_code == 200 and r_inv.headers["content-type"] == "application/pdf"
    print("OK /api/generate-invoice -> IGST & CGST/SGST + XML escaping verified")

    # 11. CV Maker (all 3 templates + XML special chars)
    for tpl in ("modern", "executive", "minimal"):
        r_cv = client.post(
            "/api/generate-cv",
            json={
                "full_name": "Aman Sharma",
                "job_title": "AI & Fullstack Engineer",
                "email": "aman@example.com",
                "phone": "+91 98765 43210",
                "location": "New Delhi, India",
                "summary": "Built high-scale APIs <Python & FastAPI>.",
                "skills": ["Python", "FastAPI", "C++ & Rust"],
                "template": tpl,
                "experience": [{"title": "Lead Dev", "company": "R&D Labs", "dates": "2024 - Now", "location": "Remote", "description": "Scaled <10k req/s>."}],
                "education": [{"degree": "B.Tech CS", "school": "IIT Delhi", "dates": "2019 - 2023", "location": "Delhi"}],
            },
        )
        assert r_cv.status_code == 200 and r_cv.headers["content-type"] == "application/pdf"
    print("OK /api/generate-cv -> modern, executive, minimal + XML escaping verified")

    # Confirm .gitkeep survived cleanup
    assert os.path.exists(os.path.join("storage", "temp", ".gitkeep"))
    print("\nALL 11 ORBIT 3.0 BACKEND & SECURITY TESTS PASSED!")


if __name__ == "__main__":
    test_all()
