import asyncio
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from uuid import uuid4

from . import config

FINAL = {"completed", "failed", "cancelled"}
STOP = object()


class JobManager:
    def __init__(self):
        self.jobs = {}
        self.active = set()
        self.running = set()
        self.queue = asyncio.Queue()
        self.workers = []
        self.cleaner = None

    async def start(self):
        await asyncio.to_thread(config.STORAGE.mkdir, parents=True, exist_ok=True, mode=0o700)
        self.cleaner = asyncio.create_task(self.cleanup())
        self.workers = [asyncio.create_task(self.work()) for _ in range(config.WORKERS)]

    async def stop(self):
        for job_id in self.active.copy():
            self.cancel(job_id)
        for _ in self.workers:
            self.queue.put_nowait(STOP)
        await asyncio.gather(*self.workers)
        self.cleaner.cancel()
        await asyncio.gather(self.cleaner, return_exceptions=True)

    def reserve(self):
        if len(self.active) >= config.WORKERS + config.QUEUE:
            return None
        job_id = uuid4().hex
        self.active.add(job_id)
        return job_id

    def submit(self, job_id, tool):
        if tool == "media" and any(self.jobs.get(active, {}).get("tool") == "media" for active in self.active):
            return False
        self.jobs[job_id] = {"id": job_id, "tool": tool, "status": "queued", "stage": "Waiting for a worker",
                             "created": time.time(), "finished": None}
        self.queue.put_nowait(job_id)
        return True

    def cancel(self, job_id):
        job = self.jobs.get(job_id)
        if job and job["status"] not in FINAL:
            job.update(status="cancelled", stage="Cancelled", finished=time.time())
        return job

    def get(self, job_id):
        job = self.jobs.get(job_id)
        if job is None or (job["finished"] and time.time() - job["finished"] >= config.TTL):
            return None
        result = dict(job)
        if job["status"] == "running":
            progress = self.read_json(config.STORAGE / job_id / "progress.json")
            if progress:
                result.update(progress)
        return result

    @staticmethod
    def read_json(path):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, PermissionError, json.JSONDecodeError):
            return None

    async def work(self):
        while True:
            job_id = await self.queue.get()
            if job_id is STOP:
                break
            if self.jobs.get(job_id, {}).get("status") != "queued":
                await asyncio.to_thread(shutil.rmtree, config.STORAGE / job_id, True)
                self.active.discard(job_id)
                continue
            self.running.add(job_id)
            try:
                await self.execute(job_id)
            except (OSError, RuntimeError):
                self.jobs[job_id].update(status="failed", stage="Failed", error="The processing worker could not start.",
                                         finished=time.time())
                if self.jobs[job_id]["tool"] == "media":
                    await asyncio.to_thread(self.remove_inputs, config.STORAGE / job_id, False)
            finally:
                self.active.discard(job_id)
                self.running.discard(job_id)

    async def execute(self, job_id):
        folder = config.STORAGE / job_id
        job = self.jobs[job_id]
        job.update(status="running", stage="Starting processor")
        flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        process = await asyncio.create_subprocess_exec(sys.executable, "-B", "-m", "backend.worker", str(folder),
                                                       cwd=config.ROOT, stdin=subprocess.DEVNULL,
                                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
        waiter = asyncio.create_task(process.wait())
        deadline = time.monotonic() + config.TIMEOUT
        timed_out = False
        while not waiter.done():
            timed_out = time.monotonic() >= deadline
            if job["status"] == "cancelled" or timed_out:
                await self.kill(process)
                break
            await asyncio.wait([waiter], timeout=.2)
        await waiter
        if job["status"] != "cancelled":
            result = self.read_json(folder / "result.json")
            error = "Processing timed out. Try a smaller file or simpler settings." if timed_out else (
                result.get("error") if result else "The processor stopped unexpectedly. Check the input and try again.")
            if error:
                job.update(status="failed", stage="Failed", error=error, finished=time.time())
            else:
                for index, item in enumerate(result["results"]):
                    item["url"] = f"/api/jobs/{job_id}/files/{index}"
                    item["preview"] = f"/api/jobs/{job_id}/preview/{index}"
                if result.get("bundle"):
                    result["bundle"]["url"] = f"/api/jobs/{job_id}/bundle"
                job.update(result, status="completed", stage="Complete", finished=time.time())
        await asyncio.to_thread(self.remove_inputs, folder, job["status"] == "completed")

    @staticmethod
    async def kill(process):
        try:
            if os.name == "nt":
                command = await asyncio.create_subprocess_exec("taskkill.exe", "/PID", str(process.pid), "/T", "/F",
                                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                await command.wait()
                if command.returncode and process.returncode is None:
                    process.kill()
            else:
                os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    @staticmethod
    def remove_inputs(folder, keep_results):
        if not keep_results:
            shutil.rmtree(folder, ignore_errors=True)
            return
        for child in folder.iterdir():
            if child.name == "output":
                continue
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)

    async def cleanup(self):
        while True:
            now = time.time()
            for job_id, job in list(self.jobs.items()):
                if job_id not in self.running and job["finished"] and now - job["finished"] >= config.TTL:
                    self.jobs.pop(job_id, None)
                    await asyncio.to_thread(shutil.rmtree, config.STORAGE / job_id, True)
            for folder in list(config.STORAGE.iterdir()):
                if (re.fullmatch(r"[a-f0-9]{32}", folder.name) and folder.name not in self.active
                        and folder.name not in self.jobs and not folder.is_symlink()):
                    try:
                        if folder.is_dir() and now - folder.stat().st_mtime >= config.TTL:
                            await asyncio.to_thread(shutil.rmtree, folder, True)
                    except FileNotFoundError:
                        pass
            await asyncio.sleep(10)
