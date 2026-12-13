import ipaddress
import json
import select
import shutil
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urljoin, urlsplit

import requests

from .. import config
from .archives import create_archive
from .audio_video import ffmpeg, media_metadata, INPUT
from ..common import UserError, choice, number, option_text, safe_name
from .images import open_image
from .media_links import identify_url

MAX_PHOTOS = 40
ALLOWED_RELAY_HOSTS = (
    "youtube.com", "youtu.be", "googlevideo.com", "ytimg.com", "youtubei.googleapis.com", "ggpht.com",
    "tiktok.com", "tiktokv.com", "tiktokcdn.com", "tiktokcdn-us.com", "tiktokcdn-eu.com",
    "byteoversea.com", "ibytedtos.com", "ibyteimg.com", "muscdn.com", "byteimg.com",
    "instagram.com", "cdninstagram.com", "fbcdn.net", "facebook.com",
)


def bounded_number(value, maximum, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= maximum:
        raise UserError(f"{label} must be known and within the media testing limit ({maximum}).")
    return value


def is_recorded_tiktok_post(info, url):
    # TikTokIE reads published post records; TikTokLiveIE handles live rooms separately.
    # Bind this evidence to the requested post, not merely to absent live-status flags.
    if info.get("extractor_key") != "TikTok" or info.get("extractor") != "TikTok":
        return False
    if any(info.get(flag) is not None and info.get(flag) is not False
           for flag in ("is_live", "was_live", "is_upcoming")):
        return False
    try:
        platform, canonical = identify_url(url)
        if (platform != "TikTok" or "/video/" not in urlsplit(canonical).path
                or identify_url(info.get("webpage_url")) != (platform, canonical)
                or info.get("id") != urlsplit(canonical).path.rstrip("/").rsplit("/", 1)[-1]):
            return False
        if info.get("original_url") and identify_url(info["original_url"]) != (platform, canonical):
            return False
        bounded_number(info.get("timestamp"), time.time(), "Post creation time")
        bounded_number(info.get("duration"), config.MEDIA_MAX_DURATION, "Duration in seconds")
        for item in safe_formats(info):
            if item.get("vcodec") in {None, "none"}:
                continue
            source = urlsplit(item.get("url") or "")
            if (source.scheme == "https" and source.port in (None, 443)
                    and source.username is None and source.password is None
                    and on_domain(source.hostname or "", ALLOWED_RELAY_HOSTS)):
                return True
    except (UserError, TypeError, ValueError):
        return False
    return False


def validate_video(info, url=None):
    if (not isinstance(info, dict) or info.get("_type", "video") != "video"
            or info.get("entries") is not None):
        raise UserError("Playlists and multi-video posts are not supported.")
    if (info.get("live_status") not in {None, "not_live"} or info.get("is_live")
            or info.get("was_live") or info.get("is_upcoming")
            or info.get("extractor_key") == "TikTokLive" or info.get("extractor") == "tiktok:live"):
        raise UserError("Live, upcoming, and unverifiable streams are not supported.")
    if not (info.get("is_live") is False or info.get("live_status") == "not_live"
            or is_recorded_tiktok_post(info, url)):
        raise UserError("Live, upcoming, and unverifiable streams are not supported.")
    bounded_number(info.get("duration"), config.MEDIA_MAX_DURATION, "Duration in seconds")


def video_quality(item):
    height = bounded_number(item.get("height"), config.MEDIA_MAX_WIDTH, "Video height")
    width = bounded_number(item.get("width"), config.MEDIA_MAX_WIDTH, "Video width")
    return bounded_number(min(height, width), config.MEDIA_MAX_HEIGHT, "Video resolution")


def validate_format(item):
    if item.get("has_drm") or item.get("protocol") != "https":
        raise UserError("Testing requires a direct HTTPS source without DRM.")
    size = bounded_number(item.get("filesize"), config.MEDIA_MAX_BYTES, "Source bytes")
    if item.get("vcodec") not in {None, "none"}:
        video_quality(item)
    elif item.get("vcodec") != "none" or item.get("acodec") in {None, "none"}:
        raise UserError("The source has no verifiable audio or video stream.")
    return size


def safe_formats(info):
    formats = []
    for item in info.get("formats", []):
        try:
            validate_format(item)
        except UserError:
            continue
        formats.append(item)
    return formats


def validate_selected_formats(info):
    selected = info.get("requested_formats") or [info]
    if len(selected) > 2 or sum(validate_format(item) for item in selected) > config.MEDIA_MAX_BYTES:
        raise UserError("The combined source exceeds the 50 MB media download limit.")


def format_selector(output="mp4", height=None):
    def select(context):
        formats = list(reversed(safe_formats(context)))
        audio = [item for item in formats if item.get("acodec") not in {None, "none"}]
        if output == "mp3":
            candidates = [item for item in audio if item.get("vcodec") == "none"] or audio
            if candidates:
                yield candidates[0]
                return
        else:
            videos = [item for item in formats if item.get("vcodec") not in {None, "none"}
                      and (height is None or video_quality(item) == height)]
            # Highest native resolution first; never substitute a lower requested quality.
            videos.sort(key=lambda item: (video_quality(item), item["vcodec"].startswith(("avc1", "h264"))), reverse=True)
            tracks = [item for item in audio if item.get("vcodec") == "none"]
            tracks.sort(key=lambda item: item["acodec"].startswith(("mp4a", "aac")), reverse=True)
            for video in videos:
                if video.get("acodec") not in {None, "none"}:
                    yield video
                    return
                for track in tracks:
                    if video["filesize"] + track["filesize"] > config.MEDIA_MAX_BYTES:
                        continue
                    yield {"format_id": video["format_id"] + "+" + track["format_id"],
                           "ext": "mkv", "protocol": "https+https", "requested_formats": [video, track],
                           "width": video["width"], "height": video["height"],
                           "vcodec": video["vcodec"], "acodec": track["acodec"]}
                    return
        requested = f"{height}p" if height else output.upper()
        raise UserError(f"No {requested} source with audio fits the verified media limits. Analyze the link again or choose another quality.")
    return select


def validate_local_media(path, video):
    if path.stat().st_size > config.MEDIA_MAX_BYTES:
        raise UserError("The downloaded file exceeds the 50 MB media limit.")
    info = media_metadata(path)
    bounded_number(info.get("duration"), config.MEDIA_MAX_DURATION, "Actual duration in seconds")
    streams = info.get("streams", [])
    if not any(stream.get("codec_type") == "audio" for stream in streams):
        raise UserError("The downloaded source has no audio.")
    videos = [stream for stream in streams if stream.get("codec_type") == "video"
              and not stream.get("disposition", {}).get("attached_pic")]
    for stream in videos:
        video_quality(stream)
    if video and not videos:
        raise UserError("The downloaded source has no video.")
    return info


def on_domain(host, domains):
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def public_endpoints(host, port):
    if port != 443 or not on_domain(host, ALLOWED_RELAY_HOSTS):
        raise OSError("Destination not on the media allowlist.")
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not addresses:
        raise OSError("No public DNS results.")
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
        server.budget = config.MEDIA_MAX_BYTES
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
        "restrictfilenames": True, "max_filesize": config.MEDIA_MAX_BYTES, "ffmpeg_location": config.FFMPEG,
        "fragment_retries": 0, "concurrent_fragment_downloads": 1,
        "format": format_selector(),
    }
    node = shutil.which("node")
    if node:
        parameters["js_runtimes"] = {"node": {"path": node}}
    parameters.update(extra)
    try:
        with yt_dlp.YoutubeDL(parameters) as downloader:
            result = downloader.extract_info(url, download=False)
            validate_video(result, url)
            if extra:
                validate_selected_formats(result)
                downloader.process_info(result)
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
    formats = safe_formats(info)
    heights = []
    for height in sorted({video_quality(item) for item in formats if item.get("vcodec") not in {None, "none"}}):
        try:
            next(format_selector("mp4", height)({"formats": formats}))
            heights.append(height)
        except UserError:
            continue
    audio = any(item.get("acodec") not in {None, "none"} for item in formats)
    engines = bool(config.FFMPEG and config.FFPROBE)
    thumbnail = info.get("thumbnail")
    if not isinstance(thumbnail, str) or not thumbnail.startswith("https://") or not on_domain(urlsplit(thumbnail).hostname or "", ALLOWED_RELAY_HOSTS):
        thumbnail = None
    return {"platform": platform, "kind": "video", "title": str(info.get("title") or platform)[:200],
            "caption": str(info.get("description") or "")[:1200], "duration": info.get("duration"),
            "thumbnail": thumbnail, "heights": heights if engines else [],
            "audio": audio and engines}, []


