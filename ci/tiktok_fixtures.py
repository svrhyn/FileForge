"""Offline fallback only. There is deliberately no provider-download branch.

Docker's none network retains loopback for fixture servers. It does not satisfy
the stricter live-test requirement to block private upstreams including loopback.
Build-time package access is separate from this offline test container.
"""

from contextlib import redirect_stderr, redirect_stdout
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import unittest


IMAGE = "fileforge-tiktok-fixtures"
MEMORY_BYTES = 1_073_741_824
METRICS = {"tests", "failures", "errors", "skipped", "seconds", "cpu_seconds",
           "memory_peak_bytes", "scratch_peak_bytes"}


def container_command(name):
    return ["docker", "create", "--name", name, "--network", "none",
            "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--user", "10001:10001", "--memory", str(MEMORY_BYTES),
            "--memory-swap", str(MEMORY_BYTES), "--cpus", "1", "--pids-limit", "128",
            "--no-healthcheck", "--log-driver", "none",
            "--tmpfs", "/work:rw,nosuid,nodev,noexec,size=268435456,uid=10001,gid=10001",
            "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=67108864,uid=10001,gid=10001",
            "--env", "FILEFORGE_MEDIA_ENABLED=0", "--env", "TMPDIR=/work",
            "--env", "HOME=/tmp", IMAGE]


def verify_container(info):
    host, config = info["HostConfig"], info["Config"]
    checks = [host["NetworkMode"] == "none", host["ReadonlyRootfs"],
              host["CapDrop"] == ["ALL"], "no-new-privileges" in host["SecurityOpt"],
              not host["Privileged"], not host.get("Binds"), not host.get("PortBindings"),
              not host.get("Devices"), not host.get("DeviceRequests"),
              not host.get("PidMode"), host.get("IpcMode") != "host",
              host["Memory"] == MEMORY_BYTES, host["MemorySwap"] == MEMORY_BYTES,
              host["NanoCpus"] == 1_000_000_000, host["PidsLimit"] == 128,
              config["User"] == "10001:10001",
              "FILEFORGE_MEDIA_ENABLED=0" in config["Env"],
              all(mount["Type"] == "tmpfs" and mount["Destination"] in {"/work", "/tmp"}
                  for mount in info.get("Mounts", [])),
              host["Tmpfs"] == {
                  "/work": "rw,nosuid,nodev,noexec,size=268435456,uid=10001,gid=10001",
                  "/tmp": "rw,nosuid,nodev,noexec,size=67108864,uid=10001,gid=10001"}]
    if not all(checks):
        raise RuntimeError("Fixture container restrictions were not applied")


def sanitized_report(raw):
    report = json.loads(raw)
    if set(report) != METRICS:
        raise ValueError("Unexpected fixture report fields")
    for value in report.values():
        if value is not None and (type(value) not in (int, float) or not 0 <= value < 10**15):
            raise ValueError("Invalid fixture measurement")
    return report


def run_host():
    name = os.environ["TEST_CONTAINER"]
    # The workflow supplies a unique name; never accept flags or shell fragments.
    if not name.startswith("fileforge-tiktok-") or not all(c.isalnum() or c == "-" for c in name):
        raise ValueError("Invalid fixture container name")
    subprocess.run(container_command(name), check=True, stdout=subprocess.DEVNULL)
    try:
        inspected = subprocess.run(["docker", "inspect", name], check=True, capture_output=True, text=True)
        verify_container(json.loads(inspected.stdout)[0])
        print("Verified offline fixture container: network=none, non-root, read-only, "
              "capabilities dropped; 1 CPU, 1 GiB RAM, 128 PIDs, 320 MiB scratch.")
        result = subprocess.run(["docker", "start", "--attach", name], timeout=420,
                                capture_output=True, text=True)
        report = sanitized_report(result.stdout)
        print(json.dumps(report, sort_keys=True))
        passed = report["tests"] and not any(report[key] for key in ("failures", "errors", "skipped"))
        return 0 if result.returncode == 0 and passed else 1
    finally:
        subprocess.run(["docker", "rm", "--force", name], check=True, stdout=subprocess.DEVNULL)
        print("Removed fixture container and its temporary files.")


def cgroup_value(filename, key=None):
    """Cgroup v2 measurements include native subprocesses and tmpfs memory.

    Unsupported hosts report null, rather than substituting parent-only RSS.
    """
    try:
        content = (Path("/sys/fs/cgroup") / filename).read_text().strip()
        if key:
            return int(dict(line.split() for line in content.splitlines())[key])
        return int(content)
    except (OSError, ValueError, KeyError):
        return None


def verify_backend_limits():
    from backend import config
    if (config.MEDIA_ENABLED or config.MEDIA_MAX_DURATION != 180
            or config.MEDIA_MAX_HEIGHT != 1080 or config.MEDIA_MAX_WIDTH != 1920
            or config.MEDIA_MAX_BYTES != 50_000_000 or not config.FFMPEG or not config.FFPROBE):
        raise RuntimeError("Required media limits or engines are unavailable")


def run_inside():
    if os.environ.get("FILEFORGE_MEDIA_ENABLED") != "0":
        raise RuntimeError("Media must be disabled before fixture setup")
    if {name for _, name in socket.if_nameindex()} != {"lo"}:
        raise RuntimeError("Offline fixture container has a network interface")
    # Check a child too. Import backend config only there, so fixture discovery
    # can initialize its own test storage, rate limits and capability settings.
    subprocess.run([sys.executable, "-B", "-c",
                    "import socket; assert {n for _, n in socket.if_nameindex()} == {'lo'}; "
                    "from ci.tiktok_fixtures import verify_backend_limits; verify_backend_limits()"], check=True)

    peak = 0
    stop = threading.Event()

    def sample_storage():
        nonlocal peak
        while not stop.is_set():
            used = 0
            for folder in ("/work", "/tmp"):
                stats = os.statvfs(folder)
                used += (stats.f_blocks - stats.f_bfree) * stats.f_frsize
            peak = max(peak, used)
            stop.wait(.05)

    sampler = threading.Thread(target=sample_storage, daemon=True)
    start, cpu_start = time.monotonic(), cgroup_value("cpu.stat", "usage_usec")
    sampler.start()
    try:
        # Existing fixtures enable media only inside the isolated test process.
        # Suppress raw fixture logs/tracebacks; only aggregate numbers leave it.
        with open(os.devnull, "w") as quiet, redirect_stdout(quiet), redirect_stderr(quiet):
            suite = unittest.defaultTestLoader.discover("tests")
            result = unittest.TextTestRunner(stream=quiet).run(suite)
    finally:
        stop.set()
        sampler.join()
    cpu_end = cgroup_value("cpu.stat", "usage_usec")
    print(json.dumps({"tests": result.testsRun, "failures": len(result.failures),
                      "errors": len(result.errors), "skipped": len(result.skipped),
                      "seconds": round(time.monotonic() - start, 3),
                      "cpu_seconds": ((cpu_end - cpu_start) / 1_000_000
                                      if cpu_start is not None and cpu_end is not None else None),
                      "memory_peak_bytes": cgroup_value("memory.peak"), "scratch_peak_bytes": peak}))
    return 0 if result.wasSuccessful() and result.testsRun and not result.skipped else 1


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--inside"]:
            status = run_inside()
        elif not sys.argv[1:]:
            status = run_host()
        else:
            status = 1
    except Exception:
        # Raw Docker/fixture errors may contain local paths or provider data.
        print("Fixture preparation or execution failed; live testing remains blocked.", file=sys.stderr)
        status = 1
    raise SystemExit(status)
