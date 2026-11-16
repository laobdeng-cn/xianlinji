"""Public product photo preview compatibility checks (no database needed)."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from PIL import Image

from app.core import product_images


class PublicJpegPreviewTests(unittest.TestCase):
    def test_existing_webp_is_served_as_real_jpeg(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            key = "a" * 48 + ".webp"
            with Image.new("RGB", (100, 100), (28, 110, 42)) as original:
                original.save(path / key, format="WEBP", quality=85)

            with patch.object(product_images, "IMAGE_DIR", path):
                response = product_images.jpeg_preview_response(key)

            self.assertEqual(response.media_type, "image/jpeg")
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertTrue(response.body.startswith(bytes([0xFF, 0xD8, 0xFF])))
            with Image.open(io.BytesIO(response.body)) as decoded:
                self.assertEqual(decoded.format, "JPEG")
                self.assertEqual(decoded.size, (100, 100))

    def test_transparent_webp_gets_white_background(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            key = "b" * 48 + ".webp"
            with Image.new("RGBA", (100, 100), (0, 0, 0, 0)) as original:
                original.save(path / key, format="WEBP", lossless=True)

            with patch.object(product_images, "IMAGE_DIR", path):
                response = product_images.jpeg_preview_response(key)

            with Image.open(io.BytesIO(response.body)) as decoded:
                rgb = decoded.convert("RGB")
                self.assertEqual(rgb.getpixel((50, 50)), (255, 255, 255))

    def test_invalid_key_is_rejected(self):
        with self.assertRaises(HTTPException) as context:
            product_images.jpeg_preview_response("../example.webp")
        self.assertEqual(context.exception.status_code, 500)

    def test_missing_file_is_404(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(product_images, "IMAGE_DIR", Path(directory)):
                with self.assertRaises(HTTPException) as context:
                    product_images.jpeg_preview_response("f" * 48 + ".webp")
            self.assertEqual(context.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
