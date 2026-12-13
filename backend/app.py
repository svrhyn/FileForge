import asyncio
import json
import mimetypes
import os
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.datastructures import UploadFile
from starlette.staticfiles import StaticFiles

from . import config
from .capabilities import TOOLS, features
from .common import UserError, safe_name, save_json
from .jobs import JobManager
from .tools.media_links import identify_url

jobs = JobManager()
request_times = {}

@asynccontextmanager
async def lifespan(_app):
    await asyncio.to_thread(features)
    await jobs.start()
    try:
        yield
    finally:
        await jobs.stop()


app = FastAPI(title="FileForge", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def response_headers(request, call_next):
    if request.url.path.startswith("/api/") and request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Cross-site requests are not accepted."}, status_code=403)
    result = await call_next(request)
    result.headers["X-Content-Type-Options"] = "nosniff"
    result.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        result.headers["Cache-Control"] = "no-store"
        result.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    return result


def limit_request(request):
    now = time.monotonic()
    client = request.client.host if request.client else "unknown"
    if len(request_times) > 1000:
        for key, history in list(request_times.items()):
            if now - history[-1] >= 60:
                del request_times[key]
        if client not in request_times and len(request_times) > 1000:
            raise HTTPException(429, "Too many requests. Try again in a minute.")
    history = request_times.setdefault(client, deque())
    while history and now - history[0] >= 60:
        history.popleft()
    if len(history) >= config.RATE:
        raise HTTPException(429, "Too many submissions. Try again in a minute.")
    history.append(now)


@app.get("/api/health")
def health():
    result = {"service": "FileForge", "status": "ok"}
    # Render supplies this public source revision automatically; never expose other environment values.
    revision = os.environ.get("RENDER_GIT_COMMIT", "")
    if len(revision) == 40 and all(character in "0123456789abcdef" for character in revision):
        result["revision"] = revision
    return result


@app.get("/api/capabilities")
def capabilities():
    return features()


async def save_upload(upload, folder, index, remaining):
    name = safe_name(upload.filename or "file")
    suffix = Path(name).suffix.lower()
    path = folder / f"input-{index:02d}{suffix}"
    length = 0
    with path.open("xb") as handle:
        while block := await upload.read(256 * 1024):
            length += len(block)
            if length > remaining:
                raise HTTPException(413, "The selected files exceed the upload limit.")
            handle.write(block)
    if not length:
        raise HTTPException(400, "Empty files cannot be processed.")
    return {"path": path.name, "name": name}, length


@app.post("/api/jobs", status_code=202)
async def submit(request: Request):
    limit_request(request)
    body_limit = config.MAX_UPLOAD + 256 * 1024
    try:
        if request.headers.get("transfer-encoding"):
            raise ValueError()
        length = int(request.headers.get("content-length", ""))
        if not 0 < length <= body_limit:
            raise ValueError()
    except ValueError:
        raise HTTPException(413, "Provide a multipart upload within the stated size limit.") from None
    if not request.headers.get("content-type", "").startswith("multipart/form-data;"):
        raise HTTPException(415, "Use multipart form data.")
    job_id = jobs.reserve()
    if not job_id:
        raise HTTPException(503, "The processing queue is full. Try again shortly.")
    folder = config.STORAGE / job_id
    submitted = False
    try:
        folder.mkdir(mode=0o700)
        async with request.form(max_files=config.MAX_FILES + 1, max_fields=3, max_part_size=24 * 1024) as data:
            tool = data.get("tool")
            if not isinstance(tool, str) or (tool not in TOOLS and tool != "pdf-preview"):
                raise HTTPException(400, "Choose an available processing tool.")
            try:
                options = json.loads(data.get("options", "{}"))
                if not isinstance(options, dict) or len(options) > 45:
                    raise ValueError()
            except (TypeError, ValueError):
                raise HTTPException(400, "Invalid processing settings.") from None
            uploads = data.getlist("files")
            watermark = data.get("watermark")
            if len(uploads) > config.MAX_FILES or not all(isinstance(item, UploadFile) for item in uploads):
                raise HTTPException(400, "The file selection is invalid or exceeds the batch limit.")
            if tool == "media":
                if not config.MEDIA_ENABLED:
                    raise HTTPException(503, "Media downloading is disabled on this server.")
                link = options.get("url")
                if uploads or not isinstance(link, str) or len(link) > 2048:
                    raise HTTPException(400, "Provide a single supported post link.")
                try:
                    identify_url(link)
                except UserError as error:
                    raise HTTPException(400, str(error)) from None
            elif not uploads:
                raise HTTPException(400, "Select at least one file.")
            if watermark is not None and (tool != "pdf-watermark" or not isinstance(watermark, UploadFile)):
                raise HTTPException(400, "An image watermark is only accepted by the watermark tool.")
            remaining = config.MAX_UPLOAD
            entries = []
            for index, upload in enumerate(uploads):
                entry, size = await save_upload(upload, folder, index, remaining)
                entries.append(entry)
                remaining -= size
            overlay = None
            if watermark is not None:
                file, _ = await save_upload(watermark, folder, len(uploads), remaining)
                overlay = file["path"]
            save_json(folder / "request.json", {"tool": tool, "options": options, "files": entries, "watermark": overlay})
        if not jobs.submit(job_id, tool):
            raise HTTPException(503, "A media job is already queued or processing. Try again after it finishes.")
        submitted = True
        return jobs.get(job_id)
    finally:
        if not submitted:
            jobs.active.discard(job_id)
            await asyncio.to_thread(jobs.remove_inputs, folder, False)


def require_job(job_id):
    # Disabling media must also close access to jobs created before the switch.
    if not config.MEDIA_ENABLED and jobs.jobs.get(job_id, {}).get("tool") == "media":
        raise HTTPException(503, "Media downloading is disabled on this server.")
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "This job was not found or its files have expired.")
    return job