@contextmanager
def media_response(url, proxy):
    with requests.Session() as session:
        session.trust_env = False
        session.proxies.update({"https": proxy, "http": proxy})
        for redirect in range(6):
            try:
                parsed = urlsplit(url)
                if (parsed.scheme != "https" or parsed.username is not None or parsed.password is not None
                        or parsed.port not in (None, 443) or not on_domain(parsed.hostname or "", ALLOWED_RELAY_HOSTS)
                        or any(ord(char) <= 32 for char in url) or "\\" in url):
                    raise ValueError()
            except ValueError:
                raise UserError("The media destination or redirect is blocked.") from None
            with session.get(url, stream=True, allow_redirects=False, timeout=12) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("Location")
                    if not location or redirect == 5:
                        raise UserError("The media redirect could not be safely resolved.")
                    url = urljoin(url, location)
                    continue
                response.raise_for_status()
                yield response
                return


def resolve_shared_link(url, platform, proxy):
    parsed = urlsplit(url)
    if parsed.hostname not in {"vm.tiktok.com", "vt.tiktok.com"} and not parsed.path.startswith(("/t/", "/share/")):
        return url
    try:
        with media_response(url, proxy) as response:
            resolved_platform, canonical = identify_url(response.url)
            if resolved_platform == platform:
                return canonical
    except requests.RequestException:
        raise UserError("The public share link could not be resolved.") from None
    raise UserError("The share link redirected to a different platform.")


