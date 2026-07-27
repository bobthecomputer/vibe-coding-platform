from __future__ import annotations

import pathlib
import tempfile
import unittest

from scripts.run_controlled_ai_safety_review import detected_image_extension


class ControlledAiSafetyReviewTests(unittest.TestCase):
    def test_detected_image_extension_reads_content_not_filename(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = pathlib.Path(temp_dir) / "mislabelled.png"
            path.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01")

            self.assertEqual(detected_image_extension(path), ".jpg")

    def test_detected_image_extension_accepts_png_magic(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = pathlib.Path(temp_dir) / "proof.png"
            path.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

            self.assertEqual(detected_image_extension(path), ".png")


if __name__ == "__main__":
    unittest.main()
