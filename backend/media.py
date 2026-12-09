import ipaddress
import json
import select
import shutil
import socket
import subprocess
import sys
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import requests

from . import config
from .archives import create_archive
from .av import ffmpeg, INPUT
from .common import UserError, choice, number, option_text, safe_name
from .images import open_image
from .media_links import identify_url

MAX_PHOTOS = 40
ALLOWED_RELAY_HOSTS = (
    "youtube.com", "youtu.be", "googlevideo.com", "ytimg.com", "youtubei.googleapis.com", "ggpht.com",
    "tiktok.com", "tiktokv.com", "tiktokcdn.com", "tiktokcdn-us.com", "tiktokcdn-eu.com",
    "byteoversea.com", "ibytedtos.com", "ibyteimg.com", "muscdn.com", "byteimg.com",
    "instagram.com", "cdninstagram.com", "fbcdn.net", "facebook.com",
)


def on_domain(host, domains):
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def public_endpoints(host, port):
    if port != 443 or not on_domain(host, ALLOWED_RELAY_HOSTS):
        raise OSError("Destination not on the media allowlist.")
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for _, _, _, _, address in addresses:
        ip = ipaddress.ip_address(address[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast:
            raise OSError("Non-public DNS result.")
    return addresses


class Relay(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_CONNECT(self):
        host, _, port = self.path.lower().rpartition(":")
        try:
            addresses = public_endpoints(host, int(port))
            remote = None
            for family, kind, protocol, _, address in addresses:
                with self.server.budget_lock:
                    if self.server.budget <= 0:
                        break
                candidate = socket.socket(family, kind, protocol)
                candidate.settimeout(6)
                try:
                    candidate.connect(address)
                    remote = candidate
                    break
                except OSError:
                    candidate.close()
            if remote is None:
                raise OSError("No endpoint available.")
        except (OSError, ValueError):
            self.send_error(403, "Media destination unavailable or blocked.")
            return
        with remote:
            self.send_response(200, "Connection Established")
            self.end_headers()
            self.connection.settimeout(10)
            try:
                while True:
                    ready, _, _ = select.select([self.connection, remote], [], [], 15)
                    if not ready:
                        break
                    for incoming in ready:
                        data = incoming.recv(64 * 1024)
                        if not data:
                            return
                        with self.server.budget_lock:
                            self.server.budget -= len(data)
                            if self.server.budget < 0:
                                return
                        outgoing = remote if incoming is self.connection else self.connection
                        outgoing.sendall(data)
            except OSError:
                pass


@contextmanager
def media_relay():
    with ThreadingHTTPServer(("127.0.0.1", 0), Relay) as server:
        server.budget = config.MAX_OUTPUT * 2
        server.budget_lock = threading.Lock()
        running = threading.Thread(target=server.serve_forever, daemon=True)
        running.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            running.join()


class QuietLogger:
    def debug(self, message):
        pass

    def warning(self, message):
        pass

    def error(self, message):
        pass


def yt_metadata(url, proxy, **extra):
    import yt_dlp
    parameters = {
        "noplaylist": True, "playlistend": 1, "cachedir": False, "quiet": True, "no_warnings": True,
        "logger": QuietLogger(), "socket_timeout": 12, "retries": 0, "extractor_retries": 0,
        "proxy": proxy, "external_downloader": {"default": "native"}, "hls_prefer_native": True,
        "restrictfilenames": True, "max_filesize": config.MAX_OUTPUT, "ffmpeg_location": config.FFMPEG,
    }
    node = shutil.which("node")
    if node:
        parameters["js_runtimes"] = {"node": {"path": node}}
    parameters.update(extra)
    try:
        with yt_dlp.YoutubeDL(parameters) as downloader:
            result = downloader.extract_info(url, download=bool(extra))
            if not result or result.get("_type") in {"playlist", "multi_video"}:
                raise UserError("Use a single video or use the gallery option for a photo post.")
            return result
    except yt_dlp.utils.DownloadError as exception:
        reason = str(exception).lower()
        if any(word in reason for word in ["private", "login", "sign in", "cookie", "forbidden", "403"]):
            message = "The platform requires sign-in or blocked this request. Try a different public post."
        elif "unsupported url" in reason:
            message = "This link type is not currently supported by the platform adapter."
        elif "unavailable" in reason or "404" in reason:
            message = "The media is unavailable, removed, or restricted."
        elif "format" in reason:
            message = "The selected source format is no longer available. Analyze the link again."
        else:
            message = "The platform could not return media. Check the public link and try again later."
        raise UserError(message) from None


def photo_entries(url, proxy):
    completed = subprocess.run(
        [sys.executable, "-m", "gallery_dl", "--config-ignore", "--dump-json",
         "-o", f"extractor.proxy={proxy}", "-o", "extractor.proxy-env=false",
         "-o", "extractor.retries=0", "-o", "extractor.timeout=12",
         "-o", "extractor.video=false", "--range", f"1-{MAX_PHOTOS}", "--", url],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=45,
    )
    try:
        messages = json.loads(completed.stdout)
    except (ValueError, UnicodeError):
        return []
    photos = []
    for message in messages:
        if not isinstance(message, list) or len(message) != 3 or message[0] != 3:
            continue
        address, info = message[1:]
        if isinstance(address, str) and address.startswith("https://") and isinstance(info, dict):
            extension = str(info.get("extension", "")).lower()
            if extension in {"jpg", "jpeg", "png", "webp", "avif", "gif", "heic"}:
                photos.append((address, info))
    return photos[:MAX_PHOTOS]


def post_info(url, platform, proxy):
    gallery = []
    if platform == "Instagram" or "/photo/" in url:
        try:
            gallery = photo_entries(url, proxy)
        except subprocess.TimeoutExpired:
            pass
    if gallery:
        meta = gallery[0][1]
        return {"platform": platform, "kind": "photos", "title": str(meta.get("title") or platform + " photo post")[:200],
                "caption": str(meta.get("description") or meta.get("caption") or "")[:1200],
                "photoCount": len(gallery)}, gallery
    try:
        info = yt_metadata(url, proxy)
    except UserError:
        if platform == "TikTok" and "/photo/" not in url:
            gallery = photo_entries(url, proxy)
            if gallery:
                return {"platform": platform, "kind": "photos", "title": "TikTok photo post", "photoCount": len(gallery)}, gallery
        raise
    formats = [item for item in info.get("formats", []) if not item.get("has_drm")
               and item.get("protocol") in {"https", "m3u8_native", "http_dash_segments"}]
    heights = sorted({item["height"] for item in formats if item.get("height") and item.get("vcodec") not in {None, "none"}})
    audio = any(item.get("acodec") not in {None, "none"} for item in formats)
    thumbnail = info.get("thumbnail")
    if not isinstance(thumbnail, str) or not thumbnail.startswith("https://") or not on_domain(urlsplit(thumbnail).hostname or "", ALLOWED_RELAY_HOSTS):
        thumbnail = None
    return {"platform": platform, "kind": "video", "title": str(info.get("title") or platform)[:200],
            "caption": str(info.get("description") or "")[:1200], "duration": info.get("duration"),
            "thumbnail": thumbnail, "heights": heights if audio and config.FFMPEG else [],
            "audio": audio and bool(config.FFMPEG)}, []


def resolve_shared_link(url, platform, proxy):
    parsed = urlsplit(url)
    if parsed.hostname not in {"vm.tiktok.com", "vt.tiktok.com"} and not parsed.path.startswith(("/t/", "/share/")):
        return url
    with requests.Session() as session:
        session.trust_env = False
        session.max_redirects = 5
        session.proxies.update({"https": proxy, "http": proxy})
        try:
            with session.get(url, stream=True, allow_redirects=True, timeout=8) as response:
                response.raise_for_status()
                resolved_platform, canonical = identify_url(response.url)
                if resolved_platform == platform:
                    return canonical
        except (requests.RequestException, UserError):
            pass
    return url


def download_photo(url, proxy, work, index):
    with requests.Session() as session:
        session.trust_env = False
        session.proxies.update({"https": proxy, "http": proxy})
        try:
            with session.get(url, stream=True, timeout=12) as response:
                response.raise_for_status()
                scratch = work.folder / f"photo-{index}.bin"
                size = 0
                with scratch.open("wb") as handle:
                    for chunk in response.iter_content(128 * 1024):
                        size += len(chunk)
                        if size > config.MAX_OUTPUT:
                            raise UserError("The photo exceeded the download size limit.")
                        handle.write(chunk)
        except requests.RequestException:
            raise UserError("This photo is no longer available from the platform.") from None
    with open_image(scratch) as image:
        extension = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "AVIF": "avif", "GIF": "gif",
                     "HEIF": "heic"}.get(image.format)
        if not extension:
            raise UserError("The platform returned an unsupported image.")
        image.verify()
    return scratch, f"photo-{index}.{extension}"


def media_job(options, work):
    if not config.MEDIA_ENABLED:
        raise UserError("The media downloader is disabled on this server.")
    platform, url = identify_url(option_text(options, "url", "", 2048))
    action = choice(options, "action", "analyze", ["analyze", "download"])
    with media_relay() as proxy:
        work.stage("Analyzing the public post")
        url = resolve_shared_link(url, platform, proxy)
        if action == "download" and options.get("format") in {"photo", "zip"}:
            detected, gallery = post_info(url, platform, proxy)
            if detected["kind"] != "photos":
                raise UserError("No public photos are available from this post.")
        elif action == "analyze":
            detected, gallery = post_info(url, platform, proxy)
            if gallery and not detected.get("thumbnail"):
                try:
                    scratch, filename = download_photo(gallery[0][0], proxy, work, 1)
                    target = work.path(filename)
                    scratch.replace(target)
                    work.add(target)
                    detected["thumbnailIndex"] = 0
                except (UserError, OSError):
                    pass
            elif detected.get("thumbnail"):
                try:
                    scratch, filename = download_photo(detected.pop("thumbnail"), proxy, work, 1)
                    target = work.path(filename)
                    scratch.replace(target)
                    work.add(target)
                    detected["thumbnailIndex"] = 0
                except (UserError, OSError):
                    pass
            return detected
        else:
            gallery = []
        work.stage("Downloading original media")
        if gallery:
            from .pdf_tools import selected_pages
            format_name = choice(options, "format", "photo", ["photo", "zip"])
            selected = selected_pages(option_text(options, "pages"), len(gallery))
            if format_name == "photo" and len(selected) != 1:
                raise UserError("Select exactly one photo, or choose ZIP for multiple photos.")
            files = []
            for index in dict.fromkeys(selected):
                files.append(download_photo(gallery[index][0], proxy, work, index + 1))
                work.stage("Downloading photos", len(files), len(set(selected)))
            if format_name == "zip":
                target = work.path(safe_name(platform + "-photos.zip"))
                create_archive(target, files)
            else:
                scratch, name = files[0]
                target = work.path(name)
                scratch.replace(target)
            work.add(target)
            return None
        if not config.FFMPEG:
            raise UserError("FFmpeg is required to prepare audio and video.")
        output = choice(options, "format", "mp4", ["mp4", "mp3"])
        height = number(options, "height", None, 100, 4320)
        protocol = "[protocol~='^(https|m3u8_native|http_dash_segments)$']"
        wanted = f"[height={height}]" if height else ""
        selector = (f"bestaudio{protocol}/best{protocol}" if output == "mp3" else
                    f"bestvideo{wanted}{protocol}+bestaudio{protocol}/best{wanted}{protocol}")
        template = str(work.folder / "remote.%(ext)s")
        def progress(info):
            if info.get("status") == "downloading":
                work.stage("Downloading original media", info.get("downloaded_bytes") or 0,
                           info.get("total_bytes") or 0)
        result = yt_metadata(url, proxy, outtmpl=template, format=selector, merge_output_format="mkv",
                             progress_hooks=[progress], keepvideo=False)
        sources = [path for path in work.folder.glob("remote.*") if path.suffix.lower() in
                   {".mp4", ".m4a", ".mov", ".mkv", ".webm", ".ogg", ".opus", ".aac", ".mp3", ".flac"}]
        if len(sources) != 1:
            raise UserError("The platform did not provide a complete downloadable file.")
        work.stage("Preparing download")
        target = work.path(f"{safe_name(result.get('title') or platform)}.{output}")
        if output == "mp3":
            bitrate = number(options, "audioBitrate", 192, 128, 320)
            if bitrate not in {128, 192, 256, 320}:
                raise UserError("Choose an available MP3 bitrate.")
            args = ["-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-b:a", f"{bitrate}k"]
        else:
            from .av import media_metadata
            streams = media_metadata(sources[0])["streams"]
            compatible = any(stream["codec_name"] == "h264" and stream["codec_type"] == "video" for stream in streams)
            args = ["-map", "0:V:0", "-map", "0:a:0", "-c:v", "copy" if compatible else "libx264",
                    "-c:a", "aac", "-movflags", "+faststart"]
            if not compatible:
                args += ["-pix_fmt", "yuv420p"]
        ffmpeg([*INPUT, "-i", str(sources[0])], args, target, work)
        work.add(target)
        return None
