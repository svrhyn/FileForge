# FileForge

**Everything your files need.** Download. Convert. Compress. Enhance.

FileForge is a React/Vite workspace backed by a FastAPI service and real local processors. Each tool has a direct URL, shared upload/progress/download controls, and settings driven by the server's format and engine capabilities. Theme and recent tool IDs stay in the browser.

## Public website

- Website: https://file-forge-tau.vercel.app
- Backend: https://fileforge-api-4ke5.onrender.com
- Source and checks: https://github.com/svrhyn/FileForge

The hosted website works independently of the local launcher. Existing Vercel
and Render Git integrations redeploy the `main` branch; verify each release
separately from a successful push. `/api/health` reports Render's public commit
revision when available, and `/api/capabilities` reports actual enabled engines.
Render Free can sleep and restart, and files expire; it has no production uptime
guarantee. Public media downloading remains disabled until the isolation and
usage-budget gates in [the cloud plan](docs/CLOUD_MEDIA_DEPLOYMENT.md) pass.
The media preview is prepared-file playback, not a second source download.

## Local development

For the existing installed runtimes and built frontend, use the loopback launcher:

```powershell
npm.cmd run build
& '.runtime/cpython/tools/python.exe' -B fileforge_local.py --media
```

Open **http://127.0.0.1:8765/tools/media**. With a normal Python installation,
`python fileforge_local.py --media` works too. The launcher uses that interpreter,
finds installed FFmpeg/FFprobe on PATH or under `.runtime/ffmpeg`, and sets local
process overrides only. Omit `--media` to leave downloading disabled. It serves
the existing frontend/backend, uses `.fileforge/local` for expiring local jobs,
runs one processor with the existing 300-second timeout, and accepts requests only
for its fixed loopback Host/Origin. Stop it with Ctrl+C in its terminal. These
checks do not sandbox native processors or provide public-hosting isolation;
do not expose this launcher through a tunnel or public reverse proxy. Production
media defaults and hosting settings are unchanged.

Requirements: Node.js 22.12 or later, Python 3.13, FFmpeg and FFprobe. LibreOffice and Tesseract with English training data are optional. Git is needed only for source-control work. Without a system FFmpeg, `requirements-dev.txt` provides a bundled FFmpeg build; FFprobe and advanced filters may still be missing. No global npm packages are required.

| System | System dependencies |
| --- | --- |
| Windows (PowerShell) | `winget install -e --id Python.Python.3.13`, `winget install -e --id OpenJS.NodeJS.LTS`, `winget install -e --id Gyan.FFmpeg`; optional `winget install -e --id TheDocumentFoundation.LibreOffice` and `winget install -e --id UB-Mannheim.TesseractOCR`. Reopen the terminal after installation. |
| macOS | `brew install python@3.13 node ffmpeg tesseract`; optional `brew install --cask libreoffice`. |
| Debian/Ubuntu | `sudo apt-get update && sudo apt-get install ffmpeg libreoffice-writer libreoffice-calc libreoffice-impress tesseract-ocr tesseract-ocr-eng`; obtain Python 3.13 and Node 22+ from your OS package manager or their official distributions. |

Windows, API terminal:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:FILEFORGE_MEDIA_ENABLED = '1'
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --no-access-log
```

macOS/Linux, API terminal:

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
FILEFORGE_MEDIA_ENABLED=1 .venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --no-access-log
```

Frontend terminal on any platform (use `npm.cmd` if PowerShell blocks the npm shim):

```sh
npm ci --ignore-scripts
npm run dev
```

Open **http://127.0.0.1:5173**. Vite proxies the API to port 8000. After `npm run build`, restart the API and open **http://127.0.0.1:8000** to use the compiled site without Vite. The API reads environment variables; to use a file, copy `.env.example` to `.env` and pass `--env-file .env` to Uvicorn (included in the declared development dependencies), or export the values in your shell. Use `FILEFORGE_FFMPEG`, `FILEFORGE_FFPROBE`, `FILEFORGE_SOFFICE`, and `FILEFORGE_TESSERACT` for nonstandard executable paths.

## Processing and limits

