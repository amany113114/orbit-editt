/* ==========================================================================
   ORBIT 3.0 MAIN APPLICATION CONTROLLER
   ========================================================================== */

window.orbitEscapeHtml = function (str) {
    return String(str ?? "").replace(/[&<>"']/g, (c) => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
    }[c]));
};

window.orbitGetBackendUrl = function () {
    if (window.ORBIT_BACKEND_URL) return String(window.ORBIT_BACKEND_URL).replace(/\/+$/, "");
    try {
        const stored = localStorage.getItem("orbit_backend_url");
        if (stored && stored.trim()) return stored.trim().replace(/\/+$/, "");
    } catch (e) {}
    return "";
};

window.orbitApiUrl = function (path) {
    const cleanPath = path.startsWith("/") ? path : `/${path}`;
    const base = window.orbitGetBackendUrl();
    return base ? `${base}${cleanPath}` : cleanPath;
};

function isLocalHost() {
    const h = window.location.hostname;
    return h === "localhost" || h === "127.0.0.1" || h === "::1";
}

function hasBackendConfigured() {
    return Boolean(window.orbitGetBackendUrl()) || isLocalHost();
}

function showToast(message, type = "success") {
    const container = document.getElementById("toast-container");
    if (!container) return;

    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    const iconSvg =
        type === "error"
            ? '<circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line>'
            : type === "info"
                ? '<circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line>'
                : '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline>';

    toast.innerHTML = `<svg viewBox="0 0 24 24" width="20" height="20" stroke="currentColor" stroke-width="2" fill="none">${iconSvg}</svg>`;
    const span = document.createElement("span");
    span.textContent = String(message ?? "");
    toast.appendChild(span);

    container.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = "0";
        toast.style.transform = "translateX(50px)";
        setTimeout(() => toast.remove(), 300);
    }, 4500);
}

function saveBlobDownload(blob, filename) {
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = blobUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(blobUrl), 15000);
}

function formatFileSize(bytes) {
    if (!bytes || bytes <= 0) return "0 Bytes";
    const k = 1024;
    const sizes = ["Bytes", "KB", "MB", "GB"];
    const i = Math.min(sizes.length - 1, Math.floor(Math.log(bytes) / Math.log(k)));
    return `${parseFloat((bytes / Math.pow(k, i)).toFixed(2))} ${sizes[i]}`;
}

function safeFileStem(name, fallback = "file") {
    const base = String(name || fallback).split(/[\\/]/).pop() || fallback;
    const stem = base.includes(".") ? base.slice(0, base.lastIndexOf(".")) : base;
    return stem.replace(/[^A-Za-z0-9_-]+/g, "_").replace(/^_+|_+$/g, "") || fallback;
}

