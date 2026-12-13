import asyncio
import io
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from zipfile import ZipFile


URL = "https://www.youtube.com/watch?v=abcdefghijk"
TIKTOK_URL = "https://www.tiktok.com/@sample/video/7714294041059282182"


def video_info(**changes):
    info = {"id": "abcdefghijk", "title": "Controlled sample", "duration": 180,
            "is_live": False, "live_status": "not_live", "protocol": "https",
            "url": "https://video.googlevideo.com/sample.mp4", "filesize": 1000,
            "vcodec": "h264", "acodec": "aac", "height": 720, "width": 1280}
    info.update(changes)
    return info


def tiktok_post(**changes):
    info = video_info(id="7714294041059282182", extractor="TikTok", extractor_key="TikTok",
                      webpage_url=TIKTOK_URL, original_url=TIKTOK_URL, timestamp=1_600_000_000,
                      duration=21, is_live=None, live_status=None,
                      formats=[video_info(format_id="post", url="https://v16.tiktokcdn.com/post.mp4")])
    info.update(changes)
    return info


def response(url, status=200, headers=None, chunks=()):
    result = Mock(url=url, status_code=status, headers=headers or {})
    result.__enter__ = Mock(return_value=result)
    result.__exit__ = Mock(return_value=False)
    result.iter_content.return_value = iter(chunks)
    return result


