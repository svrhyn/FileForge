import io
import json
import os
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image

ROOT = tempfile.TemporaryDirectory()
os.environ["FILEFORGE_STORAGE"] = str(Path(ROOT.name) / "jobs")
os.environ["FILEFORGE_REQUESTS_PER_MINUTE"] = "300"
os.environ["FILEFORGE_TTL_MINUTES"] = "1"
os.environ["FILEFORGE_MEDIA_ENABLED"] = "1"

from backend import config
from backend.app import app, jobs
from backend.tools.audio_video import media_metadata
from backend.capabilities import features
from backend.tools.media_download import identify_url, public_endpoints


def image_file():
    image = Image.effect_noise((480, 360), 80).convert("RGB")
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def pdf_file():
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((80, 90), "FileForge first page")
        page = pdf.new_page()
        page.insert_text((80, 90), "FileForge second page")
        image = Image.effect_noise((950, 650), 80).convert("RGB")
        picture = io.BytesIO()
        image.save(picture, format="PNG")
        page.insert_image(pymupdf.Rect(80, 120, 400, 370), stream=picture.getvalue())
        return pdf.tobytes()


def audio_file():
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\x08\x00\xf8\xff" * 16000)
    return output.getvalue()


class Workflows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context = TestClient(app)
        cls.client = cls.context.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.context.__exit__(None, None, None)
        ROOT.cleanup()

    def submit(self, tool, files=(), **options):
        payload = [("tool", (None, tool)), ("options", (None, json.dumps(options)))]
        payload.extend(("files", (name, content, "application/octet-stream")) for name, content in files)
        response = self.client.post("/api/jobs", files=payload)
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()["id"]

    def wait_for_job(self, identifier):
        for _ in range(300):
            job = self.client.get("/api/jobs/" + identifier).json()
            if job["status"] in {"completed", "failed", "cancelled"}:
                return job
            time.sleep(.1)
        self.fail("Timed out waiting for a worker")

    def process(self, tool, files=(), **options):
        job = self.wait_for_job(self.submit(tool, files, **options))
        self.assertEqual(job["status"], "completed", job)
        return job

    def download(self, job, index=0):
        response = self.client.get(job["results"][index]["url"])
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response.headers["Content-Disposition"])
        return response.content

    def test_image_batch_compression_conversion_and_upscale(self):
        raw = image_file()
        batch = self.process("image-compress", [("pattern.png", raw), ("pattern.png", raw)], format="jpg",
                             quality=65, width=240)
        self.assertEqual(len(batch["results"]), 2)
        result = self.download(batch)
        self.assertLess(len(result), len(raw))
        with Image.open(io.BytesIO(result)) as image:
            self.assertEqual((image.format, image.size), ("JPEG", (240, 180)))
        response = self.client.get(batch["bundle"]["url"])
        with ZipFile(io.BytesIO(response.content)) as archive:
            self.assertEqual(len(set(archive.namelist())), 2)
        enhanced = self.process("image-enhance", [("pattern.png", raw)], scale=2)
        with Image.open(io.BytesIO(self.download(enhanced))) as image:
            self.assertEqual(image.size, (960, 720))

    def test_svg_to_webp_rejects_external_references(self):
        safe = b'<svg xmlns="http://www.w3.org/2000/svg" width="80" height="60"><rect width="80" height="60" fill="red"/></svg>'
        result = self.process("image-convert", [("sample.svg", safe)], format="webp")
        with Image.open(io.BytesIO(self.download(result))) as image:
            self.assertEqual((image.format, image.size), ("WEBP", (80, 60)))
        unsafe = safe.replace(b"<rect", b'<image href="https://example.com/image.png"/><rect')
        invalid = self.wait_for_job(self.submit("image-convert", [("sample.svg", unsafe)], format="webp"))
        self.assertEqual(invalid["status"], "failed")
        self.assertIn("self-contained", invalid["error"])

    def test_bad_input_and_batch_partial_success(self):
        raw = image_file()
        partial = self.process("image-convert", [("fake.png", b"not an image"), ("good.png", raw)], format="webp")
        self.assertEqual(len(partial["results"]), 1)
        self.assertIn("fake.png", partial["warnings"][0])
        result = self.wait_for_job(self.submit("image-compress", [("fake.png", b"fake")], format="png"))
        self.assertEqual(result["status"], "failed")
        self.assertIn("supported image", result["error"])

    def test_pdf_compression_keeps_text_and_reorder_renders(self):
        source = pdf_file()
        compressed = self.process("pdf-compress", [("pages.pdf", source)], preset="high")
        data = self.download(compressed)
        self.assertLess(len(data), len(source))
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            self.assertIn("second page", pdf[1].get_text())
            rendered = pdf[1].get_pixmap()
            self.assertGreater(rendered.width * rendered.height, 0)
        ordered = self.process("pdf-reorder", [("pages.pdf", source)], pages="2,1")
        with pymupdf.open(stream=self.download(ordered), filetype="pdf") as pdf:
            self.assertIn("second page", pdf[0].get_text())
            self.assertIn("first page", pdf[1].get_text())
            if os.getenv("FILEFORGE_TEST_PDF_RENDER"):
                pdf[0].get_pixmap().save(os.environ["FILEFORGE_TEST_PDF_RENDER"])
        rotated = self.process("pdf-rotate", [("pages.pdf", source)], pages="1", angle=90)
        with pymupdf.open(stream=self.download(rotated), filetype="pdf") as pdf:
            self.assertEqual([page.rotation for page in pdf], [90, 0])
        thumbnails = self.process("pdf-preview", [("pages.pdf", source)])
        self.assertEqual(len(thumbnails["results"]), 2)
        preview = self.client.get(thumbnails["results"][0]["preview"])
        with Image.open(io.BytesIO(preview.content)) as image:
            self.assertEqual(image.format, "PNG")

    def test_pdf_protect_unlock_and_wrong_password(self):
        protected = self.process("pdf-protect", [("pages.pdf", pdf_file())], newPassword="example-123")
        data = self.download(protected)
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            self.assertTrue(pdf.needs_pass)
        failure = self.wait_for_job(self.submit("pdf-unlock", [("locked.pdf", data)], password="wrong"))
        self.assertIn("authorized password", failure["error"])
        unlocked = self.process("pdf-unlock", [("locked.pdf", data)], password="example-123")
        with pymupdf.open(stream=self.download(unlocked), filetype="pdf") as pdf:
            self.assertFalse(pdf.needs_pass)
            self.assertEqual(len(pdf), 2)

    def test_pdf_merge_split_crop_watermark_number_and_extract(self):
        source = pdf_file()
        merged = self.process("pdf-merge", [("a.pdf", source), ("b.pdf", source)])
        with pymupdf.open(stream=self.download(merged), filetype="pdf") as pdf:
            self.assertEqual(len(pdf), 4)
        split = self.process("pdf-split", [("a.pdf", source)], pages="1–2")
        self.assertEqual(len(split["results"]), 2)
        for index in range(2):
            with pymupdf.open(stream=self.download(split, index), filetype="pdf") as pdf:
                self.assertEqual(len(pdf), 1)
        cropped = self.process("pdf-crop", [("a.pdf", source)], left=30, right=30, pages="2")
        with pymupdf.open(stream=self.download(cropped), filetype="pdf") as pdf:
            self.assertEqual(pdf[0].rect.width - pdf[1].rect.width, 60)
        marked = self.process("pdf-watermark", [("a.pdf", source)], text="Fixture watermark", pages="1")
        with pymupdf.open(stream=self.download(marked), filetype="pdf") as pdf:
            self.assertIn("Fixture watermark", pdf[0].get_text())
            self.assertNotIn("Fixture watermark", pdf[1].get_text())
        numbered = self.process("pdf-number", [("a.pdf", source)])
        with pymupdf.open(stream=self.download(numbered), filetype="pdf") as pdf:
            self.assertEqual([page.get_text().splitlines()[-1] for page in pdf], ["1", "2"])
        deleted = self.process("pdf-delete", [("a.pdf", source)], pages="1")
        with pymupdf.open(stream=self.download(deleted), filetype="pdf") as pdf:
            self.assertEqual(len(pdf), 1)
            self.assertIn("second page", pdf[0].get_text())
        images = self.process("pdf-images", [("a.pdf", source)])
        with Image.open(io.BytesIO(self.download(images))) as image:
            self.assertEqual(image.size, (950, 650))

    def test_documents_produce_readable_outputs(self):
        from docx import Document
        from openpyxl import load_workbook
        from pptx import Presentation
        result = self.process("document-convert", [("letter.txt", b"FileForge sample\nTwo lines.")], format="pdf")
        with pymupdf.open(stream=self.download(result), filetype="pdf") as pdf:
            self.assertIn("FileForge sample", pdf[0].get_text())
        word = self.process("document-convert", [("pages.pdf", pdf_file())], format="docx")
        doc = Document(io.BytesIO(self.download(word)))
        self.assertIn("FileForge first page", [p.text for p in doc.paragraphs])
        slides = self.process("document-convert", [("pages.pdf", pdf_file())], format="pptx")
        self.assertEqual(len(Presentation(io.BytesIO(self.download(slides))).slides), 2)
        sheets = self.process("document-convert", [("ledger.csv", b"Item,Count\nSample,42\n")], format="xlsx")
        workbook = load_workbook(io.BytesIO(self.download(sheets)), read_only=True)
        self.assertEqual(list(workbook.active.values)[1], ("Sample", "42"))
        workbook.close()

    def test_archive_extraction_rejects_traversal(self):
        packed = self.process("zip-create", [("first.txt", b"first"), ("second.txt", b"second")])
        unpacked = self.process("zip-extract", [("data.zip", self.download(packed))])
        self.assertEqual(self.download(unpacked, 1), b"second")
        crafted = io.BytesIO()
        with ZipFile(crafted, "w") as archive:
            archive.writestr("../outside.txt", b"invalid")
        job = self.wait_for_job(self.submit("zip-extract", [("invalid.zip", crafted.getvalue())]))
        self.assertIn("unsafe path", job["error"])

    @unittest.skipUnless(config.FFMPEG, "FFmpeg is required")
    def test_audio_and_video_real_outputs(self):
        import subprocess
        track = self.process("audio-convert", [("tone.wav", audio_file())], format="mp3", audioBitrate=128)
        mp3 = Path(ROOT.name) / "tone.mp3"
        mp3.write_bytes(self.download(track))
        self.assertTrue(any(stream["codec_name"] == "mp3" for stream in media_metadata(mp3)["streams"]))
        video = Path(ROOT.name) / "source.mp4"
        subprocess.run([config.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=480x320:rate=24",
                        "-f", "lavfi", "-i", "sine=frequency=600:sample_rate=44100",
                        "-t", "2", "-c:v", "libx264", "-crf", "12", "-c:a", "aac", str(video)], check=True, timeout=30)
        result = self.process("video-compress", [("source.mp4", video.read_bytes())], resolution=160, compression=32)
        compressed = Path(ROOT.name) / "compressed.mp4"
        compressed.write_bytes(self.download(result))
        self.assertLess(compressed.stat().st_size, video.stat().st_size)
        compressed_streams = media_metadata(compressed)["streams"]
        self.assertEqual({stream["codec_type"] for stream in compressed_streams}, {"audio", "video"})
        if config.FFPROBE:
            self.assertEqual(next(stream["height"] for stream in compressed_streams if stream["codec_type"] == "video"), 160)
        engine = features()
        enhanced = self.process("video-enhance", [("source.mp4", video.read_bytes())], resolution=480, sharpen=.5,
                                stabilize=engine["stabilize"], interpolate=engine["interpolate"], fps=30)
        output = Path(ROOT.name) / "enhanced.mp4"
        output.write_bytes(self.download(enhanced))
        subprocess.run([config.FFMPEG, "-v", "error", "-i", str(output), "-f", "null", "-"], check=True, timeout=20)
        if config.FFPROBE:
            enhanced_stream = next(stream for stream in media_metadata(output)["streams"] if stream["codec_type"] == "video")
            self.assertEqual((enhanced_stream["height"], enhanced_stream["r_frame_rate"]), (480, "30/1"))

    def test_url_validation_and_public_address_policy(self):
        platform, canonical = identify_url("https://youtu.be/abcdefghijk?si=test")
        self.assertEqual((platform, canonical), ("YouTube", "https://www.youtube.com/watch?v=abcdefghijk"))
        for address in ["http://www.youtube.com/watch?v=abcdefghijk", "https://www.youtube.com@127.0.0.1/",
                        "https://youtube.com.evil.invalid/watch?v=abcdefghijk", "https://www.youtube.com/playlist?list=abc"]:
            response = self.client.post("/api/jobs", files=[("tool", (None, "media")), ("options", (None, json.dumps({"url": address})))])
            self.assertEqual(response.status_code, 400)
        with patch("backend.tools.media_download.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            with self.assertRaises(OSError):
                public_endpoints("www.youtube.com", 443)

    def test_cancel_expiration_and_attachment_boundaries(self):
        identifier = self.submit("image-enhance", [("sample.png", image_file())], scale=4)
        response = self.client.delete("/api/jobs/" + identifier)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "cancelled")
        job = self.process("document-convert", [("readme.md", b"# FileForge")], format="html")
        self.assertEqual(self.client.get(job["results"][0]["preview"]).status_code, 415)
        self.download(job)
        jobs.jobs[job["id"]]["finished"] -= config.TTL + 1
        self.assertEqual(self.client.get(job["results"][0]["url"]).status_code, 404)
        working_folder = config.STORAGE / job["id"]
        deadline = time.monotonic() + 12
        while working_folder.exists() and time.monotonic() < deadline:
            time.sleep(.2)
        self.assertFalse(working_folder.exists(), "Expired job files were not removed")


if __name__ == "__main__":
    unittest.main()