document.addEventListener("DOMContentLoaded", () => {
    // --------------------------------------------------
    // Tab Navigation
    // --------------------------------------------------
    const tabs = document.querySelectorAll(".tool-tab");
    const views = document.querySelectorAll(".tool-view");

    tabs.forEach((tab) => {
        tab.addEventListener("click", () => {
            const target = tab.getAttribute("data-tool");
            tabs.forEach((t) => t.classList.remove("active"));
            views.forEach((v) => v.classList.remove("active"));
            tab.classList.add("active");
            const targetView = document.getElementById(`view-${target}`);
            if (targetView) targetView.classList.add("active");
        });
    });

    // --------------------------------------------------
    // System Storage Monitor & Manual Cleanup
    // --------------------------------------------------
    async function updateStorageStats() {
        const textEl = document.getElementById("storage-status-text");
        if (!hasBackendConfigured()) {
            if (textEl) textEl.textContent = "Browser Engine Ready (Connect Proxy)";
            return;
        }
        try {
            const res = await fetch(window.orbitApiUrl("/api/system/storage"), { signal: AbortSignal.timeout(6000) });
            if (res.ok && (res.headers.get("content-type") || "").includes("application/json")) {
                const data = await res.json();
                if (data.success && textEl) {
                    textEl.textContent = `${data.temp_size_mb} MB Temp (${data.temp_files_count} files)`;
                    return;
                }
            }
            if (textEl) textEl.textContent = "Browser Engine Ready";
        } catch (e) {
            if (textEl) textEl.textContent = "Browser Engine Ready";
        }
    }
    updateStorageStats();
    setInterval(updateStorageStats, 45000);

    const cleanupBtn = document.getElementById("btn-manual-cleanup");
    if (cleanupBtn) {
        cleanupBtn.addEventListener("click", async () => {
            const icon = cleanupBtn.querySelector(".purge-spin-icon");
            if (icon) icon.style.transform = "rotate(360deg)";
            try {
                if (hasBackendConfigured()) {
                    const res = await fetch(window.orbitApiUrl("/api/system/cleanup"), {
                        method: "POST",
                        signal: AbortSignal.timeout(8000),
                    });
                    if (res.ok) {
                        const data = await res.json();
                        showToast(data.message || "Temporary cache purged!", "success");
                    } else {
                        showToast("ORBIT Engine cache is clean.", "success");
                    }
                } else {
                    showToast("Browser cache is clean. Connect backend proxy for server tools.", "info");
                }
            } catch (e) {
                showToast("ORBIT browser cache refreshed.", "info");
            } finally {
                updateStorageStats();
                setTimeout(() => { if (icon) icon.style.transform = "none"; }, 600);
            }
        });
    }

    // --------------------------------------------------
    // Dedicated Backend Proxy & Optional Media API Config
    // --------------------------------------------------
    function getMediaApiConfig() {
        try {
            return {
                url: (localStorage.getItem("orbit_media_api_url") || "").trim().replace(/\/+$/, ""),
                key: (localStorage.getItem("orbit_media_api_key") || "").trim(),
            };
        } catch (e) {
            return { url: "", key: "" };
        }
    }

    const btnBackendSettings = document.getElementById("btn-backend-settings");
    const backendModal = document.getElementById("backend-modal");
    const btnCloseBackendModal = document.getElementById("btn-close-backend-modal");
    const backendUrlInput = document.getElementById("backend-url-input");
    const mediaApiUrlInput = document.getElementById("media-api-url-input");
    const mediaApiKeyInput = document.getElementById("media-api-key-input");
    const btnSaveBackend = document.getElementById("btn-save-backend");
    const btnResetBackend = document.getElementById("btn-reset-backend");
    const backendFeedback = document.getElementById("backend-test-feedback");
    const backendBadge = document.getElementById("backend-status-badge");
    const diagBox = document.getElementById("backend-diagnostics-box");

    function updateBackendBadge(state) {
        if (!backendBadge) return;
        const current = window.orbitGetBackendUrl();
        if (state === "online" || (state !== "offline" && current)) {
            backendBadge.textContent = "PROXY ONLINE";
            backendBadge.style.color = "#00FF9D";
        } else if (state === "offline") {
            backendBadge.textContent = "PROXY OFFLINE";
            backendBadge.style.color = "#FF6B6B";
        } else if (isLocalHost()) {
            backendBadge.textContent = "LOCAL ENGINE";
            backendBadge.style.color = "var(--primary-cyan)";
        } else {
            backendBadge.textContent = "CONNECT PROXY";
            backendBadge.style.color = "#FFD166";
        }
    }

    function renderDiagnostics(data) {
        if (!diagBox) return;
        const r = data?.runtime || {};
        const ok = (b) => (b ? "✅ Ready" : "⚠️ Missing");
        const opt = (b) => (b ? "✅ Configured" : "— Optional");
        diagBox.innerHTML = "";
        const lines = [
            `Engine: ORBIT v${data.version || "3.0.0"} (${data.status || "online"})`,
            `FFmpeg: ${ok(r.ffmpeg_available)}   |   Deno JS: ${ok(r.deno_available)}   |   Node: ${ok(r.node_available)}`,
            `yt-dlp: ${r.yt_dlp_version || "n/a"}   |   pypdf: ${r.pypdf_version || "n/a"}   |   Pillow: ${r.pillow_version || "n/a"}`,
            `YT Cookies: ${opt(r.cookies_configured)}   |   PO Token: ${opt(r.po_token_configured)}   |   IG Cookie: ${opt(r.instagram_cookie_configured)}`,
        ];
        lines.forEach((line) => {
            const div = document.createElement("div");
            div.textContent = line;
            diagBox.appendChild(div);
        });
        diagBox.style.display = "block";
    }

    async function probeBackendHealth(showDiag = false) {
        if (!hasBackendConfigured()) {
            updateBackendBadge("unset");
            return false;
        }
        try {
            const res = await fetch(window.orbitApiUrl("/api/health"), { signal: AbortSignal.timeout(10000) });
            if (res.ok && (res.headers.get("content-type") || "").includes("application/json")) {
                const data = await res.json();
                updateBackendBadge("online");
                if (showDiag) renderDiagnostics(data);
                return data;
            }
        } catch (e) {}
        if (window.orbitGetBackendUrl()) updateBackendBadge("offline");
        return false;
    }
    probeBackendHealth(false);

    if (btnBackendSettings && backendModal) {
        btnBackendSettings.addEventListener("click", async () => {
            backendUrlInput.value = window.orbitGetBackendUrl();
            const mCfg = getMediaApiConfig();
            if (mediaApiUrlInput) mediaApiUrlInput.value = mCfg.url;
            if (mediaApiKeyInput) mediaApiKeyInput.value = mCfg.key;
            if (diagBox) diagBox.style.display = "none";
            backendFeedback.textContent = "Paste your Render / Railway / local backend URL.";
            backendFeedback.style.color = "var(--text-dim)";
            backendModal.style.display = "flex";
            if (hasBackendConfigured()) {
                const info = await probeBackendHealth(true);
                if (info) {
                    backendFeedback.textContent = "✅ Connected to live ORBIT Backend Engine!";
                    backendFeedback.style.color = "#00FF9D";
                }
            }
        });

        backendModal.addEventListener("click", (e) => {
            if (e.target === backendModal) backendModal.style.display = "none";
        });
        btnCloseBackendModal?.addEventListener("click", () => { backendModal.style.display = "none"; });

        btnResetBackend?.addEventListener("click", () => {
            localStorage.removeItem("orbit_backend_url");
            localStorage.removeItem("orbit_media_api_url");
            localStorage.removeItem("orbit_media_api_key");
            backendUrlInput.value = "";
            if (mediaApiUrlInput) mediaApiUrlInput.value = "";
            if (mediaApiKeyInput) mediaApiKeyInput.value = "";
            if (diagBox) diagBox.style.display = "none";
            updateBackendBadge("unset");
            updateStorageStats();
            showToast("Backend settings reset.", "info");
            backendModal.style.display = "none";
        });

        btnSaveBackend?.addEventListener("click", async () => {
            const inputUrl = backendUrlInput.value.trim().replace(/\/+$/, "");
            if (inputUrl && !/^https?:\/\//i.test(inputUrl)) {
                backendFeedback.textContent = "URL must start with https:// or http://";
                backendFeedback.style.color = "#FF6B6B";
                return;
            }
            const mediaUrl = (mediaApiUrlInput?.value || "").trim().replace(/\/+$/, "");
            const mediaKey = (mediaApiKeyInput?.value || "").trim();
            if (mediaUrl) localStorage.setItem("orbit_media_api_url", mediaUrl);
            else localStorage.removeItem("orbit_media_api_url");
            if (mediaKey) localStorage.setItem("orbit_media_api_key", mediaKey);
            else localStorage.removeItem("orbit_media_api_key");

            btnSaveBackend.disabled = true;
            backendFeedback.textContent = "Testing connection (Render free tier may take ~20s to wake)...";
            backendFeedback.style.color = "var(--primary-cyan)";

            try {
                const healthUrl = inputUrl ? `${inputUrl}/api/health` : "/api/health";
                const res = await fetch(healthUrl, { signal: AbortSignal.timeout(25000) });
                if (res.ok && (res.headers.get("content-type") || "").includes("application/json")) {
                    const data = await res.json();
                    if (inputUrl) localStorage.setItem("orbit_backend_url", inputUrl);
                    else localStorage.removeItem("orbit_backend_url");
                    renderDiagnostics(data);
                    updateBackendBadge("online");
                    updateStorageStats();
                    backendFeedback.textContent = "✅ Connected successfully!";
                    backendFeedback.style.color = "#00FF9D";
                    showToast("ORBIT Backend Engine connected!", "success");
                    btnSaveBackend.disabled = false;
                    return;
                }
                backendFeedback.textContent = `⚠️ Endpoint returned HTTP ${res.status}. URL saved.`;
                backendFeedback.style.color = "#FFD166";
            } catch (e) {
                backendFeedback.textContent = "⚠️ Could not reach endpoint (CORS, wrong URL, or sleeping). URL saved.";
                backendFeedback.style.color = "#FF9900";
            }
            if (inputUrl) localStorage.setItem("orbit_backend_url", inputUrl);
            else localStorage.removeItem("orbit_backend_url");
            updateBackendBadge("offline");
            btnSaveBackend.disabled = false;
        });
    }

    // ----------------------------------------------------------------
    // Honest Download Helpers (NO fake success / NO double-proxying)
    // ----------------------------------------------------------------
    async function downloadFromBackendEndpoint(endpointUrl, filename) {
        try {
            const res = await fetch(endpointUrl, { signal: AbortSignal.timeout(120000) });
            const ctype = (res.headers.get("content-type") || "").toLowerCase();
            if (!res.ok) {
                let msg = `Server returned HTTP ${res.status}`;
                if (ctype.includes("application/json")) {
                    const errJson = await res.json().catch(() => null);
                    if (errJson?.detail) msg = errJson.detail;
                }
                return { ok: false, error: msg };
            }
            if (ctype.includes("text/html") || ctype.includes("application/json")) {
                return { ok: false, error: "Backend returned an invalid file response." };
            }
            const blob = await res.blob();
            if (!blob || blob.size < 256) {
                return { ok: false, error: "Downloaded file was empty or incomplete." };
            }
            saveBlobDownload(blob, filename);
            return { ok: true, size: blob.size };
        } catch (err) {
            return { ok: false, error: err?.name === "TimeoutError" ? "Download timed out on server." : "Could not reach backend server." };
        }
    }

    async function downloadExternalStream(streamUrl, filename) {
        if (!streamUrl) return { ok: false, error: "Missing stream URL." };
        // 1. Direct CORS blob fetch
        try {
            const res = await fetch(streamUrl, { mode: "cors", signal: AbortSignal.timeout(45000) });
            const ctype = (res.headers.get("content-type") || "").toLowerCase();
            if (res.ok && !ctype.includes("text/html")) {
                const blob = await res.blob();
                if (blob && blob.size > 1024) {
                    saveBlobDownload(blob, filename);
                    return { ok: true, size: blob.size };
                }
            }
        } catch (e) {}

        // 2. Backend /api/stream-proxy fallback (only when backend is available)
        if (hasBackendConfigured()) {
            const proxyUrl = window.orbitApiUrl(
                `/api/stream-proxy?url=${encodeURIComponent(streamUrl)}&filename=${encodeURIComponent(filename)}`
            );
            return await downloadFromBackendEndpoint(proxyUrl, filename);
        }

        return { ok: false, error: "Direct browser download blocked by CORS. Connect your ORBIT Backend Proxy." };
    }

    async function tryCustomMediaApi(cleanUrl, options) {
        const cfg = getMediaApiConfig();
        if (!cfg.url) return { ok: false, error: "No custom media API configured." };
        try {
            const headers = { Accept: "application/json", "Content-Type": "application/json" };
            if (cfg.key) headers.Authorization = cfg.key.includes(" ") ? cfg.key : `Api-Key ${cfg.key}`;
            // Clean Cobalt v10 request schema
            const body = {
                url: cleanUrl,
                videoQuality: options.videoQuality || "720",
                downloadMode: options.isAudio ? "audio" : "auto",
                audioFormat: options.audioFormat || "mp3",
                filenameStyle: "pretty",
            };
            const res = await fetch(cfg.url, {
                method: "POST",
                headers,
                body: JSON.stringify(body),
                signal: AbortSignal.timeout(15000),
            });
            if (!res.ok) return { ok: false, error: `Custom media API returned HTTP ${res.status}.` };
            const data = await res.json();
            const streamUrl = data.url || (Array.isArray(data.picker) && data.picker[0]?.url);
            if (streamUrl) return { ok: true, url: streamUrl };
            return { ok: false, error: data.error?.code || "Custom media API did not return a stream URL." };
        } catch (e) {
            return { ok: false, error: "Custom media API could not be reached." };
        }
    }

    function showMediaErrorBanner(containerId, boxId, title, detail, accentColor) {
        const box = document.getElementById(boxId);
        if (!box) return;
        let el = document.getElementById(containerId);
        if (!el) {
            el = document.createElement("div");
            el.id = containerId;
            box.appendChild(el);
        }
        el.style.cssText = `margin-top:1rem;padding:1rem;background:rgba(255,107,107,0.08);border-radius:12px;border:1px solid ${accentColor};font-size:0.88rem;text-align:center;`;
        el.innerHTML = "";
        const p1 = document.createElement("p");
        p1.style.cssText = "margin:0 0 0.4rem;color:var(--text-main);font-weight:700;";
        p1.textContent = title;
        const p2 = document.createElement("p");
        p2.style.cssText = "font-size:0.83rem;color:var(--text-muted);margin:0 0 0.75rem;";
        p2.textContent = detail;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.textContent = "⚙️ Open Backend Proxy Settings";
        btn.style.cssText = "padding:0.45rem 1rem;border-radius:8px;background:var(--primary-cyan);color:#070B19;font-weight:700;border:none;cursor:pointer;font-size:0.84rem;";
        btn.addEventListener("click", () => document.getElementById("btn-backend-settings")?.click());
        el.appendChild(p1);
        el.appendChild(p2);
        el.appendChild(btn);
        el.style.display = "block";
    }

    function extractYouTubeId(rawUrl) {
        try {
            const u = new URL(rawUrl.trim());
            const host = u.hostname.toLowerCase();
            if (host.includes("youtu.be")) {
                return u.pathname.replace(/^\/+/, "").split("/")[0] || null;
            }
            if (host.includes("youtube.com") || host.includes("youtube-nocookie.com")) {
                const v = u.searchParams.get("v");
                if (v) return v;
                const m = u.pathname.match(/\/(?:shorts|live|embed|v)\/([A-Za-z0-9_-]{6,20})/);
                if (m) return m[1];
            }
        } catch (e) {}
        const fallback = rawUrl.match(/(?:v=|youtu\.be\/|shorts\/|live\/|embed\/)([A-Za-z0-9_-]{6,20})/);
        return fallback ? fallback[1] : null;
    }

    // --------------------------------------------------
    // Tool 1: ORBIT Video & Audio Extractor
    // --------------------------------------------------
    const ytForm = document.getElementById("yt-fetch-form");
    const ytUrlInput = document.getElementById("yt-url-input");
    const ytResultBox = document.getElementById("yt-result-box");
    const ytLoadingBox = document.getElementById("yt-loading-box");
    const ytLoadingStatus = document.getElementById("yt-loading-status");
    const ytLoadingSubtext = document.getElementById("yt-loading-subtext");

    async function executeYouTubeDownload(cleanUrl, videoId, title, f, btn) {
        const originalHtml = btn.innerHTML;
        btn.disabled = true;
        btn.textContent = "⏳ Downloading...";
        const helpEl = document.getElementById("yt-manual-dl-help");
        if (helpEl) helpEl.style.display = "none";

        const stem = safeFileStem(title, "YouTube_Video");
        const filename = `ORBIT_${stem}_${f.quality.toUpperCase()}.${f.format}`;
        let lastError = "Connect your ORBIT Backend Proxy (Render) to download YouTube streams.";

        // Path A: Backend FFmpeg Merge Endpoint (preferred whenever backend is configured — guarantees full video + audio)
        if (hasBackendConfigured()) {
            btn.textContent = "⏳ Extracting & Merging...";
            showToast(`Preparing ${f.label} on ORBIT Engine...`, "info");
            const endpoint = window.orbitApiUrl(
                `/api/download-yt/file?url=${encodeURIComponent(cleanUrl)}&format=${encodeURIComponent(f.format)}&quality=${encodeURIComponent(f.quality)}`
            );
            const result = await downloadFromBackendEndpoint(endpoint, filename);
            if (result.ok) {
                showToast(`✅ Downloaded ${f.label} (${formatFileSize(result.size)})!`, "success");
                btn.disabled = false;
                btn.textContent = "✅ Downloaded!";
                setTimeout(() => { btn.innerHTML = originalHtml; }, 3500);
                return;
            }
            lastError = result.error;
        }

        // Path B: Direct progressive stream URL (only if it has audio and no merge required)
        if (f.downloadUrl && !f.requiresMerge) {
            btn.textContent = "⏳ Fetching Stream...";
            const extRes = await downloadExternalStream(f.downloadUrl, filename);
            if (extRes.ok) {
                showToast(`✅ Downloaded ${f.label} (${formatFileSize(extRes.size)})!`, "success");
                btn.disabled = false;
                btn.textContent = "✅ Downloaded!";
                setTimeout(() => { btn.innerHTML = originalHtml; }, 3500);
                return;
            }
            lastError = extRes.error;
        }

        // Path C: User-configured Media API (Cobalt v10 schema)
        const qualMap = { "1080p": "1080", "720p": "720", "480p": "480", "360p": "360", audio: "720", audio_m4a: "720" };
        const apiRes = await tryCustomMediaApi(cleanUrl, {
            videoQuality: qualMap[f.quality] || "720",
            isAudio: f.isAudio,
            audioFormat: f.format === "m4a" ? "ogg" : "mp3",
        });
        if (apiRes.ok) {
            const dlRes = await downloadExternalStream(apiRes.url, filename);
            if (dlRes.ok) {
                showToast(`✅ Downloaded ${f.label} (${formatFileSize(dlRes.size)})!`, "success");
                btn.disabled = false;
                btn.textContent = "✅ Downloaded!";
                setTimeout(() => { btn.innerHTML = originalHtml; }, 3500);
                return;
            }
            lastError = dlRes.error;
        }

        btn.disabled = false;
        btn.innerHTML = originalHtml;
        showToast(lastError, "error");
        showMediaErrorBanner(
            "yt-manual-dl-help",
            "yt-result-box",
            "⚡ YouTube Download Needs Live Backend Engine",
            lastError,
            "rgba(0,240,255,0.4)"
        );
    }

    if (ytForm) {
        ytForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const rawUrl = ytUrlInput.value.trim();
            const videoId = extractYouTubeId(rawUrl);
            if (!videoId) {
                showToast("Please enter a valid YouTube video, Shorts, or music URL.", "error");
                return;
            }

            const fetchBtn = document.getElementById("yt-fetch-btn");
            fetchBtn.disabled = true;
            fetchBtn.textContent = "⚡ SCANNING...";
            const oldHelp = document.getElementById("yt-manual-dl-help");
            if (oldHelp) oldHelp.style.display = "none";

            const cleanUrl = `https://www.youtube.com/watch?v=${videoId}`;

            if (ytLoadingBox) {
                ytLoadingBox.style.display = "flex";
                if (ytLoadingStatus) ytLoadingStatus.textContent = "⚡ Analyzing Video with ORBIT Engine...";
                if (ytLoadingSubtext) ytLoadingSubtext.textContent = "Resolving HD formats with FFmpeg merge & mobile client extractor";
            }
            if (ytResultBox) ytResultBox.style.display = "none";

            let videoTitle = `YouTube Video (${videoId})`;
            let videoAuthor = "YouTube Creator";
            let videoThumb = `https://img.youtube.com/vi/${videoId}/hqdefault.jpg`;
            let duration = "—";
            let views = "—";
            let backendFormats = null;
            let fallbackWarning = null;

            if (hasBackendConfigured()) {
                try {
                    const infoRes = await fetch(window.orbitApiUrl("/api/download-yt/info"), {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ url: cleanUrl }),
                        signal: AbortSignal.timeout(25000),
                    });
                    if (infoRes.ok && (infoRes.headers.get("content-type") || "").includes("application/json")) {
                        const infoData = await infoRes.json();
                        if (infoData.title) videoTitle = infoData.title;
                        if (infoData.author) videoAuthor = infoData.author;
                        if (infoData.thumbnail) videoThumb = infoData.thumbnail;
                        if (infoData.duration) duration = infoData.duration;
                        if (infoData.views) views = infoData.views;
                        if (Array.isArray(infoData.formats)) backendFormats = infoData.formats;
                        if (infoData.fallback && infoData.error) fallbackWarning = infoData.error;
                    }
                } catch (err) {
                    fallbackWarning = "Could not reach backend proxy. Check Proxy Settings or wake your Render service.";
                }
            } else {
                fallbackWarning = "No backend proxy connected yet. Click 'CONNECT PROXY' in the header to link your Render URL for downloads.";
            }

            // oEmbed fallback for instant real title & thumbnail
            if (videoTitle === `YouTube Video (${videoId})`) {
                try {
                    const oRes = await fetch(`https://www.youtube.com/oembed?url=${encodeURIComponent(cleanUrl)}&format=json`);
                    if (oRes.ok) {
                        const oData = await oRes.json();
                        if (oData.title) videoTitle = oData.title;
                        if (oData.author_name) videoAuthor = oData.author_name;
                        if (oData.thumbnail_url) videoThumb = oData.thumbnail_url;
                    }
                } catch (oe) {}
            }

            document.getElementById("yt-title").textContent = videoTitle;
            document.getElementById("yt-author").textContent = videoAuthor;
            document.getElementById("yt-thumb").src = videoThumb;
            const durEl = document.getElementById("yt-duration-badge");
            if (durEl) durEl.textContent = duration;
            const viewsEl = document.getElementById("yt-views-badge");
            if (viewsEl) viewsEl.textContent = views !== "—" ? `👁️ ${views} views` : "YouTube Video";

            const thumbBtn = document.getElementById("btn-dl-thumb");
            if (thumbBtn) {
                thumbBtn.onclick = async () => {
                    showToast("Downloading HD thumbnail...", "info");
                    const hdUrl = `https://img.youtube.com/vi/${videoId}/maxresdefault.jpg`;
                    const res = await downloadExternalStream(hdUrl, `ORBIT_Thumbnail_${videoId}.jpg`);
                    if (!res.ok) {
                        const fb = await downloadExternalStream(videoThumb, `ORBIT_Thumbnail_${videoId}.jpg`);
                        if (!fb.ok) showToast(fb.error, "error");
                        else showToast("Thumbnail downloaded!", "success");
                    } else {
                        showToast("HD Thumbnail downloaded!", "success");
                    }
                };
            }

            const previewPlayer = document.getElementById("yt-preview-player");
            if (previewPlayer) {
                previewPlayer.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(videoId)}`;
                previewPlayer.style.display = "block";
            }

            const tableEl = document.getElementById("yt-format-table");
            if (tableEl) {
                tableEl.innerHTML = "";
                const formats = [
                    { ext: "MP4", label: "1080p Full HD", isAudio: false, size: "FFmpeg Merged", format: "mp4", quality: "1080p" },
                    { ext: "MP4", label: "720p HD Quality", isAudio: false, size: "Optimal HD", format: "mp4", quality: "720p" },
                    { ext: "MP4", label: "480p Standard", isAudio: false, size: "Fast", format: "mp4", quality: "480p" },
                    { ext: "MP4", label: "360p Data Saver", isAudio: false, size: "Light", format: "mp4", quality: "360p" },
                    { ext: "MP3", label: "320kbps HD Audio", isAudio: true, size: "Audio Only", format: "mp3", quality: "audio" },
                    { ext: "M4A", label: "AAC Audio Stream", isAudio: true, size: "Direct AAC", format: "m4a", quality: "audio_m4a" },
                ].map((rowFmt) => {
                    const matched = backendFormats?.find((bf) => bf.quality === rowFmt.quality);
                    return {
                        ...rowFmt,
                        downloadUrl: matched?.downloadUrl || null,
                        requiresMerge: matched?.requiresMerge ?? !rowFmt.isAudio,
                        size: matched?.filesize ? formatFileSize(matched.filesize) : rowFmt.size,
                    };
                });

                formats.forEach((f) => {
                    const row = document.createElement("div");
                    row.className = "orbit-row";
                    const left = document.createElement("div");
                    left.className = "orbit-type";
                    const badge = document.createElement("span");
                    badge.className = `orbit-quality-badge ${f.isAudio ? "audio" : ""}`;
                    badge.textContent = f.ext;
                    const meta = document.createElement("div");
                    const strong = document.createElement("strong");
                    strong.style.cssText = "font-size:0.95rem; color:var(--text-main);";
                    strong.textContent = f.label;
                    const sz = document.createElement("span");
                    sz.style.cssText = "font-size:0.75rem; color:var(--text-muted); margin-left:0.5rem;";
                    sz.textContent = `(${f.size})`;
                    meta.append(strong, sz);
                    left.append(badge, meta);

                    const grp = document.createElement("div");
                    grp.className = "orbit-btn-group";
                    const dlBtn = document.createElement("button");
                    dlBtn.type = "button";
                    dlBtn.className = `orbit-action-btn ${f.isAudio ? "audio" : ""}`;
                    dlBtn.innerHTML = `<svg viewBox="0 0 24 24" width="16" height="16" stroke="currentColor" stroke-width="2.5" fill="none"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg><span>${f.isAudio ? `Download ${f.ext}` : "Download MP4"}</span>`;
                    dlBtn.addEventListener("click", () => executeYouTubeDownload(cleanUrl, videoId, videoTitle, f, dlBtn));
                    grp.appendChild(dlBtn);

                    row.append(left, grp);
                    tableEl.appendChild(row);
                });
            }

            if (ytLoadingBox) ytLoadingBox.style.display = "none";
            ytResultBox.style.display = "flex";
            if (fallbackWarning) {
                showMediaErrorBanner("yt-manual-dl-help", "yt-result-box", "⚠️ Extraction Notice", fallbackWarning, "rgba(255,209,102,0.5)");
                showToast("Metadata loaded. Check notice below before downloading.", "info");
            } else {
                showToast("Video ready! Choose a quality below to download.", "success");
            }
            fetchBtn.disabled = false;
            fetchBtn.textContent = "⚡ EXTRACT MEDIA";
        });
    }

    // --------------------------------------------------
    // Tool 2: ORBIT Reel & Short Video Extractor
    // --------------------------------------------------
    const reelForm = document.getElementById("reel-fetch-form");
    const reelUrlInput = document.getElementById("reel-url-input");
    const reelResultBox = document.getElementById("reel-result-box");
    const reelLoadingBox = document.getElementById("reel-loading-box");
    const reelLoadingStatus = document.getElementById("reel-loading-status");
    const platformChips = document.querySelectorAll(".platform-chip");

    platformChips.forEach((chip) => {
        chip.addEventListener("click", () => {
            platformChips.forEach((c) => c.classList.remove("active"));
            chip.classList.add("active");
            const plat = chip.getAttribute("data-platform");
            if (plat === "instagram") reelUrlInput.placeholder = "https://www.instagram.com/reel/...";
            else if (plat === "facebook") reelUrlInput.placeholder = "https://www.facebook.com/reel/...";
            else if (plat === "tiktok") reelUrlInput.placeholder = "https://www.tiktok.com/@.../video/...";
            else if (plat === "shorts") reelUrlInput.placeholder = "https://www.youtube.com/shorts/...";
            else reelUrlInput.placeholder = "https://www.instagram.com/reel/... or Facebook / TikTok / Shorts";
        });
    });

    function detectReelPlatform(url) {
        const u = url.toLowerCase();
        if (u.includes("instagram.com") || u.includes("instagr.am")) return "Instagram";
        if (u.includes("facebook.com") || u.includes("fb.watch") || u.includes("fb.com")) return "Facebook";
        if (u.includes("tiktok.com")) return "TikTok";
        if (u.includes("youtube.com/shorts") || u.includes("youtu.be")) return "YouTube Shorts";
        return "Reel";
    }

    function cleanReelUrlString(url) {
        const u = url.trim();
        if (u.includes("?") && (u.includes("instagram.com") || u.includes("tiktok.com") || u.includes("facebook.com"))) {
            return u.split("?")[0].replace(/\/+$/, "");
        }
        return u;
    }

    async function executeReelDownload(cleanUrl, platform, title, f, btn) {
        const originalHtml = btn.innerHTML;
        btn.disabled = true;
        btn.textContent = "⏳ Downloading...";
        const oldHelp = document.getElementById("reel-manual-dl-help");
        if (oldHelp) oldHelp.style.display = "none";

        const stem = safeFileStem(title, `${platform}_Reel`);
        const filename = `ORBIT_${platform}_${stem}_${f.quality.toUpperCase()}.${f.format}`;
        let lastError = `Connect your ORBIT Backend Proxy (Render) to download ${platform} Reels.`;

        if (f.downloadUrl) {
            btn.textContent = "⏳ Fetching Stream...";
            const res = await downloadExternalStream(f.downloadUrl, filename);
            if (res.ok) {
                showToast(`✅ Downloaded ${platform} Reel (${formatFileSize(res.size)})!`, "success");
                btn.disabled = false;
                btn.textContent = "✅ Downloaded!";
                setTimeout(() => { btn.innerHTML = originalHtml; }, 3500);
                return;
            }
            lastError = res.error;
        }

        if (hasBackendConfigured()) {
            btn.textContent = `⏳ Extracting ${platform} Reel...`;
            const endpoint = window.orbitApiUrl(
                `/api/download-reel/file?url=${encodeURIComponent(cleanUrl)}&format=${encodeURIComponent(f.format)}&quality=${encodeURIComponent(f.quality)}`
            );
            const res = await downloadFromBackendEndpoint(endpoint, filename);
            if (res.ok) {
                showToast(`✅ Downloaded ${platform} Reel (${formatFileSize(res.size)})!`, "success");
                btn.disabled = false;
                btn.textContent = "✅ Downloaded!";
                setTimeout(() => { btn.innerHTML = originalHtml; }, 3500);
                return;
            }
            lastError = res.error;
        }

        const apiRes = await tryCustomMediaApi(cleanUrl, {
            videoQuality: f.quality === "sd" ? "720" : "max",
            isAudio: f.isAudio,
            audioFormat: "mp3",
        });
        if (apiRes.ok) {
            const dlRes = await downloadExternalStream(apiRes.url, filename);
            if (dlRes.ok) {
                showToast(`✅ Downloaded ${platform} Reel (${formatFileSize(dlRes.size)})!`, "success");
                btn.disabled = false;
                btn.textContent = "✅ Downloaded!";
                setTimeout(() => { btn.innerHTML = originalHtml; }, 3500);
                return;
            }
            lastError = dlRes.error;
        }

        btn.disabled = false;
        btn.innerHTML = originalHtml;
        showToast(lastError, "error");
        showMediaErrorBanner(
            "reel-manual-dl-help",
            "reel-result-box",
            `⚡ ORBIT ${platform} Extraction Notice`,
            lastError,
            "rgba(255,0,128,0.45)"
        );
    }

    if (reelForm) {
        reelForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const rawUrl = reelUrlInput.value.trim();
            if (!/^https?:\/\//i.test(rawUrl)) {
                showToast("Please enter a valid http/https Reel URL.", "error");
                return;
            }

            const fetchBtn = document.getElementById("reel-fetch-btn");
            fetchBtn.disabled = true;
            fetchBtn.textContent = "⚡ SCANNING...";
            const oldHelp = document.getElementById("reel-manual-dl-help");
            if (oldHelp) oldHelp.style.display = "none";

            const platform = detectReelPlatform(rawUrl);
            const cleanUrl = cleanReelUrlString(rawUrl);

            if (reelLoadingBox) {
                reelLoadingBox.style.display = "flex";
                if (reelLoadingStatus) reelLoadingStatus.textContent = `⚡ Connecting to ${platform} Extractor...`;
            }
            if (reelResultBox) reelResultBox.style.display = "none";

            let reelTitle = `${platform} Reel`;
            let reelAuthor = `${platform} Creator`;
            let reelThumb = "";
            let duration = "—";
            let backendFormats = null;
            let fallbackWarning = null;

            if (hasBackendConfigured()) {
                try {
                    const infoRes = await fetch(window.orbitApiUrl("/api/download-reel/info"), {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ url: cleanUrl }),
                        signal: AbortSignal.timeout(25000),
                    });
                    if (infoRes.ok && (infoRes.headers.get("content-type") || "").includes("application/json")) {
                        const data = await infoRes.json();
                        if (data.title) reelTitle = data.title;
                        if (data.author) reelAuthor = data.author;
                        if (data.thumbnail) reelThumb = data.thumbnail;
                        if (data.duration) duration = data.duration;
                        if (Array.isArray(data.formats)) backendFormats = data.formats;
                        if (data.fallback && data.error) fallbackWarning = data.error;
                    }
                } catch (err) {
                    fallbackWarning = "Could not reach backend proxy. Check Proxy Settings.";
                }
            } else {
                fallbackWarning = "Connect your ORBIT Backend Proxy in the header to download Reels.";
            }

            document.getElementById("reel-title").textContent = reelTitle;
            document.getElementById("reel-author").textContent = reelAuthor;
            const thumbEl = document.getElementById("reel-thumb");
            if (thumbEl) {
                if (reelThumb) {
                    thumbEl.src = reelThumb;
                    thumbEl.style.display = "block";
                } else {
                    thumbEl.style.display = "none";
                }
            }
            document.getElementById("reel-platform-badge").textContent = platform;
            const durEl = document.getElementById("reel-duration-badge");
            if (durEl) durEl.textContent = `⏱️ ${duration}`;

            const thumbBtn = document.getElementById("btn-dl-reel-thumb");
            if (thumbBtn) {
                thumbBtn.style.display = reelThumb ? "inline-flex" : "none";
                thumbBtn.onclick = async () => {
                    const res = await downloadExternalStream(reelThumb, `ORBIT_${platform}_Cover.jpg`);
                    if (!res.ok) showToast(res.error, "error");
                    else showToast("Cover photo downloaded!", "success");
                };
            }

            const previewVideo = document.getElementById("reel-preview-video");
            const directPreviewUrl = backendFormats?.find((x) => x.quality === "hd")?.downloadUrl;
            if (previewVideo) {
                if (directPreviewUrl) {
                    previewVideo.src = directPreviewUrl;
                    previewVideo.style.display = "block";
                } else {
                    previewVideo.removeAttribute("src");
                    previewVideo.style.display = "none";
                }
            }

            const tableEl = document.getElementById("reel-format-table");
            if (tableEl) {
                tableEl.innerHTML = "";
                const formats = [
                    { ext: "MP4", label: `${platform} HD Video (1080p Original)`, isAudio: false, size: "Full HD", format: "mp4", quality: "hd" },
                    { ext: "MP4", label: `${platform} Standard Video (720p Fast)`, isAudio: false, size: "Fast", format: "mp4", quality: "sd" },
                    { ext: "MP3", label: `${platform} Original Sound / Audio`, isAudio: true, size: "320kbps MP3", format: "mp3", quality: "audio" },
                ].map((rowFmt) => ({
                    ...rowFmt,
                    downloadUrl: backendFormats?.find((bf) => bf.quality === rowFmt.quality)?.downloadUrl || null,
                }));

                formats.forEach((f) => {
                    const row = document.createElement("div");
                    row.className = "orbit-row";
                    const left = document.createElement("div");
                    left.className = "orbit-type";
                    const badge = document.createElement("span");
                    badge.className = `orbit-quality-badge ${f.isAudio ? "audio" : ""}`;
                    badge.textContent = f.ext;
                    const meta = document.createElement("div");
                    const strong = document.createElement("strong");
                    strong.style.cssText = "font-size:0.95rem; color:var(--text-main);";
                    strong.textContent = f.label;
                    const sz = document.createElement("span");
                    sz.style.cssText = "font-size:0.75rem; color:var(--text-muted); margin-left:0.5rem;";
                    sz.textContent = `(${f.size})`;
                    meta.append(strong, sz);
                    left.append(badge, meta);

                    const grp = document.createElement("div");
                    grp.className = "orbit-btn-group";
                    const dlBtn = document.createElement("button");
                    dlBtn.type = "button";
                    dlBtn.className = `orbit-action-btn reel-btn ${f.isAudio ? "audio" : ""}`;
                    dlBtn.innerHTML = `<svg viewBox="0 0 24 24" width="16" height="16" stroke="currentColor" stroke-width="2.5" fill="none"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg><span>${f.isAudio ? "Download MP3 Audio" : "Download MP4 Reel"}</span>`;
                    dlBtn.addEventListener("click", () => executeReelDownload(cleanUrl, platform, reelTitle, f, dlBtn));
                    grp.appendChild(dlBtn);

                    row.append(left, grp);
                    tableEl.appendChild(row);
                });
            }

            if (reelLoadingBox) reelLoadingBox.style.display = "none";
            reelResultBox.style.display = "flex";
            if (fallbackWarning) {
                showMediaErrorBanner("reel-manual-dl-help", "reel-result-box", `⚠️ ${platform} Notice`, fallbackWarning, "rgba(255,0,128,0.45)");
            } else {
                showToast(`${platform} Reel analyzed! Ready to download.`, "success");
            }
            fetchBtn.disabled = false;
            fetchBtn.textContent = "⚡ EXTRACT REEL";
        });
    }

    // --------------------------------------------------
    // Helper: Setup File Dropzones
    // --------------------------------------------------
    function setupDropzone(dzId, inputId, onFileSelected) {
        const dz = document.getElementById(dzId);
        const input = document.getElementById(inputId);
        if (!dz || !input) return;

        dz.addEventListener("click", (e) => {
            if (e.target.closest("button") || e.target.closest(".file-preview-card") || e.target.closest(".multi-preview-container")) return;
            input.click();
        });
        dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("drag-over"); });
        dz.addEventListener("dragleave", () => dz.classList.remove("drag-over"));
        dz.addEventListener("drop", (e) => {
            e.preventDefault();
            dz.classList.remove("drag-over");
            if (e.dataTransfer.files.length > 0) onFileSelected(e.dataTransfer.files);
        });
        input.addEventListener("change", () => {
            if (input.files.length > 0) onFileSelected(input.files);
        });
    }

    // --------------------------------------------------
    // Tool 3: ORBIT AI Background Isolation Studio
    // --------------------------------------------------
    let bgRemoverFile = null;
    let bgSourceImage = null;
    const bgCutoutCanvas = document.createElement("canvas");
    let bgCurrentMode = "transparent";
    let bgSelectedColor = "#FFFFFF";
    let bgSelectedPresetId = "office";
    let bgUserUploadedImg = null;
    let bgBlurAmount = 15;
    let selfieSegmentationModel = null;

    const PRESET_BACKDROPS = [
        { id: "office", name: "Executive Office", color1: "#1e293b", color2: "#0f172a", icon: "🏢" },
        { id: "galaxy", name: "ORBIT Cosmic", color1: "#070913", color2: "#7000FF", icon: "🌌" },
        { id: "studio", name: "Studio Spotlight", color1: "#334155", color2: "#0f172a", icon: "📸" },
        { id: "city", name: "Twilight Skyline", color1: "#0284c7", color2: "#1e1b4b", icon: "🏙️" },
        { id: "nature", name: "Tropical Forest", color1: "#059669", color2: "#064e3b", icon: "🌿" },
        { id: "sunset", name: "Golden Sunset", color1: "#f97316", color2: "#7c2d12", icon: "🌅" },
        { id: "loft", name: "Minimalist Loft", color1: "#e2e8f0", color2: "#94a3b8", icon: "☕" },
        { id: "cyber", name: "Cyberpunk Neon", color1: "#ff007a", color2: "#00f0ff", icon: "⚡" },
    ];

    function initMediaPipe() {
        if (typeof SelfieSegmentation !== "undefined" && !selfieSegmentationModel) {
            try {
                selfieSegmentationModel = new SelfieSegmentation({
                    locateFile: (file) => `https://cdn.jsdelivr.net/npm/@mediapipe/selfie_segmentation/${file}`,
                });
                selfieSegmentationModel.setOptions({ modelSelection: 1 });
            } catch (e) {
                console.warn("MediaPipe init skipped:", e);
            }
        }
    }
    initMediaPipe();

    const presetsContainer = document.getElementById("bg-presets-container");
    if (presetsContainer) {
        PRESET_BACKDROPS.forEach((p, idx) => {
            const card = document.createElement("div");
            card.className = `preset-card ${idx === 0 ? "active" : ""}`;
            card.style.background = `linear-gradient(135deg, ${p.color1}, ${p.color2})`;
            card.innerHTML = `<div style="font-size:1.8rem; text-align:center; padding-top:6px;">${p.icon}</div><div class="preset-label">${p.name}</div>`;
            card.onclick = () => {
                document.querySelectorAll(".preset-card").forEach((c) => c.classList.remove("active"));
                card.classList.add("active");
                bgSelectedPresetId = p.id;
                renderBgComposite();
            };
            presetsContainer.appendChild(card);
        });
    }

    document.querySelectorAll(".bg-nav-tab").forEach((tab) => {
        tab.addEventListener("click", () => {
            const targetTab = tab.getAttribute("data-bg-tab");
            document.querySelectorAll(".bg-nav-tab").forEach((t) => t.classList.remove("active"));
            document.querySelectorAll(".bg-tab-content").forEach((c) => c.classList.remove("active"));
            tab.classList.add("active");
            document.getElementById(`tab-content-${targetTab}`)?.classList.add("active");
            bgCurrentMode = targetTab;
            renderBgComposite();
        });
    });

    document.querySelectorAll(".color-swatch-btn").forEach((swatch) => {
        swatch.addEventListener("click", () => {
            document.querySelectorAll(".color-swatch-btn").forEach((s) => s.classList.remove("active"));
            swatch.classList.add("active");
            bgSelectedColor = swatch.getAttribute("data-color");
            const hexText = document.getElementById("bg-custom-hex-text");
            if (hexText) hexText.textContent = bgSelectedColor;
            renderBgComposite();
        });
    });

    document.getElementById("bg-custom-hex-picker")?.addEventListener("input", (e) => {
        bgSelectedColor = e.target.value;
        const hexText = document.getElementById("bg-custom-hex-text");
        if (hexText) hexText.textContent = bgSelectedColor;
        document.querySelectorAll(".color-swatch-btn").forEach((s) => s.classList.remove("active"));
        renderBgComposite();
    });

    document.getElementById("bg-user-upload-input")?.addEventListener("change", (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        const objUrl = URL.createObjectURL(file);
        const img = new Image();
        img.onload = () => {
            bgUserUploadedImg = img;
            renderBgComposite();
            URL.revokeObjectURL(objUrl);
            showToast("Custom background photo applied!", "success");
        };
        img.src = objUrl;
    });

    document.getElementById("bg-blur-range")?.addEventListener("input", (e) => {
        bgBlurAmount = parseInt(e.target.value, 10) || 15;
        const valEl = document.getElementById("bg-blur-val");
        if (valEl) valEl.textContent = `${bgBlurAmount} px`;
        renderBgComposite();
    });

    function renderBgComposite() {
        const outCanvas = document.getElementById("bg-interactive-canvas");
        if (!outCanvas || !bgCutoutCanvas.width || !bgCutoutCanvas.height) return;

        outCanvas.width = bgCutoutCanvas.width;
        outCanvas.height = bgCutoutCanvas.height;
        const ctx = outCanvas.getContext("2d");
        ctx.clearRect(0, 0, outCanvas.width, outCanvas.height);

        if (bgCurrentMode === "color") {
            ctx.fillStyle = bgSelectedColor;
            ctx.fillRect(0, 0, outCanvas.width, outCanvas.height);
        } else if (bgCurrentMode === "presets") {
            const preset = PRESET_BACKDROPS.find((p) => p.id === bgSelectedPresetId) || PRESET_BACKDROPS[0];
            const grad = ctx.createLinearGradient(0, 0, outCanvas.width, outCanvas.height);
            grad.addColorStop(0, preset.color1);
            grad.addColorStop(1, preset.color2);
            ctx.fillStyle = grad;
            ctx.fillRect(0, 0, outCanvas.width, outCanvas.height);

            const rad = ctx.createRadialGradient(
                outCanvas.width * 0.5, outCanvas.height * 0.35, 10,
                outCanvas.width * 0.5, outCanvas.height * 0.35, outCanvas.width * 0.7
            );
            rad.addColorStop(0, "rgba(255,255,255,0.2)");
            rad.addColorStop(1, "rgba(0,0,0,0)");
            ctx.fillStyle = rad;
            ctx.fillRect(0, 0, outCanvas.width, outCanvas.height);
        } else if (bgCurrentMode === "upload" && bgUserUploadedImg) {
            const scale = Math.max(outCanvas.width / bgUserUploadedImg.width, outCanvas.height / bgUserUploadedImg.height);
            const w = bgUserUploadedImg.width * scale;
            const h = bgUserUploadedImg.height * scale;
            ctx.drawImage(bgUserUploadedImg, (outCanvas.width - w) / 2, (outCanvas.height - h) / 2, w, h);
        } else if (bgCurrentMode === "blur" && bgSourceImage) {
            ctx.save();
            ctx.filter = `blur(${bgBlurAmount}px)`;
            ctx.drawImage(bgSourceImage, -10, -10, outCanvas.width + 20, outCanvas.height + 20);
            ctx.restore();
        }

        ctx.drawImage(bgCutoutCanvas, 0, 0);
    }

    async function processPersonSegmentation(file) {
        const objUrl = URL.createObjectURL(file);
        const img = new Image();
        img.src = objUrl;
        await new Promise((resolve, reject) => { img.onload = resolve; img.onerror = reject; });
        bgSourceImage = img;

        bgCutoutCanvas.width = img.naturalWidth || img.width;
        bgCutoutCanvas.height = img.naturalHeight || img.height;
        const cCtx = bgCutoutCanvas.getContext("2d");

        let mediaPipeSuccess = false;
        if (typeof SelfieSegmentation !== "undefined") {
            try {
                initMediaPipe();
                if (selfieSegmentationModel) {
                    const segPromise = new Promise((resolve, reject) => {
                        const t = setTimeout(() => reject(new Error("timeout")), 8000);
                        selfieSegmentationModel.onResults((results) => {
                            clearTimeout(t);
                            cCtx.clearRect(0, 0, bgCutoutCanvas.width, bgCutoutCanvas.height);
                            cCtx.drawImage(results.segmentationMask, 0, 0, bgCutoutCanvas.width, bgCutoutCanvas.height);
                            cCtx.globalCompositeOperation = "source-in";
                            cCtx.drawImage(img, 0, 0, bgCutoutCanvas.width, bgCutoutCanvas.height);
                            cCtx.globalCompositeOperation = "source-over";
                            mediaPipeSuccess = true;
                            resolve();
                        });
                    });
                    await selfieSegmentationModel.send({ image: img });
                    await segPromise;
                }
            } catch (err) {
                console.warn("MediaPipe fallback to saliency matting:", err);
            }
        }

        if (!mediaPipeSuccess) {
            cCtx.drawImage(img, 0, 0);
            const imgData = cCtx.getImageData(0, 0, bgCutoutCanvas.width, bgCutoutCanvas.height);
            const d = imgData.data;
            const w = bgCutoutCanvas.width;
            const h = bgCutoutCanvas.height;

            let borderR = 0, borderG = 0, borderB = 0, borderCount = 0;
            const marginX = Math.max(2, Math.floor(w * 0.08));
            const marginY = Math.max(2, Math.floor(h * 0.08));
            for (let y = 0; y < h; y += 4) {
                for (let x = 0; x < w; x += 4) {
                    if (x < marginX || x > w - marginX || y < marginY || y > h - marginY) {
                        const idx = (y * w + x) * 4;
                        borderR += d[idx]; borderG += d[idx + 1]; borderB += d[idx + 2];
                        borderCount++;
                    }
                }
            }
            borderR /= borderCount || 1; borderG /= borderCount || 1; borderB /= borderCount || 1;

            const cx = w / 2, cy = h * 0.52, maxDist = Math.sqrt((w / 2) ** 2 + (h / 2) ** 2);
            for (let i = 0; i < d.length; i += 4) {
                const px = (i / 4) % w, py = Math.floor(i / 4 / w);
                const distCenter = Math.sqrt((px - cx) ** 2 + (py - cy) ** 2) / maxDist;
                const colorDist = Math.sqrt((d[i] - borderR) ** 2 + (d[i + 1] - borderG) ** 2 + (d[i + 2] - borderB) ** 2);
                if (colorDist < 42 && distCenter > 0.35) {
                    d[i + 3] = Math.max(0, Math.floor(((colorDist - 15) / 27) * 255));
                }
            }
            cCtx.putImageData(imgData, 0, 0);
        }
    }

    setupDropzone("bg-dropzone", "bg-file-input", (files) => {
        bgRemoverFile = files[0];
        document.getElementById("bg-process-btn").disabled = false;
        const reader = new FileReader();
        reader.onload = (e) => {
            const thumb = document.getElementById("bg-file-thumb");
            if (thumb) thumb.src = e.target.result;
            const img = new Image();
            img.onload = () => {
                const dimEl = document.getElementById("bg-preview-dim");
                if (dimEl) dimEl.textContent = `${img.width} × ${img.height} px`;
            };
            img.src = e.target.result;
        };
        reader.readAsDataURL(bgRemoverFile);
        document.getElementById("bg-preview-name").textContent = bgRemoverFile.name;
        document.getElementById("bg-preview-size").textContent = formatFileSize(bgRemoverFile.size);
        document.getElementById("bg-dz-prompt").style.display = "none";
        document.getElementById("bg-file-preview-card").style.display = "flex";
    });

    document.getElementById("bg-remove-file-btn")?.addEventListener("click", (e) => {
        e.stopPropagation();
        bgRemoverFile = null;
        document.getElementById("bg-file-input").value = "";
        document.getElementById("bg-file-preview-card").style.display = "none";
        document.getElementById("bg-dz-prompt").style.display = "block";
        document.getElementById("bg-process-btn").disabled = true;
        document.getElementById("removebg-studio-box").style.display = "none";
    });

    document.getElementById("bg-remover-form")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!bgRemoverFile) return;

        const btn = document.getElementById("bg-process-btn");
        btn.disabled = true;
        btn.innerHTML = "<span>✨ AI Isolating Subject...</span>";

        try {
            let usedBackend = false;
            if (hasBackendConfigured()) {
                try {
                    const formData = new FormData();
                    formData.append("file", bgRemoverFile);
                    formData.append("bg_type", "transparent");
                    formData.append("sensitivity", "50");
                    const res = await fetch(window.orbitApiUrl("/api/remove-bg"), {
                        method: "POST",
                        body: formData,
                        signal: AbortSignal.timeout(45000),
                    });
                    if (res.ok && (res.headers.get("content-type") || "").includes("image/")) {
                        const blob = await res.blob();
                        const cutUrl = URL.createObjectURL(blob);
                        const cutImg = new Image();
                        cutImg.src = cutUrl;
                        await new Promise((r, rej) => { cutImg.onload = r; cutImg.onerror = rej; });

                        // Keep original source for DSLR blur mode
                        const srcUrl = URL.createObjectURL(bgRemoverFile);
                        const origImg = new Image();
                        origImg.src = srcUrl;
                        await new Promise((r) => { origImg.onload = r; origImg.onerror = r; });
                        bgSourceImage = origImg.complete ? origImg : cutImg;

                        bgCutoutCanvas.width = cutImg.width;
                        bgCutoutCanvas.height = cutImg.height;
                        const cCtx = bgCutoutCanvas.getContext("2d");
                        cCtx.clearRect(0, 0, cutImg.width, cutImg.height);
                        cCtx.drawImage(cutImg, 0, 0);
                        URL.revokeObjectURL(cutUrl);
                        usedBackend = true;
                    }
                } catch (be) {}
            }

            if (!usedBackend) {
                await processPersonSegmentation(bgRemoverFile);
            }

            renderBgComposite();
            document.getElementById("removebg-studio-box").style.display = "grid";
            showToast(usedBackend ? "Subject isolated via ORBIT AI Server!" : "Subject isolated in browser! Choose a backdrop.", "success");
        } catch (err) {
            console.error(err);
            showToast("Failed to process image background. Please try another photo.", "error");
        } finally {
            btn.disabled = false;
            btn.innerHTML = "<span>✨ REMOVE BACKGROUND (AI)</span>";
        }
    });

    document.getElementById("btn-download-png")?.addEventListener("click", () => {
        const outCanvas = document.getElementById("bg-interactive-canvas");
        if (!outCanvas || !outCanvas.width) return;
        outCanvas.toBlob((blob) => {
            if (!blob) return;
            saveBlobDownload(blob, `ORBIT_removebg_${bgCurrentMode}.png`);
            showToast("HD PNG cut-out downloaded!", "success");
        }, "image/png");
    });

    document.getElementById("btn-download-jpg")?.addEventListener("click", () => {
        const outCanvas = document.getElementById("bg-interactive-canvas");
        if (!outCanvas || !outCanvas.width) return;
        const temp = document.createElement("canvas");
        temp.width = outCanvas.width;
        temp.height = outCanvas.height;
        const tCtx = temp.getContext("2d");
        tCtx.fillStyle = "#FFFFFF";
        tCtx.fillRect(0, 0, temp.width, temp.height);
        tCtx.drawImage(outCanvas, 0, 0);
        temp.toBlob((blob) => {
            if (!blob) return;
            saveBlobDownload(blob, `ORBIT_backdrop_${bgCurrentMode}.jpg`);
            showToast("HD JPG photo downloaded!", "success");
        }, "image/jpeg", 0.95);
    });

    // --------------------------------------------------
    // Tool 4: Advanced Image Editor & Resizer
    // --------------------------------------------------
    let resizeFile = null;
    let resizeObjectUrl = null;
    let currentRotation = 0;
    let flipH = false;
    let flipV = false;

    function applyPreviewTransforms() {
        const thumb = document.getElementById("resize-file-thumb");
        if (thumb) {
            thumb.style.transform = `rotate(${currentRotation}deg) scaleX(${flipH ? -1 : 1}) scaleY(${flipV ? -1 : 1})`;
        }
    }

    function updateDimensionFields(w, h) {
        const unit = document.getElementById("resize-unit")?.value || "px";
        const dpi = parseFloat(document.getElementById("resize-dpi")?.value || 96);
        let displayW = w, displayH = h;
        if (unit === "in") { displayW = (w / dpi).toFixed(2); displayH = (h / dpi).toFixed(2); }
        else if (unit === "cm") { displayW = ((w / dpi) * 2.54).toFixed(2); displayH = ((h / dpi) * 2.54).toFixed(2); }
        document.getElementById("resize-width").value = displayW;
        document.getElementById("resize-height").value = displayH;
    }

    setupDropzone("resize-dropzone", "resize-file-input", (files) => {
        resizeFile = files[0];
        document.getElementById("resize-process-btn").disabled = false;
        currentRotation = 0; flipH = false; flipV = false;
        if (resizeObjectUrl) URL.revokeObjectURL(resizeObjectUrl);
        resizeObjectUrl = URL.createObjectURL(resizeFile);

        const thumb = document.getElementById("resize-file-thumb");
        if (thumb) { thumb.src = resizeObjectUrl; applyPreviewTransforms(); }
        const img = new Image();
        img.onload = () => {
            updateDimensionFields(img.width, img.height);
            document.getElementById("resize-preview-dim").textContent = `${img.width} × ${img.height} px`;
        };
        img.src = resizeObjectUrl;

        document.getElementById("resize-preview-name").textContent = resizeFile.name;
        document.getElementById("resize-preview-size").textContent = formatFileSize(resizeFile.size);
        document.getElementById("resize-dz-prompt").style.display = "none";
        document.getElementById("resize-file-preview-card").style.display = "flex";
    });

    document.getElementById("resize-remove-file-btn")?.addEventListener("click", (e) => {
        e.stopPropagation();
        resizeFile = null;
        if (resizeObjectUrl) { URL.revokeObjectURL(resizeObjectUrl); resizeObjectUrl = null; }
        document.getElementById("resize-file-input").value = "";
        document.getElementById("resize-file-preview-card").style.display = "none";
        document.getElementById("resize-dz-prompt").style.display = "block";
        document.getElementById("resize-process-btn").disabled = true;
    });

    ["resize-unit", "resize-dpi"].forEach((id) => {
        document.getElementById(id)?.addEventListener("change", () => {
            if (!resizeFile || !resizeObjectUrl) return;
            const img = new Image();
            img.onload = () => updateDimensionFields(img.width, img.height);
            img.src = resizeObjectUrl;
        });
    });

    document.getElementById("btn-rotate-90")?.addEventListener("click", () => {
        currentRotation = (currentRotation + 90) % 360;
        applyPreviewTransforms();
        showToast(`Rotation set to ${currentRotation}°`, "info");
    });
    document.getElementById("btn-rotate-180")?.addEventListener("click", () => {
        currentRotation = (currentRotation + 180) % 360;
        applyPreviewTransforms();
        showToast(`Rotation set to ${currentRotation}°`, "info");
    });
    document.getElementById("btn-flip-h")?.addEventListener("click", () => {
        flipH = !flipH;
        applyPreviewTransforms();
        showToast(`Horizontal Flip ${flipH ? "Enabled" : "Disabled"}`, "info");
    });
    document.getElementById("btn-flip-v")?.addEventListener("click", () => {
        flipV = !flipV;
        applyPreviewTransforms();
        showToast(`Vertical Flip ${flipV ? "Enabled" : "Disabled"}`, "info");
    });

    async function processClientImageEdit(file, widthVal, heightVal, unit, dpi, maintainAspect, cropPreset, rotation, doFlipH, doFlipV, format, targetKb) {
        const objUrl = URL.createObjectURL(file);
        const img = new Image();
        img.src = objUrl;
        await new Promise((r, rej) => { img.onload = r; img.onerror = rej; });

        // Step 1: Rotate & flip on an intermediate canvas (properly swapping dims at 90°/270°)
        const swap = rotation === 90 || rotation === 270;
        const tCanvas = document.createElement("canvas");
        tCanvas.width = swap ? img.height : img.width;
        tCanvas.height = swap ? img.width : img.height;
        const tCtx = tCanvas.getContext("2d");
        tCtx.translate(tCanvas.width / 2, tCanvas.height / 2);
        tCtx.rotate((rotation * Math.PI) / 180);
        tCtx.scale(doFlipH ? -1 : 1, doFlipV ? -1 : 1);
        tCtx.drawImage(img, -img.width / 2, -img.height / 2);
        URL.revokeObjectURL(objUrl);

        // Step 2: Optional center ratio crop
        const ratios = { "1:1": 1, "16:9": 16 / 9, "4:3": 4 / 3, "9:16": 9 / 16 };
        let sx = 0, sy = 0, sw = tCanvas.width, sh = tCanvas.height;
        if (ratios[cropPreset]) {
            const tr = ratios[cropPreset];
            if (sw / sh > tr) {
                const nw = Math.round(sh * tr);
                sx = Math.floor((sw - nw) / 2);
                sw = nw;
            } else {
                const nh = Math.round(sw / tr);
                sy = Math.floor((sh - nh) / 2);
                sh = nh;
            }
        }

        // Step 3: Target size + aspect ratio
        const dpiVal = parseFloat(dpi) || 96;
        let tw = parseFloat(widthVal) || sw;
        let th = parseFloat(heightVal) || sh;
        if (unit === "in") { tw *= dpiVal; th *= dpiVal; }
        else if (unit === "cm") { tw = (tw / 2.54) * dpiVal; th = (th / 2.54) * dpiVal; }
        tw = Math.max(1, Math.round(tw));
        th = Math.max(1, Math.round(th));

        let finalW = tw, finalH = th;
        if (maintainAspect) {
            const r = Math.min(tw / sw, th / sh);
            finalW = Math.max(1, Math.round(sw * r));
            finalH = Math.max(1, Math.round(sh * r));
        }

        const outCanvas = document.createElement("canvas");
        outCanvas.width = finalW;
        outCanvas.height = finalH;
        const oCtx = outCanvas.getContext("2d");
        const mime = format === "jpg" || format === "jpeg" ? "image/jpeg" : format === "webp" ? "image/webp" : "image/png";
        if (mime === "image/jpeg") {
            oCtx.fillStyle = "#FFFFFF";
            oCtx.fillRect(0, 0, finalW, finalH);
        }
        oCtx.drawImage(tCanvas, sx, sy, sw, sh, 0, 0, finalW, finalH);

        let quality = 0.92;
        let blob = await new Promise((r) => outCanvas.toBlob(r, mime, quality));
        const kbNum = parseInt(targetKb, 10);
        if (kbNum > 0 && blob && mime !== "image/png") {
            const targetBytes = kbNum * 1024;
            while (blob.size > targetBytes && quality > 0.12) {
                quality -= 0.08;
                blob = await new Promise((r) => outCanvas.toBlob(r, mime, quality));
            }
        }
        if (!blob) throw new Error("Failed to render edited image.");
        saveBlobDownload(blob, `ORBIT_Edited_${finalW}x${finalH}_${safeFileStem(file.name, "image")}.${format}`);
        showToast("Edited image downloaded!", "success");
    }

    document.getElementById("img-resizer-form")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!resizeFile) return;

        const btn = document.getElementById("resize-process-btn");
        btn.disabled = true;
        btn.textContent = "Processing Edited Image...";

        const w = document.getElementById("resize-width").value;
        const h = document.getElementById("resize-height").value;
        const unit = document.getElementById("resize-unit").value;
        const dpi = document.getElementById("resize-dpi").value;
        const aspect = document.getElementById("resize-maintain-aspect").checked;
        const cropPreset = document.getElementById("resize-crop-preset").value;
        const targetKb = document.getElementById("resize-target-kb").value;
        const fmt = document.getElementById("resize-format-select").value;

        try {
            let handled = false;
            if (hasBackendConfigured()) {
                try {
                    const formData = new FormData();
                    formData.append("file", resizeFile);
                    formData.append("width", w);
                    formData.append("height", h);
                    formData.append("unit", unit);
                    formData.append("dpi", dpi);
                    formData.append("maintain_aspect", aspect);
                    formData.append("rotation", currentRotation);
                    formData.append("flip_h", flipH);
                    formData.append("flip_v", flipV);
                    formData.append("output_format", fmt);
                    if (cropPreset && cropPreset !== "none") {
                        formData.append("crop_enabled", "true");
                        formData.append("crop_preset", cropPreset);
                    }
                    if (targetKb) formData.append("target_size_kb", targetKb);

                    const res = await fetch(window.orbitApiUrl("/api/resize-image"), {
                        method: "POST",
                        body: formData,
                        signal: AbortSignal.timeout(30000),
                    });
                    if (res.ok && (res.headers.get("content-type") || "").includes("image/")) {
                        const blob = await res.blob();
                        saveBlobDownload(blob, `ORBIT_Edited_${safeFileStem(resizeFile.name, "image")}.${fmt}`);
                        showToast("Edited image downloaded via ORBIT Server!", "success");
                        handled = true;
                    }
                } catch (be) {}
            }
            if (!handled) {
                await processClientImageEdit(resizeFile, w, h, unit, dpi, aspect, cropPreset, currentRotation, flipH, flipV, fmt, targetKb);
            }
        } catch (err) {
            showToast("Failed to edit image. Please check dimensions and try again.", "error");
        } finally {
            btn.disabled = false;
            btn.textContent = "Process & Download Edited Image";
        }
    });

    // --------------------------------------------------
    // Tool 5: ORBIT PDF Document Suite
    // --------------------------------------------------
    let currentPdfSubTool = "img2pdf";
    let pdfFiles = [];
    const pdfFileInput = document.getElementById("pdf-file-input");
    const pdfGallery = document.getElementById("pdf-preview-gallery");

    document.querySelectorAll("[data-pdf-sub]").forEach((btn) => {
        btn.addEventListener("click", () => {
            document.querySelectorAll("[data-pdf-sub]").forEach((b) => b.classList.remove("selected"));
            btn.classList.add("selected");
            currentPdfSubTool = btn.getAttribute("data-pdf-sub");

            const isImg2Pdf = currentPdfSubTool === "img2pdf";
            const isSplit = currentPdfSubTool === "split";
            document.getElementById("opt-img2pdf-orient").style.display = isImg2Pdf ? "flex" : "none";
            document.getElementById("opt-img2pdf-size").style.display = isImg2Pdf ? "flex" : "none";
            document.getElementById("opt-img2pdf-margin").style.display = isImg2Pdf ? "flex" : "none";
            document.getElementById("opt-split-range").style.display = isSplit ? "flex" : "none";

            const title = document.getElementById("pdf-dz-title");
            const subtitle = document.getElementById("pdf-dz-subtitle");
            if (currentPdfSubTool === "img2pdf") {
                title.textContent = "Select Images to convert to PDF";
                subtitle.textContent = "Drag and drop JPG, PNG, WEBP images here";
                pdfFileInput.accept = "image/*";
            } else if (currentPdfSubTool === "merge") {
                title.textContent = "Select multiple PDFs to merge";
                subtitle.textContent = "Drag and drop 2 or more PDF documents";
                pdfFileInput.accept = ".pdf,application/pdf";
            } else if (currentPdfSubTool === "split") {
                title.textContent = "Select PDF document to split";
                subtitle.textContent = "Specify page range (e.g. 1-3 or 1,2,5)";
                pdfFileInput.accept = ".pdf,application/pdf";
            } else if (currentPdfSubTool === "compress") {
                title.textContent = "Select PDF document to compress";
                subtitle.textContent = "Optimizes streams & removes duplicate objects";
                pdfFileInput.accept = ".pdf,application/pdf";
            } else if (currentPdfSubTool === "pdf2img") {
                title.textContent = "Select PDF to convert to Images";
                subtitle.textContent = "Renders each PDF page as a high-res PNG";
                pdfFileInput.accept = ".pdf,application/pdf";
            }

            pdfFiles = [];
            if (pdfGallery) pdfGallery.innerHTML = "";
            document.getElementById("pdf-process-btn").disabled = true;
            document.getElementById("pdf-dz-prompt").style.display = "block";
            document.getElementById("pdf-file-preview-container").style.display = "none";
        });
    });

    setupDropzone("pdf-dropzone", "pdf-file-input", (files) => {
        pdfFiles = Array.from(files);
        document.getElementById("pdf-process-btn").disabled = false;

        if (pdfGallery) {
            pdfGallery.innerHTML = "";
            let totalBytes = 0;
            pdfFiles.forEach((file) => {
                totalBytes += file.size;
                const item = document.createElement("div");
                item.className = "pdf-preview-item";
                if (file.type.startsWith("image/")) {
                    const img = document.createElement("img");
                    img.className = "pdf-item-thumb";
                    const u = URL.createObjectURL(file);
                    img.onload = () => URL.revokeObjectURL(u);
                    img.src = u;
                    item.appendChild(img);
                } else {
                    const icon = document.createElement("div");
                    icon.className = "pdf-item-icon";
                    icon.textContent = "📄";
                    item.appendChild(icon);
                }
                const name = document.createElement("div");
                name.className = "pdf-item-name";
                name.textContent = file.name;
                name.title = file.name;
                const size = document.createElement("div");
                size.className = "pdf-item-size";
                size.textContent = formatFileSize(file.size);
                item.append(name, size);
                pdfGallery.appendChild(item);
            });
            document.getElementById("pdf-file-count-badge").textContent = `${pdfFiles.length} File(s) Selected (${formatFileSize(totalBytes)})`;
        }
        document.getElementById("pdf-dz-prompt").style.display = "none";
        document.getElementById("pdf-file-preview-container").style.display = "flex";
    });

    document.getElementById("pdf-clear-files-btn")?.addEventListener("click", (e) => {
        e.stopPropagation();
        pdfFiles = [];
        pdfFileInput.value = "";
        document.getElementById("pdf-file-preview-container").style.display = "none";
        document.getElementById("pdf-dz-prompt").style.display = "block";
        document.getElementById("pdf-process-btn").disabled = true;
    });

    async function processClientPDFTask(subTool, files) {
        showToast("Processing document in ORBIT browser engine...", "info");

        if (subTool === "img2pdf") {
            if (!window.jspdf?.jsPDF) throw new Error("PDF generator library failed to load.");
            const orient = document.getElementById("pdf-orientation")?.value || "p";
            const pSize = document.getElementById("pdf-page-size")?.value || "a4";
            const marginSetting = document.getElementById("pdf-margin")?.value || "none";
            const margin = marginSetting === "small" ? 20 : marginSetting === "big" ? 40 : 0;

            let doc = null;
            for (let i = 0; i < files.length; i++) {
                const imgUrl = URL.createObjectURL(files[i]);
                const img = new Image();
                img.src = imgUrl;
                await new Promise((r, rej) => { img.onload = r; img.onerror = rej; });

                const fmtSpec = pSize === "fit" ? [img.width, img.height] : pSize === "letter" ? "letter" : "a4";
                const pageOrient = pSize === "fit" ? (img.width > img.height ? "landscape" : "portrait") : orient === "l" ? "landscape" : "portrait";

                if (!doc) doc = new window.jspdf.jsPDF({ orientation: pageOrient, unit: "pt", format: fmtSpec });
                else doc.addPage(fmtSpec, pageOrient);

                const pw = doc.internal.pageSize.getWidth();
                const ph = doc.internal.pageSize.getHeight();
                const availW = Math.max(10, pw - margin * 2);
                const availH = Math.max(10, ph - margin * 2);
                const scale = Math.min(availW / img.width, availH / img.height);
                const rw = img.width * scale, rh = img.height * scale;

                const canvas = document.createElement("canvas");
                canvas.width = img.width;
                canvas.height = img.height;
                const ctx = canvas.getContext("2d");
                ctx.fillStyle = "#FFFFFF";
                ctx.fillRect(0, 0, canvas.width, canvas.height);
                ctx.drawImage(img, 0, 0);
                doc.addImage(canvas.toDataURL("image/jpeg", 0.92), "JPEG", margin + (availW - rw) / 2, margin + (availH - rh) / 2, rw, rh);
                URL.revokeObjectURL(imgUrl);
            }
            doc.save("ORBIT_Converted_Document.pdf");
            showToast("✅ PDF document created & downloaded!", "success");
            return;
        }

        if (subTool === "merge") {
            if (!window.PDFLib) throw new Error("pdf-lib library failed to load.");
            if (files.length < 2) throw new Error("Please select at least 2 PDF files to merge.");
            const merged = await window.PDFLib.PDFDocument.create();
            for (const file of files) {
                const pdf = await window.PDFLib.PDFDocument.load(await file.arrayBuffer());
                const pages = await merged.copyPages(pdf, pdf.getPageIndices());
                pages.forEach((p) => merged.addPage(p));
            }
            saveBlobDownload(new Blob([await merged.save()], { type: "application/pdf" }), "ORBIT_Merged_Document.pdf");
            showToast("✅ Merged PDF downloaded!", "success");
            return;
        }

        if (subTool === "split") {
            if (!window.PDFLib) throw new Error("pdf-lib library failed to load.");
            const rangeStr = (document.getElementById("pdf-split-pages")?.value || "1").trim();
            const srcPdf = await window.PDFLib.PDFDocument.load(await files[0].arrayBuffer());
            const total = srcPdf.getPageCount();
            const indices = [];
            rangeStr.split(",").forEach((part) => {
                const p = part.trim();
                if (p.includes("-")) {
                    const [s, e] = p.split("-").map((v) => parseInt(v.trim(), 10));
                    for (let i = Math.max(1, s); i <= Math.min(total, e); i++) {
                        if (!indices.includes(i - 1)) indices.push(i - 1);
                    }
                } else {
                    const idx = parseInt(p, 10) - 1;
                    if (idx >= 0 && idx < total && !indices.includes(idx)) indices.push(idx);
                }
            });
            if (!indices.length) indices.push(0);
            const splitPdf = await window.PDFLib.PDFDocument.create();
            const copied = await splitPdf.copyPages(srcPdf, indices);
            copied.forEach((p) => splitPdf.addPage(p));
            saveBlobDownload(new Blob([await splitPdf.save()], { type: "application/pdf" }), `ORBIT_Split_${safeFileStem(files[0].name, "doc")}.pdf`);
            showToast(`✅ Extracted ${indices.length} page(s) as PDF!`, "success");
            return;
        }

        if (subTool === "compress") {
            if (!window.PDFLib) throw new Error("pdf-lib library failed to load.");
            const bytes = await files[0].arrayBuffer();
            const origSize = bytes.byteLength;
            const pdf = await window.PDFLib.PDFDocument.load(bytes);
            const outBytes = await pdf.save({ useObjectStreams: true });
            const savedPct = origSize > outBytes.byteLength ? Math.round((1 - outBytes.byteLength / origSize) * 100) : 0;
            saveBlobDownload(new Blob([outBytes], { type: "application/pdf" }), `ORBIT_Compressed_${safeFileStem(files[0].name, "doc")}.pdf`);
            showToast(`✅ Compressed PDF downloaded (${formatFileSize(outBytes.byteLength)}${savedPct > 0 ? `, -${savedPct}%` : ""})!`, "success");
            return;
        }

        if (subTool === "pdf2img") {
            if (!window.pdfjsLib) throw new Error("PDF.js library failed to load.");
            window.pdfjsLib.GlobalWorkerOptions.workerSrc = "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";
            const pdf = await window.pdfjsLib.getDocument({ data: await files[0].arrayBuffer() }).promise;
            const maxPages = Math.min(pdf.numPages, 15);
            for (let i = 1; i <= maxPages; i++) {
                const page = await pdf.getPage(i);
                const viewport = page.getViewport({ scale: 2.0 });
                const canvas = document.createElement("canvas");
                canvas.width = viewport.width;
                canvas.height = viewport.height;
                await page.render({ canvasContext: canvas.getContext("2d"), viewport }).promise;
                const blob = await new Promise((r) => canvas.toBlob(r, "image/png"));
                if (blob) saveBlobDownload(blob, `ORBIT_Page_${i}.png`);
            }
            showToast(`✅ Rendered & downloaded ${maxPages} PDF page(s) as PNG!`, "success");
        }
    }

    document.getElementById("pdf-suite-form")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!pdfFiles.length) return;

        const btn = document.getElementById("pdf-process-btn");
        btn.disabled = true;
        btn.textContent = "⚡ Processing ORBIT Document Task...";

        try {
            let handled = false;
            // For pdf2img, browser PDF.js renders actual pages reliably (vector + text + images)
            if (hasBackendConfigured() && currentPdfSubTool !== "pdf2img") {
                try {
                    const formData = new FormData();
                    if (currentPdfSubTool === "img2pdf" || currentPdfSubTool === "merge") {
                        pdfFiles.forEach((f) => formData.append("files", f));
                    } else {
                        formData.append("file", pdfFiles[0]);
                    }
                    if (currentPdfSubTool === "split") {
                        const rangeVal = document.getElementById("pdf-split-pages")?.value.trim();
                        if (rangeVal) formData.append("page_range", rangeVal);
                    }
                    const res = await fetch(window.orbitApiUrl(`/api/convert-pdf/${currentPdfSubTool}`), {
                        method: "POST",
                        body: formData,
                        signal: AbortSignal.timeout(45000),
                    });
                    const ctype = (res.headers.get("content-type") || "").toLowerCase();
                    if (res.ok && (ctype.includes("application/pdf") || ctype.includes("application/zip"))) {
                        const blob = await res.blob();
                        const ext = ctype.includes("zip") ? "zip" : "pdf";
                        saveBlobDownload(blob, `ORBIT_PDF_${currentPdfSubTool}.${ext}`);
                        showToast("✅ PDF task completed via ORBIT Server!", "success");
                        handled = true;
                    }
                } catch (be) {}
            }
            if (!handled) {
                await processClientPDFTask(currentPdfSubTool, pdfFiles);
            }
        } catch (err) {
            showToast(err?.message || "PDF operation failed.", "error");
        } finally {
            btn.disabled = false;
            btn.textContent = "⚡ CONVERT & DOWNLOAD (ORBIT Engine)";
        }
    });
});
