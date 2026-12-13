import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient


class MediaShutdown(unittest.TestCase):
    def setUp(self):
        from backend import config
        from backend.app import app
        from backend.jobs import JobManager

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.storage = Path(self.temp.name)
        self.manager = JobManager()

        async def no_workers():
            pass

        for context in (patch.object(config, "MEDIA_ENABLED", False),
                        patch.object(config, "STORAGE", self.storage),
                        patch("backend.app.jobs", self.manager),
                        patch.object(self.manager, "start", side_effect=no_workers),
                        patch.object(self.manager, "stop", side_effect=no_workers)):
            context.start()
            self.addCleanup(context.stop)
        self.client = TestClient(app, base_url="https://fileforge-api-4ke5.onrender.com")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def completed_job(self, tool):
        identifier = self.manager.reserve()
        self.assertTrue(self.manager.submit(identifier, tool))
        folder = self.storage / identifier / "output"
        folder.mkdir(parents=True)
        (folder / "fixture.png").write_bytes(b"controlled output")
        item = {"file": "fixture.png", "name": "fixture.png"}
        self.manager.jobs[identifier].update(status="completed", results=[item], bundle=item,
                                              owner_id="alice", stage="private metadata")
        self.manager.active.discard(identifier)
        return identifier

    def test_direct_api_rejects_analysis_and_download_without_reserving_jobs(self):
        for action in ("analyze", "download"):
            for headers in ({}, {"Authorization": "Bearer untrusted-token"},
                            {"X-User-ID": "alice", "X-Forwarded-Host": "file-forge-tau.vercel.app"}):
                with self.subTest(action=action, headers=headers):
                    response = self.client.post("/api/jobs", headers=headers, files=[
                        ("tool", (None, "media")), ("options", (None, json.dumps({
                            "url": "https://vt.tiktok.com/ZSGrAXdVT/", "action": action})))])
                    self.assertEqual(response.status_code, 503)
        self.assertFalse(self.manager.active)
        self.assertFalse(self.manager.jobs)
        self.assertFalse(list(self.storage.iterdir()))

    def test_disabled_media_closes_every_existing_job_route(self):
        identifier = self.completed_job("media")
        routes = [("GET", ""), ("DELETE", ""), ("GET", "/files/0"),
                  ("GET", "/preview/0"), ("GET", "/bundle")]
        for user in (None, "alice", "bob"):
            headers = {"Authorization": "Bearer untrusted-" + user, "X-User-ID": user} if user else {}
            for method, suffix in routes:
                with self.subTest(user=user, method=method, suffix=suffix):
                    response = self.client.request(method, "/api/jobs/" + identifier + suffix,
                                                   headers=headers, params={"owner_id": "alice"})
                    self.assertEqual(response.status_code, 503)
                    self.assertNotIn(b"private metadata", response.content)
                    self.assertNotIn(b"controlled output", response.content)
        self.assertEqual(self.manager.jobs[identifier]["status"], "completed")

    def test_disabled_gate_does_not_read_running_media_progress(self):
        identifier = self.completed_job("media")
        self.manager.jobs[identifier]["status"] = "running"
        with patch.object(self.manager, "get") as read:
            self.assertEqual(self.client.get("/api/jobs/" + identifier).status_code, 503)
        read.assert_not_called()

    def test_non_media_results_and_job_routes_keep_existing_behavior(self):
        identifier = self.completed_job("image-convert")
        prefix = "/api/jobs/" + identifier
        self.assertEqual(self.client.get(prefix).status_code, 200)
        for suffix in ("/files/0", "/preview/0", "/bundle"):
            response = self.client.get(prefix + suffix)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, b"controlled output")
        self.assertEqual(self.client.delete(prefix).status_code, 200)
        self.assertEqual(self.client.get("/api/jobs/missing").status_code, 404)
