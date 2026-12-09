#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 <rtmp_url> [image_or_video_path]"
  echo "Example: $0 'rtmp://127.0.0.1:1935/live/<stream_key>?token=<token>'"
  exit 1
fi

RTMP_URL="$1"
SOURCE="${2:-}"

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "ffmpeg not found. Install via: brew install ffmpeg" >&2
  exit 1
fi

echo "Starting local 9:16 live test stream -> $RTMP_URL"
echo "Press Ctrl+C to stop streaming."

if [ -n "$SOURCE" ] && [ -f "$SOURCE" ]; then
  case "$SOURCE" in
    *.mp4|*.mov|*.mkv|*.flv)
      exec ffmpeg -re -stream_loop -1 -i "$SOURCE" \
        -vf "scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2:color=#16241a" \
        -c:v libx264 -preset veryfast -tune zerolatency -profile:v baseline -level 3.1 -pix_fmt yuv420p \
        -g 30 -keyint_min 30 -sc_threshold 0 -b:v 1400k -maxrate 1600k -bufsize 2400k \
        -c:a aac -ar 44100 -ac 2 -b:a 96k \
        -f flv "$RTMP_URL"
      ;;
    *)
      exec ffmpeg -re -loop 1 -framerate 30 -i "$SOURCE" \
        -f lavfi -i "sine=frequency=440:sample_rate=44100" \
        -vf "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,drawbox=x=0:y=0:w=iw:h=160:color=black@0.35:t=fill,drawbox=x=24:y=1080:w=672:h=120:color=black@0.45:t=fill" \
        -c:v libx264 -preset veryfast -tune zerolatency -profile:v baseline -level 3.1 -pix_fmt yuv420p \
        -g 30 -keyint_min 30 -sc_threshold 0 -b:v 1200k -maxrate 1500k -bufsize 2000k \
        -c:a aac -ar 44100 -ac 2 -b:a 96k -af "volume=0.05" \
        -f flv "$RTMP_URL"
      ;;
  esac
else
  exec ffmpeg -re \
    -f lavfi -i "testsrc2=size=720x1280:rate=30" \
    -f lavfi -i "sine=frequency=523:sample_rate=44100" \
    -c:v libx264 -preset veryfast -tune zerolatency -profile:v baseline -level 3.1 -pix_fmt yuv420p \
    -g 30 -keyint_min 30 -sc_threshold 0 -b:v 1200k -maxrate 1500k -bufsize 2000k \
    -c:a aac -ar 44100 -ac 2 -b:a 96k -af "volume=0.04" \
    -f flv "$RTMP_URL"
fi