- **Media Downloader:** analyzes single supported public YouTube, TikTok, and Instagram links. yt-dlp reports available audio/resolutions; FFmpeg prepares MP4 with sound or full-length MP3. gallery-dl provides photo selection and ZIP output when a post exposes photos without credentials. The service does not accept credentials or cookies. Platform login walls, throttling, signed media URLs, provider changes, and regional restrictions can block public posts; MP3 bitrate does not create new audio detail.
- **Images:** Pillow and pillow-heif provide image conversion, resizing, crop, rotation, flip, solid-color background removal, conventional enhancement, batch processing, and compression with target-size feedback. SVG input supports a safe, self-contained subset. Transparent output depends on the format; animation is preserved on compatible paths or can be explicitly reduced to its first frame. AI super-resolution and face restoration are not installed. JPEG uses the .jpg extension.
- **Video/audio:** FFmpeg provides conversion, compression, playback previews for browser-supported formats, color and clarity filters, trimming, cropping, merging, GIF conversion, normalization, and audio extraction. Supported codecs and optional interpolation/stabilization depend on the FFmpeg build. Target sizes are estimates; outputs that miss a target or are larger are reported, not claimed as savings. Video merge normalizes clips to a 720p canvas. No AI upscaling or hardware encoding is assumed.
- **PDF:** PyMuPDF handles compression, merge/split/extract/delete/reorder/rotate, numbering, text or PNG/JPEG watermarks, crop, encryption, authorized unlocking, embedded image/text extraction, and thumbnail renders. Tesseract adds OCR with English language data. OCR can change the structure of scanned pages; signed PDFs should not be edited. Crop changes visibility, not redaction.
- **Documents:** native TXT/Markdown/safe HTML, image-to-PDF, PDF-to-image, DOCX text, and CSV/XLSX paths work without LibreOffice. LibreOffice enables additional Office/PDF/ODT/RTF conversions. PDF-to-Word, PDF-to-PowerPoint and PDF-to-HTML extract editable text; PDF-to-Excel extracts detectable tables. These are not layout-preserving design reconstruction. Workbook-to-CSV exports its first worksheet using cached values. PDF rendering uses a bounded subset of HTML with no external resources.
- **Archives and metadata:** ZIP creation and flattening extraction; unsafe paths, symlinks, encrypted archives, and expansion above limits are rejected. Media/PDF/image metadata support varies by format, and re-encoding can change embedded data. Download any output you need before it expires.

Default limits: 100 MiB total upload, 12 files per job, two active processors, eight waiting jobs, a five-minute timeout, 300 MiB total output, and one-hour output retention. Files are ephemeral and job links are unguessable bearer links, not account authentication. Closing a page does not cancel a running job. The queue is intentionally in-memory and single-instance. Restarting the service invalidates job links; orphaned working folders are cleaned by age.

## Verification

### Controlled media testing

Media downloading remains disabled by default (`FILEFORGE_MEDIA_ENABLED=0`). Do not enable public access before reviewing the host's outbound network isolation and resource limits.

The backend enforces media-only ceilings of 180 seconds, 1080 pixels on the shorter edge / 1920 on the longer edge (landscape or portrait), 50 MB (50,000,000 bytes), and one admitted media job at a time, including analysis. A second media submission gets HTTP 503 until the first job has finished cleanup; other tools retain their existing queue and output limits. A smaller global output cap also applies to media. Resolutions above 1080p remain blocked pending resource verification.

Analysis lists only native resolutions with a bounded video/audio combination. Explicit resolution requests fail if unavailable; outputs are probed to detect a source that differs from the requested resolution. There is no upscaling. Compatible H.264/AAC streams are remuxed without re-encoding; other codecs may need the existing bounded FFmpeg conversion. A higher MP3 encoding bitrate cannot improve source quality. At 180 seconds, 50 MB permits about 2.2 Mb/s before overhead, so many high-bitrate Full HD sources will be rejected; shorter 1080p clips can fit without raising the cap.

Video analysis/download requires a known duration, non-live status, exact source sizes, and verifiable dimensions. Only bounded direct HTTPS formats are accepted in this testing mode; unknown-size, segmented HLS/DASH, live, upcoming, previously-live, and playlist sources are rejected. MP4/MP3 preparation requires FFmpeg and FFprobe. Photo responses require a valid Content-Length and are checked while streaming. Source totals, final outputs, and photo ZIPs are bounded; the relay also has a 50 MB total traffic budget including request/metadata/TLS overhead, so usable payloads can be smaller.

