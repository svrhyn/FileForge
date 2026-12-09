import json
import os
import re
from functools import lru_cache

from PIL import Image
from . import config
from .common import run, UserError

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

IMAGE_FORMATS = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP", "avif": "AVIF",
                 "gif": "GIF", "heic": "HEIF", "bmp": "BMP", "tiff": "TIFF", "ico": "ICO"}
VIDEO_FORMATS = {
    "mp4": (["libx264", "libx265", "libsvtav1", "libaom-av1"], ["aac", "libmp3lame"]),
    "mov": (["libx264", "libx265", "mpeg4"], ["aac", "pcm_s16le"]),
    "avi": (["mpeg4", "libx264"], ["libmp3lame", "pcm_s16le"]),
    "mkv": (["libx264", "libx265", "libvpx-vp9", "libsvtav1", "libaom-av1", "mpeg4"], ["aac", "libopus", "libmp3lame", "flac"]),
    "webm": (["libvpx-vp9", "libsvtav1", "libaom-av1"], ["libopus", "libvorbis"]),
    "mpg": (["mpeg2video"], ["mp2"]),
    "mpeg": (["mpeg2video"], ["mp2"]),
    "wmv": (["wmv2"], ["wmav2"]),
    "flv": (["flv", "libx264"], ["libmp3lame", "aac"]),
    "m4v": (["libx264", "libx265"], ["aac"]),
    "gif": (["gif"], []),
}
AUDIO_FORMATS = {"mp3": "libmp3lame", "wav": "pcm_s16le", "aac": "aac", "flac": "flac",
                 "ogg": "libvorbis", "opus": "libopus", "m4a": "aac", "wma": "wmav2", "aiff": "pcm_s16be"}
DOC_FORMATS = {
    "pdf": ["docx", "xlsx", "pptx", "txt", "html", "jpg", "png"],
    "txt": ["pdf", "docx"], "md": ["html", "pdf"], "markdown": ["html", "pdf"],
    "csv": ["xlsx"], "xlsx": ["csv"], "docx": ["txt"], "pptx": [],
    "jpg": ["pdf"], "jpeg": ["pdf"], "png": ["pdf"],
}


@lru_cache(maxsize=1)
def image_formats():
    Image.init()
    return [extension for extension, name in IMAGE_FORMATS.items() if name in Image.SAVE]


@lru_cache(maxsize=1)
def features():
    encoders = set()
    filters = set()
    ocr = False
    if config.FFMPEG:
        try:
            encoders = set(re.findall(r"^ [VAS][A-Z.]{5}\s+(\S+)",
                                     run([config.FFMPEG, "-hide_banner", "-encoders"], "Cannot inspect encoders.").decode(), re.M))
            filters = set(re.findall(r"^\s+[TSC.]{2,3}\s+(\S+)\s+[AVN|]+->[AVN|]+",
                                    run([config.FFMPEG, "-hide_banner", "-filters"], "Cannot inspect filters.").decode(), re.M))
        except (UserError, OSError):
            pass
    if config.TESSERACT:
        try:
            language_list = run([config.TESSERACT, "--list-langs"], "Cannot inspect OCR languages.").decode()
            ocr = "eng" in language_list.splitlines()
        except (UserError, OSError):
            pass
    videos = {}
    for extension, (video, audio) in VIDEO_FORMATS.items():
        supported_video = [codec for codec in video if codec in encoders]
        if supported_video:
            videos[extension] = {"video": supported_video, "audio": [codec for codec in audio if codec in encoders]}
    documents = {source: list(outputs) for source, outputs in DOC_FORMATS.items()}
    if config.SOFFICE:
        for source, outputs in {"docx": ["pdf", "odt", "rtf"],
                                "odt": ["docx", "pdf"], "rtf": ["docx", "pdf"],
                                "xlsx": ["pdf"],
                                "pptx": ["pdf", "png", "jpg"], "htm": ["pdf"], "html": ["pdf"]}.items():
            documents.setdefault(source, []).extend(outputs)
    if ocr:
        for source in ["jpg", "jpeg", "png", "tiff", "bmp"]:
            documents.setdefault(source, []).extend(["searchable-pdf", "ocr-txt"])
    return {
        "imageFormats": image_formats(),
        "videoFormats": videos, "audioFormats": [key for key, codec in AUDIO_FORMATS.items() if codec in encoders],
        "documentFormats": {key: values for key, values in documents.items() if values},
        "media": config.MEDIA_ENABLED, "ffmpeg": bool(videos), "ocr": ocr,
        "office": bool(config.SOFFICE), "stabilize": {"vidstabdetect", "vidstabtransform"} <= filters,
        "interpolate": "minterpolate" in filters, "aiImage": False, "aiVideo": False,
        "cpuThreads": os.cpu_count() or 1,
        "limits": {"uploadBytes": config.MAX_UPLOAD, "files": config.MAX_FILES, "ttlSeconds": config.TTL},
    }


CATALOG = json.loads((config.ROOT / "catalog.json").read_text(encoding="utf-8"))
TOOLS = {tool["id"]: tool for tool in CATALOG["tools"]}
