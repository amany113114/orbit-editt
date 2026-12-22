# ORBIT 3.0 — Complete Deployment Guide (Render + Netlify + Cloudflare Pages)

## Architecture
- **Frontend (Static Hosting)**: Deploy `orbit_netlify_deploy.zip` to **Netlify** OR `orbit_cloudflare_public.zip` to **Cloudflare Pages**.
- **Backend API Engine (Python + FFmpeg + Deno)**: Deploy `orbit_render_backend.zip` (or push repo to GitHub) to **Render** (or Railway / Fly.io / Docker).
- **Connect Them**: Open your live Netlify/Cloudflare site → click **BACKEND PROXY** in the header → paste your Render URL (e.g. `https://orbit-backend-engine.onrender.com`) → click **Save & Connect**.

---

## 1. Deploy Backend on Render (FFmpeg + Deno + yt-dlp[default])

1. Extract `orbit_render_backend.zip` and push it to a GitHub repository (or upload via Render Blueprint).
2. In **Render Dashboard** → **New +** → **Blueprint** (or **Web Service**):
   - **Environment**: `Python 3` (or `Docker` using the included `Dockerfile`)
   - **Build Command**: `./render-build.sh`
   - **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path**: `/api/health`
3. Optional Environment Variables (in Render → Environment) to bypass YouTube/Instagram bot checks:
   - `YT_COOKIES_CONTENT`: Paste your Netscape-format `cookies.txt` text (enables cookie-compatible clients automatically).
   - `YT_PO_TOKEN`: Optional YouTube PO Token.
   - `INSTAGRAM_COOKIE`: Optional Instagram `sessionid` cookie.
   - `YT_PROXY`: Optional outbound proxy URL.
   - `CORS_ORIGINS`: `*` (default) or your exact frontend URLs (e.g. `https://orbiteditt.netlify.app,https://your-site.pages.dev`).
4. After deploy, open `https://<your-render-url>/api/health` and confirm:
   - `"status": "online"`
   - `"ffmpeg_available": true`
   - `"deno_available": true`
   - `"yt_dlp_version": "2026.x.x"`

---

## 2. Deploy Frontend on Netlify

1. Go to **https://app.netlify.com/drop** (or your site's **Deploys** tab).
2. Drag and drop **`orbit_netlify_deploy.zip`** directly (`index.html`, `_redirects`, `_headers`, `netlify.toml`, `css/`, `js/` are all at the root level — zero 404 errors).
3. Open your live site, click **BACKEND PROXY** in the top bar, paste your Render URL, and click **Save & Connect**.

---

## 3. Deploy Frontend on Cloudflare Pages

1. Go to **Cloudflare Dashboard** → **Workers & Pages** → **Create** → **Pages** → **Upload Assets**.
2. Drag and drop **`orbit_cloudflare_public.zip`** (or extract and run `npx wrangler pages deploy . --project-name orbit-suite`).
3. Open your `*.pages.dev` URL, click **BACKEND PROXY** in the top bar, paste your Render URL, and click **Save & Connect**.

> Note: Even without a backend connected, the **AI BG Remover (MediaPipe client AI)**, **Image Editor & Resizer**, **PDF Suite (Images→PDF, Merge, Split, Compress, PDF→Images)**, **GST Invoice Generator**, and **CV Maker** all work directly in the browser!
