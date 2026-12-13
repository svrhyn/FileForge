"""Prepare generated files through the real loopback API for browser_media.js.

Run manually after building and starting fileforge_local.py. No provider media.
"""
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fileforge_local import installed_engine


def main():
    session = requests.Session()
    session.trust_env = False
    base = "http://127.0.0.1:8765"

    def process(tool, name, content, **options):
        response = session.post(base + "/api/jobs", files=[
            ("tool", (None, tool)), ("options", (None, json.dumps(options))),
            ("files", (name, content, "application/octet-stream"))], timeout=20)
        response.raise_for_status()
        identifier = response.json()["id"]
        for _ in range(300):
            job = session.get(base + "/api/jobs/" + identifier, timeout=10).json()
            if job["status"] == "completed":
                return job
            if job["status"] in {"failed", "cancelled"}:
                raise RuntimeError("Controlled fixture conversion failed")
            time.sleep(.2)
        session.delete(base + "/api/jobs/" + identifier, timeout=10)
        raise RuntimeError("Controlled fixture conversion timed out")

    fixtures = {"caps": session.get(base + "/api/capabilities", timeout=10).json()}
    with tempfile.TemporaryDirectory() as folder:
        for kind, dimensions in (("portrait", "360x640"), ("landscape", "640x360")):
            path = Path(folder) / (kind + ".mp4")
            subprocess.run([installed_engine("ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=" + dimensions + ":rate=24", "-f", "lavfi", "-i",
                            "sine=frequency=440", "-t", "2", "-c:v", "libx264", "-preset",
                            "ultrafast", "-threads", "2", "-c:a", "aac", str(path)], check=True, timeout=30)
            fixtures[kind] = process("video-convert", path.name, path.read_bytes(), format="mp4")
            if kind == "portrait":
                fixtures["audio"] = process("audio-convert", path.name, path.read_bytes(), format="mp3", bitrate=192)
        image = io.BytesIO()
        Image.new("RGB", (240, 320), (83, 75, 180)).save(image, "PNG")
        fixtures["photo"] = process("image-convert", "photo.png", image.getvalue(), format="jpg")
        fixtures["zip"] = process("zip-create", "photo.png", image.getvalue())
    target = ROOT / "dist/assets/ui-fixtures.json"
    target.write_text(json.dumps(fixtures), encoding="utf-8")
    print("Generated five real local conversion outputs for UI tests; no provider requests.")


if __name__ == "__main__":
    main()
