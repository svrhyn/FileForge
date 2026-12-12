import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIB = 1024 * 1024


def setting(name, default, minimum, maximum):
    value = int(os.environ.get("FILEFORGE_" + name, default))
    if not minimum <= value <= maximum:
        raise ValueError(f"FILEFORGE_{name} must be between {minimum} and {maximum}.")
    return value


MAX_UPLOAD = setting("UPLOAD_MB", 100, 1, 2048) * MIB
MAX_FILES = setting("MAX_FILES", 12, 1, 64)
WORKERS = setting("WORKERS", 2, 1, 16)
QUEUE = setting("QUEUE", 8, 0, 100)
TTL = setting("TTL_MINUTES", 60, 1, 1440) * 60
TIMEOUT = setting("TIMEOUT_SECONDS", 300, 10, 3600)
MAX_OUTPUT = setting("MAX_OUTPUT_MB", 300, 1, 4096) * MIB
RATE = setting("REQUESTS_PER_MINUTE", 30, 1, 600)
MEDIA_ENABLED = os.environ.get("FILEFORGE_MEDIA_ENABLED", "0") == "1"
MEDIA_MAX_DURATION = 180
# Native quality is the shorter edge, so portrait and landscape share the same budget.
MEDIA_MAX_HEIGHT = 1080
MEDIA_MAX_WIDTH = 1920
MEDIA_MAX_BYTES = min(50_000_000, MAX_OUTPUT)
STORAGE = Path(os.environ.get("FILEFORGE_STORAGE") or ROOT / ".fileforge").resolve()
STATIC = Path(os.environ.get("FILEFORGE_STATIC_DIR") or ROOT / "dist").resolve()


def executable(key, names):
    override = os.environ.get("FILEFORGE_" + key)
    for name in [override] if override else names:
        found = shutil.which(name)
        if found:
            return str(Path(found).resolve())
    return None


FFMPEG = executable("FFMPEG", ["ffmpeg"])
if not FFMPEG and not os.environ.get("FILEFORGE_FFMPEG"):
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        FFMPEG = shutil.which(get_ffmpeg_exe())
    except (ImportError, RuntimeError):
        pass

FFPROBE = executable("FFPROBE", ["ffprobe"])
SOFFICE = executable("SOFFICE", ["soffice", "libreoffice", r"C:\Program Files\LibreOffice\program\soffice.exe",
                                 "/Applications/LibreOffice.app/Contents/MacOS/soffice"])
TESSERACT = executable("TESSERACT", ["tesseract", r"C:\Program Files\Tesseract-OCR\tesseract.exe"])