@app.get("/api/jobs/{job_id}")
async def status(job_id: str):
    return require_job(job_id)


@app.delete("/api/jobs/{job_id}")
async def cancel(job_id: str):
    require_job(job_id)
    return jobs.cancel(job_id)


SAFE_PREVIEWS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".mp4", ".webm", ".mp3",
                 ".wav", ".m4a", ".ogg", ".flac"}


def serve(job_id, item, preview=False):
    directory = config.STORAGE / job_id / "output"
    path = directory / item["file"]
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, "The result has expired.")
    mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
    if preview and path.suffix.lower() not in SAFE_PREVIEWS:
        raise HTTPException(415, "This format is available as an attachment only.")
    return FileResponse(path, filename=item["name"], media_type=mime if preview else "application/octet-stream",
                        content_disposition_type="inline" if preview else "attachment")


def result_item(job_id, index):
    job = require_job(job_id)
    if job["status"] != "completed" or not 0 <= index < len(job["results"]):
        raise HTTPException(404, "There is no result at this position.")
    return job["results"][index]


@app.get("/api/jobs/{job_id}/files/{index}")
def download(job_id: str, index: int):
    return serve(job_id, result_item(job_id, index))


@app.get("/api/jobs/{job_id}/preview/{index}")
def preview(job_id: str, index: int):
    return serve(job_id, result_item(job_id, index), preview=True)


@app.get("/api/jobs/{job_id}/bundle")
def bundle(job_id: str):
    job = require_job(job_id)
    if job["status"] != "completed" or not job.get("bundle"):
        raise HTTPException(404, "No ZIP result is available.")
    return serve(job_id, job["bundle"])


if (config.STATIC / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=config.STATIC / "assets"), name="assets")

    @app.get("/forge.svg", include_in_schema=False)
    def favicon():
        return FileResponse(config.STATIC / "forge.svg", media_type="image/svg+xml")

    @app.get("/{route:path}", include_in_schema=False)
    def frontend(route: str):
        if route.startswith("api/"):
            raise HTTPException(404, "Endpoint not found.")
        return FileResponse(config.STATIC / "index.html", media_type="text/html")