class MediaSafety(unittest.TestCase):
    def setUp(self):
        from backend import config
        from backend.tools import media_download as media
        from backend.common import UserError, Work
        self.config, self.media, self.UserError = config, media, UserError
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.work = Work(self.folder, config.MEDIA_MAX_BYTES)
        enabled = patch.object(config, "MEDIA_ENABLED", True)
        enabled.start()
        self.addCleanup(enabled.stop)

    def metadata(self, info, download=True, url=URL):
        downloader = Mock()
        downloader.__enter__ = Mock(return_value=downloader)
        downloader.__exit__ = Mock(return_value=False)
        downloader.extract_info.return_value = info
        with patch("yt_dlp.YoutubeDL", return_value=downloader):
            result = self.media.yt_metadata(url, "http://127.0.0.1:1234", **({"outtmpl": "unused"} if download else {}))
        return result, downloader

    def test_tiktok_recorded_post_requires_positive_evidence(self):
        info = tiktok_post()
        result, downloader = self.metadata(info, url=TIKTOK_URL)
        downloader.process_info.assert_called_once_with(info)
        self.assertIsNone(result["is_live"])
        self.assertIsNone(result["live_status"])

    def test_tiktok_live_upcoming_and_contradictory_metadata_rejected(self):
        for changes in [{"is_live": True}, {"is_upcoming": True}, {"was_live": True},
                        {"live_status": "is_live"}, {"live_status": "is_upcoming"},
                        {"live_status": "post_live"}, {"live_status": "was_live"},
                        {"live_status": "not_live", "is_live": True},
                        {"extractor_key": "TikTokLive", "is_live": False, "live_status": "not_live"},
                        {"extractor": "tiktok:live", "is_live": False},
                        {"_type": "playlist", "entries": []}, {"_type": "multi_video"}]:
            with self.subTest(changes=changes), self.assertRaises(self.UserError):
                self.metadata(tiktok_post(**changes), url=TIKTOK_URL)

    def test_tiktok_missing_or_mismatched_identity_rejected(self):
        for changes in [{"extractor_key": None}, {"extractor_key": "Generic"},
                        {"extractor_key": "TikTokUser"}, {"extractor": None},
                        {"id": "123"}, {"id": 7714294041059282182}, {"webpage_url": None},
                        {"webpage_url": TIKTOK_URL.replace("7714294041059282182", "123")},
                        {"webpage_url": "https://127.0.0.1/video/7714294041059282182"},
                        {"original_url": URL}]:
            with self.subTest(changes=changes), self.assertRaises(self.UserError):
                self.metadata(tiktok_post(**changes), url=TIKTOK_URL)
        for url in [URL, "https://www.instagram.com/reel/sample/", "https://vt.tiktok.com/sample/",
                    TIKTOK_URL.replace("/video/", "/photo/"), "https://www.tiktok.com/@sample/live"]:
            with self.subTest(url=url), self.assertRaises(self.UserError):
                self.media.validate_video(tiktok_post(), url)

    def test_tiktok_ambiguous_time_status_and_source_rejected(self):
        for changes in [{"timestamp": None}, {"timestamp": True}, {"timestamp": 0},
                        {"timestamp": float("nan")}, {"timestamp": float("inf")},
                        {"timestamp": 10 ** 400}, {"timestamp": "1600000000"},
                        {"duration": None}, {"duration": 181}, {"is_live": 0},
                        {"is_live": "false"}, {"live_status": "unknown"}, {"formats": []}]:
            with self.subTest(changes=changes), self.assertRaises(self.UserError):
                self.metadata(tiktok_post(**changes), url=TIKTOK_URL)
        with patch.object(self.media.time, "time", return_value=1_500_000_000), self.assertRaises(self.UserError):
            self.media.validate_video(tiktok_post(), TIKTOK_URL)
        for changes in [{"filesize": None}, {"filesize": 50_000_001}, {"protocol": "m3u8_native"},
                        {"height": 2160}, {"vcodec": "none"}, {"has_drm": True},
                        {"url": "http://v16.tiktokcdn.com/post.mp4"}, {"url": "https://127.0.0.1/post.mp4"},
                        {"url": "https://user:pass@v16.tiktokcdn.com/post.mp4"}]:
            source = video_info(url="https://v16.tiktokcdn.com/post.mp4")
            source.update(changes)
            with self.subTest(source=changes), self.assertRaises(self.UserError):
                self.media.validate_video(tiktok_post(formats=[source]), TIKTOK_URL)

    def test_other_platforms_still_require_explicit_non_live_status(self):
        for url, extractor in [(URL, "Youtube"), ("https://www.instagram.com/reel/sample/", "Instagram")]:
            for changes in [{}, {"is_live": True}, {"live_status": "is_upcoming"}, {"was_live": True}]:
                info = video_info(extractor=extractor, extractor_key=extractor, is_live=None, live_status=None)
                info.update(changes)
                with self.subTest(url=url, changes=changes), self.assertRaises(self.UserError):
                    self.media.validate_video(info, url)
            self.media.validate_video(video_info(extractor=extractor, is_live=False, live_status=None), url)
            self.media.validate_video(video_info(extractor=extractor, is_live=None, live_status="not_live"), url)

    def test_tiktok_unverifiable_post_never_starts_download(self):
        downloader = Mock()
        downloader.__enter__ = Mock(return_value=downloader)
        downloader.__exit__ = Mock(return_value=False)
        downloader.extract_info.return_value = tiktok_post(timestamp=None)
        with patch("yt_dlp.YoutubeDL", return_value=downloader), self.assertRaises(self.UserError):
            self.media.yt_metadata(TIKTOK_URL, "proxy", outtmpl="unused")
        downloader.process_info.assert_not_called()

    def test_duration_boundary_and_unverifiable_metadata(self):
        self.metadata(video_info())
        for duration in [180.01, 181, None, 0, -1, float("nan"), float("inf"), 10 ** 400, "180", True]:
            with self.subTest(duration=duration), self.assertRaises(self.UserError):
                self.metadata(video_info(duration=duration))

    def test_rejected_metadata_never_starts_a_download(self):
        downloader = Mock()
        downloader.__enter__ = Mock(return_value=downloader)
        downloader.__exit__ = Mock(return_value=False)
        for changes in [{"duration": 181}, {"is_live": True}, {"live_status": "is_upcoming"},
                        {"_type": "playlist", "entries": []}, {"_type": "multi_video"},
                        {"live_status": None, "is_live": None}, {"live_status": "post_live"}]:
            downloader.extract_info.return_value = video_info(**changes)
            with self.subTest(changes=changes), patch("yt_dlp.YoutubeDL", return_value=downloader):
                with self.assertRaises(self.UserError):
                    self.media.yt_metadata(URL, "proxy", outtmpl="unused")
            downloader.process_info.assert_not_called()

    def test_selected_format_size_resolution_and_protocol_limits(self):
        for changes in [{"height": 2160}, {"height": None}, {"width": 5000},
                        {"filesize": None}, {"filesize": 50_000_001},
                        {"filesize": None, "filesize_approx": 1000},
                        {"protocol": "m3u8_native"}, {"has_drm": True}, {"vcodec": None}]:
            with self.subTest(changes=changes), self.assertRaises(self.UserError):
                self.metadata(video_info(**changes))
        audio = video_info(vcodec="none", height=None, width=None, filesize=25_000_001)
        merged = video_info(requested_formats=[video_info(filesize=25_000_000), audio])
        with self.assertRaises(self.UserError):
            self.metadata(merged)
        self.metadata(video_info(filesize=50_000_000))

    def test_analysis_exposes_only_bounded_formats(self):
        info = video_info(formats=[video_info(), video_info(height=2160), video_info(filesize=None)])
        with patch.object(self.media, "yt_metadata", return_value=info), \
                patch.object(self.config, "FFMPEG", "unused"), patch.object(self.config, "FFPROBE", "unused"):
            detail, _ = self.media.post_info(URL, "YouTube", "proxy")
        self.assertEqual(detail["heights"], [720])

    def test_real_downloader_selector_restricts_best_available(self):
        import yt_dlp
        info = video_info()
        info.pop("url")
        info["formats"] = [video_info(format_id="720"), video_info(format_id="1080", height=1080, width=1920),
                           video_info(format_id="4k", height=2160, width=3840),
                           video_info(format_id="unknown", height=480, filesize=None)]
        info.update(extractor="controlled", webpage_url=URL)
        with yt_dlp.YoutubeDL({"quiet": True, "cachedir": False, "format": self.media.format_selector()}) as downloader:
            selected = downloader.process_ie_result(info, download=False)
        self.assertEqual(selected["height"], 1080)
        self.assertEqual(selected["format_id"], "1080")

    def test_requested_resolution_is_enforced_before_network_download(self):
        with patch.object(self.config, "FFMPEG", "unused-ffmpeg"), \
                patch.object(self.config, "FFPROBE", "unused-ffprobe"), \
                patch.object(self.media, "media_relay"), patch.object(self.media, "yt_metadata") as metadata:
            with self.assertRaisesRegex(self.UserError, "height must be between"):
                self.media.media_job({"url": URL, "action": "download", "height": 2160}, self.work)
        metadata.assert_not_called()

    def test_download_hook_stops_actual_aggregate_bytes(self):
        def download(url, proxy, **options):
            self.assertTrue(callable(options["format"]))
            hook = options["progress_hooks"][0]
            hook({"status": "downloading", "filename": "video", "downloaded_bytes": 30_000_000})
            hook({"status": "finished", "filename": "audio", "downloaded_bytes": 20_000_001})

        # The hook rejects the simulated download before either engine executes.
        with patch.object(self.config, "FFMPEG", "unused-ffmpeg"), \
                patch.object(self.config, "FFPROBE", "unused-ffprobe"), \
                patch.object(self.media, "media_relay"), patch.object(self.media, "yt_metadata", side_effect=download):
            with self.assertRaisesRegex(self.UserError, "50 MB"):
                self.media.media_job({"url": URL, "action": "download"}, self.work)

    def test_missing_ffprobe_rejects_before_network_download(self):
        with patch.object(self.config, "FFMPEG", "unused-ffmpeg"), \
                patch.object(self.config, "FFPROBE", None), \
                patch.object(self.media, "media_relay"), patch.object(self.media, "yt_metadata") as metadata:
            with self.assertRaisesRegex(self.UserError, "FFprobe is required"):
                self.media.media_job({"url": URL, "action": "download"}, self.work)
        metadata.assert_not_called()

    def test_portrait_quality_and_combined_source_budget(self):
        video = video_info(format_id="video", width=1080, height=1920, acodec="none", filesize=30_000_000)
        audio = video_info(format_id="audio", vcodec="none", acodec="aac", filesize=20_000_000)
        selected = next(self.media.format_selector("mp4", 1080)({"formats": [video, audio]}))
        self.assertEqual(selected["requested_formats"], [video, audio])
        self.assertEqual(self.media.video_quality(video), 1080)
        audio["filesize"] += 1
        with self.assertRaisesRegex(self.UserError, "1080p"):
            next(self.media.format_selector("mp4", 1080)({"formats": [video, audio]}))
        with self.assertRaisesRegex(self.UserError, "480p"):
            next(self.media.format_selector("mp4", 480)({"formats": [video_info()]}))

    def test_analysis_omits_unaffordable_split_and_missing_engines(self):
        info = video_info(formats=[video_info(),
                                  video_info(format_id="fullhd", height=1080, width=1920,
                                             acodec="none", filesize=40_000_000),
                                  video_info(format_id="audio", vcodec="none", filesize=15_000_000)])
        with patch.object(self.media, "yt_metadata", return_value=info), \
                patch.object(self.config, "FFMPEG", "unused"), patch.object(self.config, "FFPROBE", "unused"):
            detail, _ = self.media.post_info(URL, "YouTube", "proxy")
            self.assertEqual(detail["heights"], [720])
            with patch.object(self.config, "FFPROBE", None):
                detail, _ = self.media.post_info(URL, "YouTube", "proxy")
                self.assertEqual(detail["heights"], [])
                self.assertFalse(detail["audio"])

    def test_platform_urls_and_share_links(self):
        samples = [("https://youtu.be/abcdefghijk", "YouTube"),
                   ("https://youtube.com/shorts/abcdefghijk", "YouTube"),
                   ("https://www.tiktok.com/@sample/video/123", "TikTok"),
                   ("https://www.tiktok.com/@sample/photo/123", "TikTok"),
                   ("https://www.instagram.com/reel/sample/", "Instagram"),
                   ("https://www.instagram.com/p/sample/", "Instagram")]
        for address, platform in samples:
            with self.subTest(url=address):
                self.assertEqual(self.media.identify_url(address)[0], platform)
        for start, final, platform in [
                ("https://vt.tiktok.com/sample/", samples[2][0], "TikTok"),
                ("https://www.tiktok.com/t/sample/", samples[2][0], "TikTok"),
                ("https://www.instagram.com/share/reel/sample/", samples[4][0], "Instagram")]:
            with self.subTest(url=start), patch.object(self.media, "media_response") as opening:
                opening.return_value.__enter__.return_value.url = final
                self.assertEqual(self.media.resolve_shared_link(start, platform, "proxy"), final)

    def test_photo_selection_zip_and_aggregate_budget_for_both_platforms(self):
        from PIL import Image
        payload = io.BytesIO()
        Image.new("RGB", (32, 24), "navy").save(payload, format="JPEG")
        data = payload.getvalue()
        gallery = [("https://cdninstagram.com/1.jpg", {}), ("https://cdninstagram.com/2.jpg", {})]
        for address in ["https://www.instagram.com/p/sample/", "https://www.tiktok.com/@sample/photo/123"]:
            for output, pages in [("photo", "2"), ("zip", "1-2")]:
                with self.subTest(url=address, output=output), tempfile.TemporaryDirectory() as root:
                    from backend.common import Work
                    work = Work(Path(root), self.config.MEDIA_MAX_BYTES)
                    def remote(url, proxy):
                        return response(url, headers={"Content-Length": str(len(data))}, chunks=[data])
                    with patch.object(self.media, "media_relay"), \
                            patch.object(self.media, "post_info", return_value=({"kind": "photos"}, gallery)), \
                            patch.object(self.media, "media_response", side_effect=remote):
                        self.media.media_job({"url": address, "action": "download", "format": output, "pages": pages}, work)
                    result = work.output / work.results[0]["file"]
                    if output == "zip":
                        with ZipFile(result) as archive:
                            self.assertEqual(archive.namelist(), ["photo-1.jpg", "photo-2.jpg"])
                            self.assertEqual(archive.read("photo-2.jpg"), data)
                    else:
                        self.assertEqual(result.read_bytes(), data)
                    self.assertLessEqual(result.stat().st_size, 50_000_000)
        self.work.max_output = len(data) * 2 - 1
        with patch.object(self.media, "media_response", side_effect=remote):
            self.media.download_photo(gallery[0][0], "proxy", self.work, 1)
            with self.assertRaises(self.UserError):
                self.media.download_photo(gallery[1][0], "proxy", self.work, 2)

    def test_real_downloader_merges_1080p_and_extracts_each_mp3_bitrate(self):
        import copy
        import yt_dlp
        from yt_dlp.networking import Response
        from backend.common import Work
        if not self.config.FFMPEG or not self.config.FFPROBE:
            self.skipTest("FFmpeg and FFprobe required")
        fixture = self.folder / "native.mp4"
        subprocess.run([self.config.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=24",
                        "-f", "lavfi", "-i", "sine=frequency=440", "-t", "1", "-threads", "2",
                        "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(fixture)], check=True, timeout=30)
        tracks = {}
        for name, args in [("video.mp4", ["-an", "-c:v", "copy"]), ("audio.m4a", ["-vn", "-c:a", "copy"])]:
            path = self.folder / name
            subprocess.run([self.config.FFMPEG, "-v", "error", "-i", str(fixture), *args, str(path)], check=True, timeout=15)
            tracks["https://video.googlevideo.com/" + name] = path.read_bytes()
        formats = [video_info(format_id="video", url=list(tracks)[0], height=1080, width=1920,
                              ext="mp4", acodec="none", filesize=len(list(tracks.values())[0])),
                   video_info(format_id="audio", url=list(tracks)[1], vcodec="none", ext="m4a",
                              filesize=len(list(tracks.values())[1]))]
        metadata = video_info(duration=1, formats=formats, extractor="controlled", webpage_url=URL)
        metadata.pop("url")
        def extract(downloader, url, **options):
            return downloader.process_ie_result(copy.deepcopy(metadata), download=False)
        def remote(downloader, request):
            data = tracks[request.url]
            return Response(io.BytesIO(data), request.url, {"Content-Length": str(len(data))})
        for address in [URL, "https://www.tiktok.com/@sample/video/123", "https://www.instagram.com/reel/sample/"]:
            for output, bitrate in [("mp4", 192), *[("mp3", rate) for rate in [128, 192, 256, 320]]]:
                with self.subTest(url=address, format=output, bitrate=bitrate), tempfile.TemporaryDirectory() as root:
                    work = Work(Path(root), self.config.MEDIA_MAX_BYTES)
                    with patch.object(self.media, "media_relay"), \
                            patch.object(yt_dlp.YoutubeDL, "extract_info", autospec=True, side_effect=extract), \
                            patch.object(yt_dlp.YoutubeDL, "urlopen", autospec=True, side_effect=remote), \
                            patch.object(self.media, "ffmpeg", wraps=self.media.ffmpeg) as encode:
                        self.media.media_job({"url": address, "action": "download", "format": output,
                                              "height": 1080, "audioBitrate": bitrate}, work)
                    target = work.output / work.results[0]["file"]
                    info = self.media.validate_local_media(target, output == "mp4")
                    self.assertTrue(any(stream["codec_type"] == "audio" for stream in info["streams"]))
                    if output == "mp4":
                        arguments = encode.call_args.args[1]
                        self.assertEqual(arguments[arguments.index("-c:v") + 1], "copy")
                        self.assertEqual(arguments[arguments.index("-c:a") + 1], "copy")
                        video = next(stream for stream in info["streams"] if stream["codec_type"] == "video")
                        self.assertEqual((video["width"], video["height"], video["codec_name"]), (1920, 1080, "h264"))
                    else:
                        audio = next(stream for stream in info["streams"] if stream["codec_type"] == "audio")
                        self.assertEqual(audio["codec_name"], "mp3")
                        self.assertEqual(int(audio["bit_rate"]), bitrate * 1000)

    def test_photo_size_checks_before_and_during_stream(self):
        address = "https://cdninstagram.com/photo.jpg"
        for headers in [{}, {"Content-Length": "unknown"}, {"Content-Length": "50000001"}]:
            remote = response(address, headers=headers)
            with self.subTest(headers=headers), patch.object(self.media, "media_response") as opening:
                opening.return_value.__enter__.return_value = remote
                with self.assertRaises(self.UserError):
                    self.media.download_photo(address, "proxy", self.work, 1)
                remote.iter_content.assert_not_called()
        self.work.max_output = 8
        remote = response(address, headers={"Content-Length": "8"}, chunks=[b"1234", b"56789"])
        with patch.object(self.media, "media_response") as opening:
            opening.return_value.__enter__.return_value = remote
            with self.assertRaises(self.UserError):
                self.media.download_photo(address, "proxy", self.work, 1)
        self.assertEqual((self.folder / "photo-1.bin").read_bytes(), b"1234")

    def test_media_output_cap_does_not_change_other_tools(self):
        from backend.common import Work
        normal = self.folder / "normal"
        normal.mkdir()
        self.assertEqual(Work(normal).max_output, self.config.MAX_OUTPUT)
        self.assertEqual(self.work.max_output, min(50_000_000, self.config.MAX_OUTPUT))
        self.work.max_output = 8
        target = self.work.path("oversize.bin")
        target.write_bytes(b"123456789")
        with self.assertRaises(self.UserError):
            self.work.add(target)

    def test_unsupported_and_playlist_urls(self):
        for address in ["http://youtube.com/watch?v=abcdefghijk", "https://127.0.0.1/",
                        "https://youtube.com.evil.test/watch?v=abcdefghijk",
                        "https://youtube.com/playlist?list=abc", URL + "&list=abc", URL + "&list=",
                        "https://user:pass@youtube.com/watch?v=abcdefghijk"]:
            with self.subTest(address=address), self.assertRaises(self.UserError):
                self.media.identify_url(address)

    def test_private_mixed_ipv6_and_non_allowlisted_destinations(self):
        for address in ["127.0.0.1", "10.0.0.1", "169.254.169.254", "192.168.1.1", "::1", "::ffff:127.0.0.1"]:
            answers = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
                       (socket.AF_INET6 if ":" in address else socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))]
            with self.subTest(address=address), patch.object(self.media.socket, "getaddrinfo", return_value=answers):
                with self.assertRaises(OSError):
                    self.media.public_endpoints("www.youtube.com", 443)
        for host, port in [("example.com", 443), ("youtube.com", 80)]:
            with self.assertRaises(OSError):
                self.media.public_endpoints(host, port)

    def test_relay_pins_checked_ip_and_rechecks_new_connections(self):
        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))]
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        handler = object.__new__(self.media.Relay)
        handler.path = "www.youtube.com:443"
        handler.server = Mock(budget=1000, budget_lock=self.media.threading.Lock())
        handler.connection = Mock()
        handler.send_response, handler.end_headers, handler.send_error = Mock(), Mock(), Mock()
        remote = Mock()
        remote.__enter__ = Mock(return_value=remote)
        remote.__exit__ = Mock(return_value=False)
        with patch.object(self.media.socket, "getaddrinfo", side_effect=[public, private]) as dns, \
                patch.object(self.media.socket, "socket", return_value=remote) as connect, \
                patch.object(self.media.select, "select", return_value=([], [], [])):
            handler.do_CONNECT()
            remote.connect.assert_called_once_with(("8.8.8.8", 443))
            handler.do_CONNECT()
            self.assertEqual(dns.call_count, 2)
            self.assertEqual(connect.call_count, 1)
            handler.send_error.assert_called_once()

    def test_relay_stops_forwarding_when_budget_exhausted(self):
        handler = object.__new__(self.media.Relay)
        handler.path = "www.youtube.com:443"
        handler.server = Mock(budget=8, budget_lock=self.media.threading.Lock())
        handler.connection = Mock()
        handler.connection.recv.return_value = b"123456789"
        handler.send_response, handler.end_headers = Mock(), Mock()
        remote = Mock()
        remote.__enter__ = Mock(return_value=remote)
        remote.__exit__ = Mock(return_value=False)
        with patch.object(self.media, "public_endpoints", return_value=[(2, 1, 6, "", ("8.8.8.8", 443))]), \
                patch.object(self.media.socket, "socket", return_value=remote), \
                patch.object(self.media.select, "select", return_value=([handler.connection], [], [])):
            handler.do_CONNECT()
        remote.sendall.assert_not_called()

    def test_redirects_are_validated_before_next_request(self):
        start = "https://vm.tiktok.com/abc/"
        for destination in ["http://www.tiktok.com/x", "https://127.0.0.1/x", "https://evil.test/x",
                            "https://user:pass@www.tiktok.com/x"]:
            session = Mock()
            session.__enter__ = Mock(return_value=session)
            session.__exit__ = Mock(return_value=False)
            session.get.return_value = response(start, 302, {"Location": destination})
            with self.subTest(destination=destination), patch.object(self.media.requests, "Session", return_value=session):
                with self.assertRaises(self.UserError):
                    with self.media.media_response(start, "proxy"):
                        self.fail("Blocked redirect yielded a response")
            self.assertEqual(session.get.call_count, 1)

    def test_safe_redirect_and_redirect_loop(self):
        start = "https://vm.tiktok.com/abc/"
        final = "https://www.tiktok.com/@sample/video/123"
        session = Mock()
        session.__enter__ = Mock(return_value=session)
        session.__exit__ = Mock(return_value=False)
        session.get.side_effect = [response(start, 302, {"Location": final}), response(final)]
        with patch.object(self.media.requests, "Session", return_value=session):
            self.assertEqual(self.media.resolve_shared_link(start, "TikTok", "proxy"), final)
        self.assertFalse(session.trust_env)
        self.assertFalse(session.get.call_args.kwargs["allow_redirects"])
        session.get.side_effect = None
        session.get.return_value = response(start, 302, {"Location": start})
        session.get.reset_mock()
        with patch.object(self.media.requests, "Session", return_value=session):
            with self.assertRaises(self.UserError):
                with self.media.media_response(start, "proxy"):
                    self.fail("Redirect loop was accepted")
        self.assertEqual(session.get.call_count, 6)

    def test_local_probe_rejects_false_duration_and_dimensions(self):
        path = self.folder / "source.mp4"
        path.write_bytes(b"source")
        audio = {"codec_type": "audio", "codec_name": "aac"}
        video = {"codec_type": "video", "codec_name": "h264", "height": 720, "width": 1280}
        for info in [{"duration": 181, "streams": [audio, video]},
                     {"duration": 5, "streams": [audio, {**video, "height": 2160}]},
                     {"duration": 5, "streams": [audio, {"codec_type": "video"}]},
                     {"duration": 5, "streams": [video]}]:
            with self.subTest(info=info), patch.object(self.media, "media_metadata", return_value=info):
                with self.assertRaises(self.UserError):
                    self.media.validate_local_media(path, True)

    def test_disabled_worker_makes_no_network_requests(self):
        with patch.object(self.config, "MEDIA_ENABLED", False), patch.object(self.media, "media_relay") as relay:
            with self.assertRaisesRegex(self.UserError, "disabled"):
                self.media.media_job({"url": URL}, self.work)
        relay.assert_not_called()

    def test_defaults_remain_disabled_and_stricter_global_cap_applies(self):
        environment = os.environ.copy()
        environment.pop("FILEFORGE_MEDIA_ENABLED", None)
        environment["FILEFORGE_MAX_OUTPUT_MB"] = "1"
        result = subprocess.run([sys.executable, "-B", "-c",
                                 "from backend import config; print(config.MEDIA_ENABLED, config.MEDIA_MAX_BYTES)"],
                                env=environment, capture_output=True, text=True, check=True, timeout=10)
        self.assertEqual(result.stdout.strip(), "False 1048576")

    def test_controlled_downloads_produce_real_mp4_and_mp3(self):
        if not self.config.FFMPEG or not self.config.FFPROBE:
            self.skipTest("FFmpeg and FFprobe required")
        fixture = self.folder / "fixture.mp4"
        subprocess.run([self.config.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=size=160x120:rate=10",
                        "-f", "lavfi", "-i", "sine=frequency=440", "-t", "1", "-c:v", "libx264",
                        "-c:a", "aac", str(fixture)], check=True, timeout=30)

        def download(url, proxy, **options):
            (self.folder / "remote.mp4").write_bytes(fixture.read_bytes())
            options["progress_hooks"][0]({"status": "finished", "filename": "remote.mp4",
                                           "downloaded_bytes": fixture.stat().st_size})
            return video_info()

        for output_format in ["mp4", "mp3"]:
            with self.subTest(format=output_format), patch.object(self.media, "media_relay"), \
                    patch.object(self.media, "yt_metadata", side_effect=download):
                self.media.media_job({"url": URL, "action": "download", "format": output_format}, self.work)
            output = self.work.output / self.work.results[-1]["file"]
            self.assertEqual(output.suffix, "." + output_format)
            self.assertLess(output.stat().st_size, 50_000_000)
            info = self.media.validate_local_media(output, output_format == "mp4")
            if output_format == "mp3":
                self.assertTrue(any(stream["codec_name"] == "mp3" for stream in info["streams"]))

        with patch.object(self.media, "media_relay"), \
                patch.object(self.media, "yt_metadata", side_effect=download):
            with self.assertRaisesRegex(self.UserError, "does not match the requested resolution"):
                self.media.media_job({"url": URL, "action": "download", "format": "mp4", "height": 1080}, self.work)


