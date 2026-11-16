"""Local, server-managed product photos (not qualification evidence)."""

import io
import os
import re
import secrets
from pathlib import Path

from fastapi import HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import BACKEND_DIR

IMAGE_DIR = (
    Path(os.environ["LOCALAPPDATA"]) / "XianLinJi" / "product-images"
    if os.environ.get("LOCALAPPDATA") else BACKEND_DIR / ".private" / "product-images"
)
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 20_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def save_product_image(file: UploadFile) -> str:
    """Verify and re-encode uploads, removing EXIF/location metadata and embedded payloads."""
    try:
        raw = file.file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="商品图片不能超过 8MB")
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in ("JPEG", "PNG", "WEBP"):
                raise HTTPException(status_code=422, detail="仅支持 JPG、PNG 或 WebP 商品图片")
            if image.width * image.height > MAX_PIXELS or min(image.size) < 64:
                raise HTTPException(status_code=422, detail="图片尺寸必须至少 64 像素且不得超过 2000 万像素")
            image.load()
            oriented = ImageOps.exif_transpose(image)
            target_mode = "RGBA" if "A" in oriented.getbands() or "transparency" in oriented.info else "RGB"
            normalized = oriented.convert(target_mode)
            normalized.thumbnail((2200, 2200), Image.Resampling.LANCZOS)
            data = io.BytesIO()
            normalized.save(data, format="WEBP", quality=85, method=5)
        key = secrets.token_hex(24) + ".webp"
        IMAGE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (IMAGE_DIR / key).open("xb") as stream:
            stream.write(data.getvalue())
        return key
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(status_code=422, detail="图片文件损坏或格式不受支持") from exc
    finally:
        file.file.close()


def image_response(key: str) -> FileResponse:
    if not re.fullmatch(r"[0-9a-f]{48}\.webp", key):
        raise HTTPException(status_code=500, detail="商品图片存储编号异常")
    path = IMAGE_DIR / key
    if not path.is_file():
        raise HTTPException(status_code=404, detail="商品图片不存在")
    return FileResponse(path, media_type="image/webp", headers={
        "X-Content-Type-Options": "nosniff",
        # A product can be unpublished at any moment; don't leave stale public photos cached.
        "Cache-Control": "no-store",
    })



def jpeg_preview_response(key: str) -> Response:
    """Render an existing WebP product photo as JPEG for the public catalog.

    The WeChat mini-program's image widget does not reliably decode downloaded
    local WebP files, especially in the desktop simulator. Serve JPEG bytes and
    a matching MIME type without modifying the original image or storage key.
    """
    if not re.fullmatch(r"[0-9a-f]{48}\\.webp", key):
        raise HTTPException(status_code=500, detail="商品图片存储编号异常")
    path = IMAGE_DIR / key
    if not path.is_file():
        raise HTTPException(status_code=404, detail="商品图片不存在")

    try:
        with Image.open(path) as image:
            image.load()
            # Preserve transparency as white rather than making it black.
            if "A" in image.getbands() or "transparency" in image.info:
                transparent = image.convert("RGBA")
                canvas = Image.new("RGBA", transparent.size, (255, 255, 255, 255))
                canvas.alpha_composite(transparent)
                rgb = canvas.convert("RGB")
            else:
                rgb = image.convert("RGB")
            output = io.BytesIO()
            rgb.save(output, format="JPEG", quality=86, optimize=True)
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise HTTPException(status_code=500, detail="商品图片解码失败") from exc

    return Response(
        content=output.getvalue(),
        media_type="image/jpeg",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