The existing whole-job timeout (300 seconds by default), process-tree cancellation, scratch-file removal, and output expiration still apply. Media and conversion jobs still share host CPU, memory, and temporary storage. Source/merge/output copies can temporarily occupy more than 50 MB; these checks are not OS-level memory or disk quotas. SSRF checks validate allowlisted destinations and pin connections to checked public DNS answers, but do not sandbox native parsers or third-party subprocesses. Network-level egress restrictions remain necessary for public use. Compose isolation settings are not automatically applied by a Render Dockerfile deployment.

Automated media tests use mocked providers and controlled local files, not live platforms. YouTube, TikTok, Instagram, share links, provider bot restrictions, and actual Render Free load behavior still require authorized controlled smoke tests after review. No cookies, CAPTCHA workarounds, or authentication bypasses are supported.

### Build and regression checks

```sh
npm run build
python -m unittest discover -s tests -v
docker compose config --quiet
```

Use the same Python interpreter used for setup. The Python suite generates local media and document fixtures, submits real jobs, checks output bytes and structure, and covers invalid uploads, traversal, destination policy, cancellation, and expiration. Live providers, LibreOffice and OCR are environment-dependent and should also receive production smoke tests.

## Production preparation

On a Linux host with Docker Engine, Compose, enough CPU and RAM, and an HTTPS reverse proxy:

```sh
cp .env.example .env
docker compose config --quiet
docker compose up --build -d
curl --fail http://127.0.0.1:8000/api/health
```

- Route public HTTPS to loopback port 8000. Keep the API and frontend same-origin; if separately hosted, proxy `/api/` at the frontend before exposing it. The optional frontend-only Dockerfile uses Nginx and expects an API service called `app`.
- Configure proxy request/body and connection limits; rate-limit clients at the proxy, and segment processing from sensitive internal systems. The app intentionally does not trust forwarded IP headers by default; behind the proxy its own limit applies to the proxy address.
- The default Compose container runs non-root with a read-only filesystem, bounded temporary storage, dropped Linux capabilities, and CPU, memory, and process limits. This is defense in depth, not a security guarantee for native parsers. For untrusted public Office workloads, isolate the service in a dedicated VM or stronger worker sandbox and deny access to internal networks and credentials. Keep media off until host-level egress policy blocks private, link-local, and cloud metadata destinations; media's application relay is not a substitute for firewall controls. Enable it with `FILEFORGE_MEDIA_ENABLED=1` after verifying egress controls. Run one web process per instance; shared or distributed jobs would require a shared queue and storage implementation.
- Review licenses before distributing or hosting: PyMuPDF uses AGPL or a commercial license. FFmpeg licensing depends on the build and enabled codecs. Refresh runtime and dependency versions under CI and review native-engine security updates.
- GitHub Actions builds and tests the source and builds the Compose image. The existing repository is https://github.com/svrhyn/FileForge. Vercel serves the frontend and proxies `/api/` to the Render backend. A push can trigger hosting deployments; confirm their status separately from Git push success. Keep media downloading disabled pending host isolation and controlled provider testing.

## Source layout

- `src/main.tsx`: React app shell, header, theme toggle, and client-side routing.
- `src/pages/`: top-level pages (`HomePage.tsx`, `ToolPage.tsx`).
- `src/components/`: tool workspaces (`FileTool.tsx`, `MediaTool.tsx`), dynamic settings (`ToolSettings.tsx`), and progress/preview/download results (`ResultPanel.tsx`).
- `src/lib/`: backend API client and types (`api.ts`), job polling hook (`useJob.ts`), and icon lookup (`icons.ts`).
- `catalog.json`: public tool directory and the API tool allowlist.
- `backend/`: API server (`app.py`), job queue/cleanup (`jobs.py`), isolated subprocess runner (`worker.py`), config, capabilities, and shared helpers (`common.py`).
- `backend/tools/`: focused file-processing tools (`images.py`, `svg.py`, `pdf.py`, `documents.py`, `audio_video.py`, `archives.py`, `media_download.py`, `media_links.py`).
- `tests/`: fixture-based processing tests, with deployment configuration in the root and CI in `.github/workflows/`.

API: `GET /api/health`, `GET /api/capabilities`, `POST /api/jobs` (multipart `tool`, JSON `options`, repeated `files`), `GET` / `DELETE /api/jobs/{id}`, and the returned attachment/preview/ZIP links. Job progress reports completed files or measured download bytes when available; stages without measurements remain indeterminate.