class MediaScheduling(unittest.IsolatedAsyncioTestCase):
    async def test_worker_start_failure_cleans_files_and_releases_media_slot(self):
        from backend import config
        from backend.jobs import JobManager, STOP
        with tempfile.TemporaryDirectory() as root, patch.object(config, "STORAGE", Path(root)):
            manager = JobManager()
            job_id = manager.reserve()
            folder = Path(root) / job_id
            folder.mkdir()
            (folder / "scratch").write_bytes(b"partial")
            manager.submit(job_id, "media")
            manager.queue.put_nowait(STOP)
            with patch.object(manager, "execute", new=AsyncMock(side_effect=OSError("fixture failure"))):
                await manager.work()
            self.assertFalse(folder.exists())
            self.assertFalse(manager.active)
            self.assertEqual(manager.jobs[job_id]["status"], "failed")
            self.assertTrue(manager.submit(manager.reserve(), "media"))

    async def test_one_media_slot_including_cancel_cleanup_and_other_tools(self):
        from backend.jobs import JobManager
        manager = JobManager()
        first, second, image = manager.reserve(), manager.reserve(), manager.reserve()
        self.assertTrue(manager.submit(first, "media"))
        self.assertFalse(manager.submit(second, "media"))
        self.assertTrue(manager.submit(image, "image-convert"))
        manager.cancel(first)
        self.assertFalse(manager.submit(second, "media"))
        manager.active.discard(first)
        self.assertTrue(manager.submit(second, "media"))

    async def test_cancellation_and_timeout_kill_process_tree_and_clean_files(self):
        from backend import config
        from backend.jobs import JobManager
        for cancel in [True, False]:
            with self.subTest(cancel=cancel), tempfile.TemporaryDirectory() as root:
                storage = Path(root)
                manager = JobManager()
                job_id = manager.reserve()
                folder = storage / job_id
                folder.mkdir()
                (folder / "partial.bin").write_bytes(b"partial")
                manager.submit(job_id, "media")
                heartbeat = storage / "heartbeat"
                child = "from pathlib import Path; import time\np=Path(" + repr(str(heartbeat)) + ")\nwhile True:\n p.write_text(str(time.time()))\n time.sleep(.05)"
                script = "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c'," + repr(child) + "]); time.sleep(30)"
                create = asyncio.create_subprocess_exec
                processes = []

                async def start(*args, **kwargs):
                    process = await create(sys.executable, "-c", script, **kwargs)
                    processes.append(process)
                    return process

                async def dispatch(*args, **kwargs):
                    if args[0] == "taskkill.exe":
                        return await create(*args, **kwargs)
                    return await start(*args, **kwargs)

                with patch.object(config, "STORAGE", storage), patch.object(config, "TIMEOUT", 30 if cancel else 2), \
                        patch("backend.jobs.asyncio.create_subprocess_exec", side_effect=dispatch):
                    task = asyncio.create_task(manager.execute(job_id))
                    try:
                        for _ in range(100):
                            if heartbeat.exists():
                                break
                            await asyncio.sleep(.05)
                        self.assertTrue(heartbeat.exists())
                        if cancel:
                            manager.cancel(job_id)
                        await asyncio.wait_for(task, 10)
                    finally:
                        for process in processes:
                            if process.returncode is None:
                                await manager.kill(process)
                                await process.wait()
                self.assertIsNotNone(processes[0].returncode)
                self.assertEqual(manager.jobs[job_id]["status"], "cancelled" if cancel else "failed")
                self.assertFalse(folder.exists())
                previous = heartbeat.read_text()
                await asyncio.sleep(.2)
                self.assertEqual(heartbeat.read_text(), previous, "Child continued after cancellation/timeout")


