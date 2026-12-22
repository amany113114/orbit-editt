#!/usr/bin/env bash
set -euo pipefail

echo "=== [ORBIT 3.0] Starting Render Build Process ==="

# Ensure runtime directories exist
mkdir -p ./bin ./storage/temp ./storage/cookies

# 1. Install Python dependencies & upgrade yt-dlp[default] (includes EJS solver scripts)
echo "Installing Python dependencies..."
pip install --upgrade pip
pip install -r requirements.txt
pip install -U "yt-dlp[default]"

BIN_DIR="./bin"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

# 2. Install static Linux FFmpeg & FFprobe into ./bin
if [ ! -x "$BIN_DIR/ffmpeg" ]; then
    echo "Downloading static FFmpeg Linux release..."
    FFMPEG_URL="https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz"
    curl -fsSL "$FFMPEG_URL" -o "$TMP_DIR/ffmpeg.tar.xz"
    echo "Extracting FFmpeg & FFprobe into $BIN_DIR..."
    tar -xf "$TMP_DIR/ffmpeg.tar.xz" --wildcards '*/ffmpeg' '*/ffprobe' --strip-components=1 -C "$BIN_DIR"
    chmod +x "$BIN_DIR/ffmpeg" "$BIN_DIR/ffprobe"
else
    echo "FFmpeg already installed in $BIN_DIR"
fi

# 3. Install static Linux Deno JS runtime into ./bin (required by yt-dlp EJS for YouTube extraction)
if [ ! -x "$BIN_DIR/deno" ]; then
    echo "Downloading Deno JS runtime for yt-dlp EJS..."
    DENO_URL="https://github.com/denoland/deno/releases/latest/download/deno-x86_64-unknown-linux-gnu.zip"
    if curl -fsSL "$DENO_URL" -o "$TMP_DIR/deno.zip"; then
        python3 -c "import zipfile; zipfile.ZipFile('$TMP_DIR/deno.zip').extractall('$BIN_DIR')"
        chmod +x "$BIN_DIR/deno"
        echo "Deno installed into $BIN_DIR"
    else
        echo "Warning: Could not download Deno; yt-dlp will fall back to Node.js if available."
    fi
else
    echo "Deno already installed in $BIN_DIR"
fi

# 4. Verify installed binaries & yt-dlp version
echo "=== [ORBIT 3.0] Build Verification ==="
if [ -x "$BIN_DIR/ffmpeg" ]; then
    "$BIN_DIR/ffmpeg" -version | head -n 1 || true
fi
if [ -x "$BIN_DIR/deno" ]; then
    "$BIN_DIR/deno" --version | head -n 1 || true
fi
python3 -c "import yt_dlp, pypdf, fastapi, reportlab; print('yt-dlp:', yt_dlp.version.__version__, '| pypdf:', pypdf.__version__, '| fastapi:', fastapi.__version__, '| reportlab:', reportlab.__version__)"

echo "=== [ORBIT 3.0] Render Build Complete ==="