def download_photo(url, proxy, work, index):
    try:
        with media_response(url, proxy) as response:
            response.raise_for_status()
            remaining = work.max_output - sum(path.stat().st_size for path in work.folder.glob("photo-*.bin"))
            declared = response.headers.get("Content-Length")
            try:
                bounded_number(int(declared), remaining, "Photo bytes")
            except (ValueError, TypeError):
                raise UserError("The photo size could not be verified.") from None
            scratch = work.folder / f"photo-{index}.bin"
            size = 0
            with scratch.open("wb") as handle:
                for chunk in response.iter_content(128 * 1024):
                    size += len(chunk)
                    if size > remaining:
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
    work.max_output = min(work.max_output, config.MEDIA_MAX_BYTES)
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
            from .pdf import selected_pages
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
        if not config.FFPROBE:
            raise UserError("FFprobe is required to verify media testing limits.")
        output = choice(options, "format", "mp4", ["mp4", "mp3"])
        height = number(options, "height", None, 100, config.MEDIA_MAX_HEIGHT)
        template = str(work.folder / "remote.%(ext)s")
        received = {}
        def progress(info):
            if info.get("status") in {"downloading", "finished"}:
                filename = info.get("filename") or "source"
                received[filename] = max(received.get(filename, 0), info.get("downloaded_bytes") or 0)
                if (sum(received.values()) > config.MEDIA_MAX_BYTES
                        or (info.get("total_bytes") or 0) > config.MEDIA_MAX_BYTES):
                    raise UserError("The download exceeded the 50 MB media limit.")
                work.stage("Downloading original media", info.get("downloaded_bytes") or 0,
                           info.get("total_bytes") or 0)
        result = yt_metadata(url, proxy, outtmpl=template, format=format_selector(output, height), merge_output_format="mkv",
                             progress_hooks=[progress], keepvideo=False)
        sources = [path for path in work.folder.glob("remote.*") if path.suffix.lower() in
                   {".mp4", ".m4a", ".mov", ".mkv", ".webm", ".ogg", ".opus", ".aac", ".mp3", ".flac"}]
        if len(sources) != 1:
            raise UserError("The platform did not provide a complete downloadable file.")
        source_info = validate_local_media(sources[0], output == "mp4")
        if output == "mp4" and height is not None:
            actual = next(stream for stream in source_info["streams"] if stream.get("codec_type") == "video"
                          and not stream.get("disposition", {}).get("attached_pic"))
            if video_quality(actual) != height:
                raise UserError("The downloaded video does not match the requested resolution.")
        work.stage("Preparing download")
        target = work.path(f"{safe_name(result.get('title') or platform)}.{output}")
        if output == "mp3":
            bitrate = number(options, "audioBitrate", 192, 128, 320)
            if bitrate not in {128, 192, 256, 320}:
                raise UserError("Choose an available MP3 bitrate.")
            args = ["-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-b:a", f"{bitrate}k"]
        else:
            streams = source_info["streams"]
            video = next(stream for stream in streams if stream["codec_type"] == "video"
                         and not stream.get("disposition", {}).get("attached_pic"))
            audio = next(stream for stream in streams if stream["codec_type"] == "audio")
            compatible = video["codec_name"] == "h264"
            args = ["-map", "0:V:0", "-map", "0:a:0", "-c:v", "copy" if compatible else "libx264",
                    "-c:a", "copy" if audio["codec_name"] == "aac" else "aac",
                    "-movflags", "+faststart"]
            if not compatible:
                args += ["-pix_fmt", "yuv420p"]
        ffmpeg([*INPUT, "-i", str(sources[0])], args, target, work)
        validate_local_media(target, output == "mp4")
        work.add(target)
        return None
