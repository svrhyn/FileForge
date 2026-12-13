from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
import subprocess
import unittest
from unittest.mock import Mock, patch

from ci import tiktok_fixtures as fixtures


def offline_container():
    return {"HostConfig": {
        "NetworkMode": "none", "ReadonlyRootfs": True, "CapDrop": ["ALL"],
        "SecurityOpt": ["no-new-privileges"], "Privileged": False,
        "Memory": 1_073_741_824, "MemorySwap": 1_073_741_824,
        "NanoCpus": 1_000_000_000, "PidsLimit": 128,
        "Tmpfs": {"/work": "rw,nosuid,nodev,noexec,size=268435456,uid=10001,gid=10001",
                  "/tmp": "rw,nosuid,nodev,noexec,size=67108864,uid=10001,gid=10001"}},
        "Config": {"User": "10001:10001", "Env": ["FILEFORGE_MEDIA_ENABLED=0"]},
        "Mounts": []}


class OfflineCISafety(unittest.TestCase):
    def test_fixture_console_output_cannot_corrupt_or_disclose_report(self):
        class NoisyFixture(unittest.TestCase):
            def runTest(self):
                print("private fixture output")

        output, errors = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, FILEFORGE_MEDIA_ENABLED="0"), \
                patch.object(fixtures.socket, "if_nameindex", return_value=[(1, "lo")]), \
                patch.object(fixtures.subprocess, "run"), \
                patch.object(fixtures.threading, "Thread"), \
                patch.object(fixtures, "cgroup_value", return_value=None), \
                patch.object(fixtures.unittest.defaultTestLoader, "discover",
                             return_value=unittest.TestSuite([NoisyFixture()])), \
                redirect_stdout(output), redirect_stderr(errors):
            self.assertEqual(fixtures.run_inside(), 0)
        report = fixtures.sanitized_report(output.getvalue())
        self.assertEqual(report["tests"], 1)
        self.assertEqual(errors.getvalue(), "")
        self.assertNotIn("private fixture output", output.getvalue())

    def test_unsafe_runtime_configuration_is_rejected(self):
        fixtures.verify_container(offline_container())
        for field, value in [("NetworkMode", "bridge"), ("Privileged", True),
                             ("ReadonlyRootfs", False), ("CapDrop", []),
                             ("SecurityOpt", []), ("Memory", 0), ("MemorySwap", -1),
                             ("NanoCpus", 0), ("PidsLimit", 0), ("PidMode", "host"),
                             ("IpcMode", "host"), ("Binds", ["/:/host"]),
                             ("PortBindings", {"8000/tcp": [{}]}),
                             ("Devices", [{"PathOnHost": "/dev/sda"}])]:
            with self.subTest(field=field):
                info = offline_container()
                info["HostConfig"][field] = value
                with self.assertRaises(RuntimeError):
                    fixtures.verify_container(info)
        for field, value in [("User", "0"), ("Env", ["FILEFORGE_MEDIA_ENABLED=1"])]:
            info = offline_container()
            info["Config"][field] = value
            with self.assertRaises(RuntimeError):
                fixtures.verify_container(info)
        info = offline_container()
        info["Mounts"] = [{"Type": "bind", "Destination": "/run/docker.sock"}]
        with self.assertRaises(RuntimeError):
            fixtures.verify_container(info)
        info = offline_container()
        info["HostConfig"]["Tmpfs"]["/work"] = "size=10g"
        with self.assertRaises(RuntimeError):
            fixtures.verify_container(info)

    def test_report_rejects_media_urls_text_and_invalid_numbers(self):
        report = dict.fromkeys(fixtures.METRICS, 0)
        report["memory_peak_bytes"] = None
        self.assertEqual(fixtures.sanitized_report(json.dumps(report)), report)
        for changes in [{"caption": "private text"}, {"seconds": "https://example.com"},
                        {"seconds": float("nan")}, {"seconds": float("inf")},
                        {"tests": True}, {"tests": -1}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                fixtures.sanitized_report(json.dumps(report | changes))

    def test_verification_failure_never_starts_container_and_removes_it(self):
        unsafe = offline_container()
        unsafe["HostConfig"]["NetworkMode"] = "host"
        with patch.dict(os.environ, TEST_CONTAINER="fileforge-tiktok-test"), \
                patch.object(fixtures.subprocess, "run", side_effect=[
                    Mock(), Mock(stdout=json.dumps([unsafe])), Mock()]) as run:
            with self.assertRaises(RuntimeError):
                fixtures.run_host()
        commands = [call.args[0] for call in run.call_args_list]
        self.assertFalse(any(command[1] == "start" for command in commands))
        self.assertEqual(commands[-1], ["docker", "rm", "--force", "fileforge-tiktok-test"])

    def test_timeout_removes_container_and_all_its_subprocesses(self):
        with patch.dict(os.environ, TEST_CONTAINER="fileforge-tiktok-test"), \
                patch.object(fixtures.subprocess, "run", side_effect=[
                    Mock(), Mock(stdout=json.dumps([offline_container()])),
                    subprocess.TimeoutExpired("docker", 420), Mock()]) as run:
            with self.assertRaises(subprocess.TimeoutExpired):
                fixtures.run_host()
        self.assertEqual(run.call_args.args[0], ["docker", "rm", "--force", "fileforge-tiktok-test"])

    def test_inside_refuses_enabled_media_before_running_fixtures(self):
        with patch.dict(os.environ, FILEFORGE_MEDIA_ENABLED="1"), \
                patch.object(fixtures.unittest.defaultTestLoader, "discover") as discover:
            with self.assertRaises(RuntimeError):
                fixtures.run_inside()
        discover.assert_not_called()

    def test_network_preflight_failures_prevent_fixture_discovery(self):
        for interfaces in [[(1, "lo"), (2, "eth0")], [(1, "lo")]]:
            with self.subTest(interfaces=interfaces), \
                    patch.dict(os.environ, FILEFORGE_MEDIA_ENABLED="0"), \
                    patch.object(fixtures.socket, "if_nameindex", return_value=interfaces), \
                    patch.object(fixtures.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "probe")), \
                    patch.object(fixtures.unittest.defaultTestLoader, "discover") as discover:
                with self.assertRaises((RuntimeError, subprocess.CalledProcessError)):
                    fixtures.run_inside()
                discover.assert_not_called()

    def test_failed_fixture_report_cannot_become_a_green_run(self):
        report = dict.fromkeys(fixtures.METRICS, 0) | {"tests": 51, "failures": 1}
        with patch.dict(os.environ, TEST_CONTAINER="fileforge-tiktok-test"), \
                patch.object(fixtures.subprocess, "run", side_effect=[
                    Mock(), Mock(stdout=json.dumps([offline_container()])),
                    Mock(returncode=0, stdout=json.dumps(report)), Mock()]), \
                patch("builtins.print"):
            self.assertEqual(fixtures.run_host(), 1)
