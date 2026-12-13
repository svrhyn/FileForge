import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import PlainTextResponse
from starlette.routing import Route

import fileforge_local as local


class LocalLauncher(unittest.TestCase):
    def test_media_requires_explicit_flag_and_settings_stay_process_local(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "dist").mkdir()
            (root / "dist" / "index.html").write_text("fixture")
            with patch.object(local, "ROOT", root), \
                    patch.object(local, "installed_engine", side_effect=lambda name: "/installed/" + name), \
                    patch.dict(os.environ, FILEFORGE_MEDIA_ENABLED="1"):
                before = dict(os.environ)
                disabled = local.local_environment(False)
                enabled = local.local_environment(True)
                self.assertEqual(dict(os.environ), before)
            self.assertEqual(disabled["FILEFORGE_MEDIA_ENABLED"], "0")
            self.assertEqual(enabled["FILEFORGE_MEDIA_ENABLED"], "1")
            self.assertEqual(enabled["FILEFORGE_STORAGE"], str(root / ".fileforge" / "local"))
            self.assertEqual(enabled["FILEFORGE_WORKERS"], "1")
            self.assertEqual(enabled["FILEFORGE_TIMEOUT_SECONDS"], "300")
            self.assertFalse(any("MEDIA_MAX" in key for key in enabled))

    def test_missing_build_or_explicit_missing_engine_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(local, "ROOT", Path(directory)):
            with self.assertRaisesRegex(RuntimeError, "Build the frontend"):
                local.local_environment(True)
        with patch.dict(os.environ, FILEFORGE_FFPROBE="missing-explicit-engine"), \
                patch.object(local.shutil, "which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "Installed ffprobe"):
                local.installed_engine("ffprobe")

    def test_foreign_hosts_origins_and_cross_site_requests_never_reach_app(self):
        calls = []

        async def endpoint(request):
            calls.append(request.url.path)
            return PlainTextResponse("local")

        app = BaseHTTPMiddleware(Starlette(routes=[Route("/", endpoint)]), dispatch=local.loopback_requests)
        with TestClient(app, base_url=local.ORIGIN) as client:
            for headers in ({"Host": "attacker.invalid:8765"}, {"Host": "localhost:8765"},
                            {"Host": "127.0.0.1:9999"}, {"Origin": "https://attacker.invalid"},
                            {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"}):
                self.assertEqual(client.get("/", headers=headers).status_code, 403)
            self.assertFalse(calls)
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/", headers={"Origin": local.ORIGIN}).status_code, 200)

    def test_launcher_does_not_accept_public_bind_arguments(self):
        with self.assertRaises(SystemExit) as result:
            local.main(["--host", "0.0.0.0"])
        self.assertEqual(result.exception.code, 2)