class MediaAPI(unittest.TestCase):
    def test_disabled_api_and_busy_media_rejections_clean_reservations(self):
        import json
        from fastapi.testclient import TestClient
        from backend import config
        from backend.app import app
        from backend.jobs import JobManager

        with tempfile.TemporaryDirectory() as root, patch.object(config, "STORAGE", Path(root)), \
                patch("backend.app.jobs", JobManager()) as manager:
            # Keep submitted jobs queued so admission is deterministic and makes no network requests.
            async def no_workers():
                config.STORAGE.mkdir(exist_ok=True)
            async def stop():
                pass
            with patch.object(manager, "start", side_effect=no_workers), patch.object(manager, "stop", side_effect=stop):
                with TestClient(app) as client:
                    payload = [("tool", (None, "media")), ("options", (None, json.dumps({"url": URL})))]
                    with patch.object(config, "MEDIA_ENABLED", False):
                        self.assertEqual(client.post("/api/jobs", files=payload).status_code, 503)
                    self.assertFalse(manager.active)
                    self.assertFalse(list(Path(root).iterdir()))
                    with patch.object(config, "MEDIA_ENABLED", True):
                        first = client.post("/api/jobs", files=payload)
                        self.assertEqual(first.status_code, 202)
                        second = client.post("/api/jobs", files=payload)
                        self.assertEqual(second.status_code, 503)
                        self.assertIn("media job", second.json()["detail"])
                        self.assertEqual(len(manager.active), 1)
                        self.assertEqual(len(list(Path(root).iterdir())), 1)
                        normal = [("tool", (None, "image-convert")), ("files", ("test.png", b"fixture"))]
                        self.assertEqual(client.post("/api/jobs", files=normal).status_code, 202)


if __name__ == "__main__":
    unittest.main()
