"""Run the existing built FileForge app on loopback, without changing deployment settings."""

import argparse
import os
from pathlib import Path
import shutil


ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8765
ORIGIN = f"http://{HOST}:{PORT}"


def installed_engine(name):
    override = os.environ.get("FILEFORGE_" + name.upper())
    found = shutil.which(override or name)
    if found:
        return str(Path(found).resolve())
    if not override:
        suffix = ".exe" if os.name == "nt" else ""
        for candidate in sorted((ROOT / ".runtime" / "ffmpeg").glob(f"**/bin/{name}{suffix}")):
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate.resolve())
    raise RuntimeError(f"Installed {name} was not found. Set FILEFORGE_{name.upper()} to its executable.")


def local_environment(media):
    if not (ROOT / "dist" / "index.html").is_file():
        raise RuntimeError("Build the frontend first with npm run build.")
    environment = {
        "FILEFORGE_MEDIA_ENABLED": "1" if media else "0",
        "FILEFORGE_STATIC_DIR": str(ROOT / "dist"),
        "FILEFORGE_STORAGE": str(ROOT / ".fileforge" / "local"),
        "FILEFORGE_FFMPEG": installed_engine("ffmpeg"),
        "FILEFORGE_FFPROBE": installed_engine("ffprobe"),
        "FILEFORGE_WORKERS": "1",
        "FILEFORGE_TIMEOUT_SECONDS": "300",
    }
    return environment


async def loopback_requests(request, call_next):
    from starlette.responses import JSONResponse

    # A loopback bind alone does not stop browser cross-origin requests or DNS rebinding.
    if (request.headers.get("host") != f"{HOST}:{PORT}"
            or request.headers.get("origin") not in (None, ORIGIN)
            or request.headers.get("sec-fetch-site") == "cross-site"):
        return JSONResponse({"detail": "Use the local FileForge address."}, status_code=403)
    return await call_next(request)


def create_app():
    from starlette.middleware.base import BaseHTTPMiddleware
    from backend.app import app

    return BaseHTTPMiddleware(app, dispatch=loopback_requests)


def main(argv=None):
    parser = argparse.ArgumentParser(description=f"Serve FileForge only at {ORIGIN}")
    parser.add_argument("--media", action="store_true", help="Enable media only in this local process")
    arguments = parser.parse_args(argv)
    try:
        environment = local_environment(arguments.media)
    except RuntimeError as error:
        parser.exit(1, str(error) + "\n")
    # Set process-local overrides before importing backend.config or starting native workers.
    os.environ.update(environment)
    import uvicorn

    print(f"Local FileForge: {ORIGIN}/tools/media (media {'enabled' if arguments.media else 'disabled'})", flush=True)
    uvicorn.run(create_app(), host=HOST, port=PORT, workers=1, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
