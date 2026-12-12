import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch


URL = "https://www.youtube.com/watch?v=abcdefghijk"


def video_info(**changes):
    info = {"id": "abcdefghijk", "title": "Controlled sample", "duration": 180,
            "is_live": False, "live_status": "not_live", "protocol": "https",
            "url": "https://video.googlevideo.com/sample.mp4", "filesize": 1000,
            "vcodec": "h264", "acodec": "aac", "height": 720, "width": 1280}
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
        from backend import config, media
        from backend.common import UserError, Work
        self.config, self.media, self.UserError = config, media, UserError
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.work = Work(self.folder, config.MEDIA_MAX_BYTES)
        enabled = patch.object(config, "MEDIA_ENABLED", True)
        enabled.start()
        self.addCleanup(enabled.stop)

    def metadata(self, info, download=True):
        downloader = Mock()
        downloader.__enter__ = Mock(return_value=downloader)
        downloader.__exit__ = Mock(return_value=False)
        downloader.extract_info.return_value = info
        with patch("yt_dlp.YoutubeDL", return_value=downloader):
            result = self.media.yt_metadata(URL, "http://127.0.0.1:1234", **({"outtmpl": "unused"} if download else {}))
        return result, downloader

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
        for changes in [{"height": 1080}, {"height": None}, {"width": 5000},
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
        info = video_info(formats=[video_info(), video_info(height=1080), video_info(filesize=None)])
        with patch.object(self.media, "yt_metadata", return_value=info):
            detail, _ = self.media.post_info(URL, "YouTube", "proxy")
        self.assertEqual(detail["heights"], [720])

    def test_real_downloader_selector_restricts_best_available(self):
        import yt_dlp
        info = video_info()
        info.pop("url")
        info["formats"] = [video_info(format_id="720"), video_info(format_id="1080", height=1080),
                           video_info(format_id="unknown", height=480, filesize=None)]
        info.update(extractor="controlled", webpage_url=URL)
        with yt_dlp.YoutubeDL({"quiet": True, "cachedir": False, "format": self.media.format_selector()}) as downloader:
            selected = downloader.process_ie_result(info, download=False)
        self.assertEqual(selected["height"], 720)
        self.assertEqual(selected["format_id"], "720")

    def test_requested_resolution_is_enforced_before_network_download(self):
        with patch.object(self.config, "FFMPEG", "unused-ffmpeg"), \
                patch.object(self.config, "FFPROBE", "unused-ffprobe"), \
                patch.object(self.media, "media_relay"), patch.object(self.media, "yt_metadata") as metadata:
            with self.assertRaisesRegex(self.UserError, "height must be between"):
                self.media.media_job({"url": URL, "action": "download", "height": 1080}, self.work)
        metadata.assert_not_called()

    def test_download_hook_stops_actual_aggregate_bytes(self):
        def download(url, proxy, **options):
            self.assertIn("height<=720", options["format"])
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
                     {"duration": 5, "streams": [audio, {**video, "height": 1080}]},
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
