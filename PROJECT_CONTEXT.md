# FileForge project context

Last updated: 2026-12-13 (Asia/Manila). This is a handoff, not a claim that the entire original product brief is complete. Read [AGENTS.md](AGENTS.md) before making changes. Distinguish the previously verified deployment from the media-safety review and publication status below.

## Current state and GitHub

- Workspace: `C:/Users/User/Desktop/All Around Tools`.
- Repository: https://github.com/svrhyn/FileForge ; origin: `https://github.com/svrhyn/FileForge.git`.
- Branch: `main`, tracking `origin/main`.
- Review baseline and latest independently confirmed deployment-related commit: `660b5a1d3e8b7da0d4eb6d91f85f1a96bc952d57`, message `Connect Vercel API routes to Render backend`. GitHub `main` still matched it before this review's publication. Initial project commit: `8c15d71f66a345ffb98c5ccf7962b6f708b9c8b0`.
- The upload was verified against GitHub: all 42 committed files matched. No force-push or remote history replacement occurred.
- Media-safety publication: committed as `3d854953e4119899b61a6e887a673ba301eae2b1` (`Enforce bounded media downloads and safe job cleanup`) and pushed to existing `origin/main`. A fresh `git ls-remote` confirmed GitHub's branch matched that commit. This handoff's publication results are recorded in a follow-up documentation commit; use `git log` for its hash. Preserve unrelated work. Do not enable media or change hosting environment settings.
- Existing frontend: https://file-forge-tau.vercel.app (Vercel Hobby). Existing backend: https://fileforge-api-4ke5.onrender.com (Render Free). Do not create replacement repositories, services, or Vercel projects.
- The Vercel routing commit was deployed successfully. Live health/capabilities, direct React tool/category URLs, and a real browser image upload/conversion/download were verified on 2026-12-12. After the safety push on 2026-12-13, health and capabilities endpoints returned successfully through both the Vercel API proxy and direct Render API, with status=ok and media=false. These endpoints do not expose a release hash: deployment of `3d85495` was NOT independently verified. No manual hosting deployment or environment change was made.
- Historical backend capabilities included ffmpeg=true, office=true, ocr=true, stabilization/interpolation=true, and AI flags=false. The fresh review check confirmed health and disabled media only, not complete engine smoke-test coverage. Private Render environment settings, exact deployed dependency versions, and GitHub Actions outcomes were not inspected.
- No MediaGrab source checkout was found when implementation began; this is a new FileForge application, not an upgrade of an existing MediaGrab codebase.

## Reviewed 1080p preparation (hosting release identity unverified)

- Implementation baseline is `af781ea` (the CI unit-test fix was already committed/pushed). The latest review request authorizes committing and pushing the verified five-file change to existing `main`; it does not authorize public activation or hosting environment changes. This handoff accompanies that change; consult Git history and GitHub `main` for publication identity, and verify hosted release versions separately. Human-Code was used throughout implementation and final review; frontend/design/navigation, dependencies, CI, deployment settings, global limits, and other tools are unchanged.
- `backend/config.py` and `backend/media.py` now bound native quality to short edge <=1080 and long edge <=1920, supporting both orientations. Analysis advertises only video/audio combinations whose exact aggregate source size fits the existing cap, and hides audio/video choices without both FFmpeg and FFprobe. An explicit unavailable quality fails without fallback; the downloaded source is checked against the requested native dimensions. Higher resolutions remain unsupported. H.264 and AAC are preferred for remuxing; compatible audio is copied instead of encoded again.
- Duration remains 180 seconds, admission remains one media job, and source/output/relay limits remain `min(50_000_000, MAX_OUTPUT)` bytes. No size increase: 50 MB / 180 seconds is about 2.22 Mb/s before relay overhead, sufficient for some shorter or low-bitrate 1080p sources, not all Full HD media. Segmented/unknown-size formats, playlists, live streams and unsafe destinations remain rejected. DNS pinning, redirects, rate limiting, timeouts, cancellation and cleanup are preserved.
- Local controlled tests separately exercise YouTube/Shorts, TikTok video/photo/share, and Instagram Reel/post/share URL paths. Real yt-dlp format selection, HTTP file downloading, split-track merging, and FFmpeg/FFprobe produce 1920x1080 MP4 with audio and MP3 at 128/192/256/320 kbps for all three routes. Extractor metadata and HTTP responses are fixtures; this is **not verification of the live platforms**. TikTok/Instagram controlled photo selection and JPEG/ZIP contents passed. Portrait quality selection and aggregate-budget rejection are covered. No authorized live sample links were supplied, so live provider extraction/download and provider-native 1080p remain unverified for all three platforms.
- Full local suite passed: **40 tests**, including all 11 workflow regressions. The publication review reran the complete suite and production TypeScript/Vite build; whitespace and staged-diff checks also passed. Earlier Playwright verification confirmed the local production build still shows the disabled downloader message. Real engine integration tests still require FFmpeg/FFprobe; the existing CI skip for those optional-engine fixtures is unchanged. Missing-engine unit tests remain deterministic. No additional backend fixes were needed during the publication review.
- Local Windows synthetic benchmark: a 179-second, 1920x1080 H.264/AAC file occupied 36,578,124 bytes; remux occupied 36,578,176 bytes, and 320 kbps MP3 occupied 7,162,819 bytes. FFprobe validated 179-second duration and streams. Remux took 0.151 seconds with sampled FFmpeg peak working set 24.41 MiB; MP3 took 0.906 seconds / 24.55 MiB. Generation took 11.218 seconds / 91.61 MiB. Artifacts and measurements are ignored under `output/media-review/`. These are workstation/native-process measurements, not whole-job RSS, hostile-input tests, or Render CPU/RAM/concurrency results. Split sources, merged files and output copies can require roughly 150–200 MB of temporary disk at the cap, plus unrelated jobs.
- No hosting settings were modified and Render was not load-tested. Its [Free documentation](https://render.com/docs/free) describes ephemeral files, idle sleep and possible suspension for high service-initiated traffic. Keep media disabled. A push may trigger automatic hosting deployments; successful Git publication alone does not verify a release. Controlled live testing requires authorized provider samples and verified egress blocking/worker isolation. Public activation additionally requires peak process-tree memory/disk measurement and concurrent-conversion/load tests on the actual host. Application SSRF validation is not host-level isolation. The existing non-H.264 transcoding path has not been benchmarked at full 180-second/1080p complexity on Render.

## Product and design decisions

- Name: FileForge. Taglines: “Everything your files need.” and “Download. Convert. Compress. Enhance.”
- Indigo brand color `#6366F1`, navy `#0F172A`, locally bundled Inter variable font, Lucide icons, original logo/favicon.
- Clean tool-first design: light/dark themes, minimal animation, responsive mobile navigation, accessible labels and focus, expandable advanced settings.
- No fake conversions, fabricated savings, fake progress percentages, or nonfunctional download buttons. Capabilities must come from the actual backend.
- Preserve existing source and behavior; make focused changes and reuse shared components.

## Implemented features

The shared [catalog](catalog.json) lists 39 dedicated tool routes. Implementation breadth is greater than verification coverage; consult the test history below.

| Area | Current implementation |
| --- | --- |
| Navigation | Homepage, search, category filters/directories, popular tools, local recent-tool history, footer, direct tool URLs, dark/light theme. |
| Shared processing UI | Drag/drop or browse, multiple files, limits, removal, ordering where applicable, progress/stages, cancellation/retry, previews, output size/savings, individual downloads and result ZIPs. |
| Media | Canonical YouTube/TikTok/Instagram link adapters, platform detection, metadata/thumbnail analysis, source-derived resolution choices, MP4 with audio, full-length MP3 at 128/192/256/320 kbps. gallery-dl paths support available public photos, selection, and ZIP collections. |
| Images | Pillow/pillow-heif conversion and compression, quality/target size/dimensions, aspect lock, transparency where supported, animation handling, metadata stripping, resizing/crop/rotate/flip, conventional sharpening/denoise/color adjustment/upscale, comparison slider, sampled solid-color background removal. Safe self-contained SVG subset can be rasterized for conversion. |
| Video/audio | FFmpeg conversion, compression, bitrate/resolution/fps settings, trim/crop, video/audio merge, GIF conversion, audio extraction, volume/normalization/sample rate/channels, conventional video enhancement. Stabilization/interpolation depend on installed filters. |
| PDF | Compression with image downsampling, merge/split/extract/delete/reorder/rotate, thumbnails, drag reorder with button alternative, page numbers, text/image watermarks, crop, AES password protection, authorized unlock, text/image extraction. OCR code is capability-gated. |
| Documents | TXT/Markdown/sanitized HTML to supported outputs, images to PDF including combined PDFs, PDF rasterization, DOCX text, CSV/XLSX conversion. Editable PDF exports extract text/tables into DOCX/PPTX/HTML/XLSX rather than reconstructing exact layouts. LibreOffice adds further Office/ODT/RTF/PDF conversions when installed. |
| Utilities | ZIP creation and bounded flattening extraction, supported file metadata inspection/removal. |

## Architecture and files to inspect

- Frontend: React 19, Vite 7, TypeScript, plain responsive CSS, Inter and Lucide. No React Router or component framework. Routing uses the History API.
- [src/main.tsx](src/main.tsx): app shell, routing, directories, theme/recent state. [src/tool-page.tsx](src/tool-page.tsx): lazy-loaded tool UI, uploads, polling, previews/results and downloader.
- [src/settings.tsx](src/settings.tsx): shared settings and submitted-option normalization; [src/types.ts](src/types.ts): API types, capability gating and helpers; [src/styles.css](src/styles.css): visual tokens/layout.
- [catalog.json](catalog.json) is shared with Python for the directory and tool allowlist.
- Backend: Python 3.13/FastAPI. [backend/app.py](backend/app.py) handles uploads, limits, jobs, attachments/previews and built frontend serving.
- [backend/jobs.py](backend/jobs.py): in-memory bounded async queue, isolated Python subprocess per job, process-tree cancellation/timeouts, status and cleanup. [backend/worker.py](backend/worker.py): processor dispatch, partial batch failures and ZIP packaging.
- Focused modules: [images.py](backend/images.py), [av.py](backend/av.py), [pdf_tools.py](backend/pdf_tools.py), [documents.py](backend/documents.py), [archives.py](backend/archives.py), [svg.py](backend/svg.py), [media.py](backend/media.py), and platform URL adapters in [media_links.py](backend/media_links.py).
- [backend/capabilities.py](backend/capabilities.py) inspects real encoders, image writers, filters and OCR languages. Results are cached for the server process: restart after changing engine configuration.
- [backend/config.py](backend/config.py): environment settings/executable discovery. [backend/common.py](backend/common.py): validation, safe names, subprocess calls, atomic status/result writes.
- No database, account system, Redis, persistent queue, or GPU/model service. Run a single web process per instance; multi-process/multi-instance coordination is not implemented.

### Existing Vercel-to-Render deployment

- [vercel.json](vercel.json) is the only file in the routing commit. The first rewrite forwards `/api/:path*` to `https://fileforge-api-4ke5.onrender.com/api/:path*`; the following `/:path*` fallback serves `/index.html` for React navigation/direct links.
- Frontend API calls and returned download/preview links remain relative `/api/...` URLs. No direct cross-origin frontend API base URL, CORS relaxation, secrets, or dependencies were added.
- [vite.config.js](vite.config.js) retains the localhost API proxy for development/preview. It does not configure production Vercel routing.
- Before the routing fix, Vercel returned 404 for API and direct tool URLs. After deployment, health/capabilities returned JSON and tool/category routes returned HTML. Browser processing returned HTTP 202, polling returned 200, and the downloaded 160x120 JPEG decoded correctly (49.0 KiB PNG to 10,058-byte JPEG, about 79.9% smaller).
- Vercel's GitHub commit status reported successful deployment. This is not verification that every GitHub Actions job passed. No conflicting Vercel configuration existed in the checkout; private dashboard settings were not audited.

## Reviewed media-safety improvements

**Status: reviewed, verified locally, committed and pushed in `3d85495`. Media remains disabled, including the fresh live capability checks. Deployment of these improvements has not been independently verified.** Human-Code was loaded and applied throughout review and verification. No additional backend fixes were needed. Existing safety changes were preserved. Only documentation was revised during this review; no frontend/UI/design/navigation files, environment files, hosting configuration, dependencies, or existing regression tests were changed.

### Limits and behavior

- [backend/config.py](backend/config.py): original committed safety limits were 180 seconds, 720 pixels high / 1280 wide, and `min(50_000_000, MAX_OUTPUT)` bytes. The reviewed preparation above raises only native dimensions to short edge <=1080 / long edge <=1920. MB here is decimal bytes, unlike global MiB limits. Defaults for other tools are unchanged.
- [backend/jobs.py](backend/jobs.py) / [backend/app.py](backend/app.py): one admitted media job at a time, including analysis and queued jobs. Further media submissions receive HTTP 503. The slot remains occupied during cancellation until cleanup releases the active job. Other tools can still use the existing shared queue. This is single-process coordination, not a distributed lock.
- [backend/media.py](backend/media.py): metadata is extracted without downloading, then validated before the selected source is processed. Duration, non-live status, exact source size, and video dimensions must be verifiable. Combined selected audio/video source sizes must fit the media budget.
- Only direct HTTPS source formats are accepted in this testing mode. Segmented HLS/DASH, unknown/approximate-only sizes, excessive resolution/duration, DRM, playlists/multi-video results, live/upcoming/previously-live streams, and unverifiable stream status are rejected. This intentionally reduces provider compatibility. Best Available is bounded rather than unrestricted; invalid requested heights are rejected server-side.
- MP4 with audio and MP3 at existing bitrate choices remain implemented. FFmpeg and FFprobe are required for video/audio preparation. Downloaded source and final output are probed for actual duration/dimensions/audio; files outside the bounds are rejected, not silently truncated and presented as successful downloads.
- Photo selection and ZIP workflows remain implemented. Photos require valid Content-Length and are checked while streaming against the remaining aggregate photo budget. Unknown-size responses are rejected.
- Download hooks bound actual aggregate track bytes. The relay has a media-only total traffic budget, including request, metadata, and TLS overhead, so usable payload may be below 50 MB. Existing network/whole-job timeouts remain in force (300-second global default).
- [backend/common.py](backend/common.py) adds an optional per-job output cap to Work. [backend/worker.py](backend/worker.py) applies it only to media and checks bundle sizes. [backend/av.py](backend/av.py) uses that cap for FFmpeg output bounds and validation. Other tools retain the prior global output ceiling.

### Security and cleanup

- Existing HTTPS post adapters, platform/CDN domain allowlists, public-IP checks (including IPv4-mapped IPv6), checked-IP socket connections, no-cookie/no-authentication input policy, command argument arrays, and restricted FFmpeg protocols remain in place.
- Empty DNS results are rejected. Each relay connection resolves and validates every returned IP, then connects to the checked address without a second hostname lookup. New connections are revalidated.
- Photo/share redirects are followed manually only after validation, with a five-redirect ceiling. HTTP downgrades, credentials, unallowlisted hosts, and invalid destinations are blocked. Environment-proxy inheritance remains disabled for requests sessions. Cross-platform share redirects fail closed.
- [backend/media_links.py](backend/media_links.py) explicitly rejects playlist query parameters, including video URLs containing `list=`.
- Existing cancellation kills the worker process tree; failed/cancelled folders are removed, successful jobs lose scratch inputs, outputs expire, and orphan cleanup remains. Media worker startup failures now also remove their temporary folder and release admission capacity.
- Existing submission rate limiting remains; no user identity/per-user quota was added. Media still shares CPU/RAM/disk/bandwidth with conversion jobs. Intermediate source/merge/output copies can exceed 50 MB total temporary storage. These checks are NOT OS-level memory/disk quotas or a complete sandbox.
- Application code cannot guarantee host-level egress isolation. Do not claim public-download readiness until private/link-local/metadata-network blocking and worker isolation are verified. Compose restrictions do not automatically apply to a Render Dockerfile deployment. Do not bypass authentication, CAPTCHA, bot checks, or platform access restrictions.

### Validation of this local work

- Fresh review verification on 2026-12-13: **23 targeted media tests passed in 5.150 seconds; all 34 tests passed in 55.710 seconds**, including all 11 existing workflow regressions. Production `npm.cmd run build` (TypeScript and Vite) and `git diff --check` passed. Human-Code final review traced validation, admission, byte budgets, redirects/DNS, cancellation and cleanup; no additional backend fixes were needed.
- Fresh Playwright check against the local production build confirmed the disabled downloader message and a real image browse/upload, conversion, result, and browser download. The downloaded 644-byte JPEG decoded as 160x120. There were no browser console errors; existing empty CSS-color input warnings were observed in unchanged frontend code. The image was deliberately small, and the UI correctly reported output growth from 361 to 644 bytes.
- [tests/test_media_safety.py](tests/test_media_safety.py) uses mocked provider responses and controlled local files; no live third-party downloads are required. It covers duration boundaries/unknown values, format/resolution/size selection, aggregate download and photo limits, relay budget exhaustion, unsupported/playlist/live inputs, private/mixed/IPv6 DNS answers, checked-IP connection pinning and subsequent DNS changes, safe/unsafe redirects/loops, disabled API/worker behavior, single-media admission, other-tool admission, worker-start failure cleanup, and stricter global/default-disabled configuration.
- Real FFmpeg/FFprobe fixtures verify media MP4 and MP3 output. Actual parent/child processes verify timeout/cancellation, child termination, and temporary-directory cleanup. This review reproduced the Windows sandbox taskkill failure; the unchanged test passed outside the sandbox, both targeted and in the full suite. Do not weaken these tests to hide sandbox failures.
- Tests enable media only within isolated test configuration; the application default and `.env.example` remain disabled. Starlette/httpx emits the existing TestClient deprecation warning; no dependency was changed to suppress it.
- No live YouTube/TikTok/Instagram or Render load verification was performed for the new restricted mode. Historical long/4K YouTube success predates these limits and is not current compatibility evidence.

### API contract

- `GET /api/health`, `GET /api/capabilities`.
- `POST /api/jobs`: multipart `tool`, JSON `options`, repeated `files`; optional watermark image.
- `GET /api/jobs/{id}`, `DELETE /api/jobs/{id}` for status/cancel.
- Returned `/files/{index}`, `/preview/{index}` and `/bundle` links provide real files.
- Progress is measured FFmpeg output time, download bytes, completed files, or indeterminate stages. Encoding ETA is estimated from observed throughput, not a guaranteed completion time.
- Job IDs are unguessable bearer links, not user authorization. Inputs are removed after processing; outputs expire. Restart loses job records/links; age-based cleanup removes orphaned folders.

## Local environment and exact commands

System Node/npm are installed. System `python` was a Windows Store alias, so a project-local CPython 3.13.9 runtime was obtained from the official NuGet distribution. Python dependencies and imageio-ffmpeg are installed locally. A checksum-verified Gyan FFmpeg 9.1 full build, including FFprobe, was unpacked under `.runtime/ffmpeg/`. None of these local dependencies is committed.

From the workspace, PowerShell backend terminal:

```powershell
$py = '.runtime/cpython/tools/python.exe'
$ffbin = (Get-ChildItem -LiteralPath '.runtime/ffmpeg' -Filter ffprobe.exe -File -Recurse | Select-Object -First 1).DirectoryName
$env:FILEFORGE_FFMPEG = Join-Path $ffbin 'ffmpeg.exe'
$env:FILEFORGE_FFPROBE = Join-Path $ffbin 'ffprobe.exe'
# Keep media disabled; live provider testing and public enablement are not authorized.
$env:FILEFORGE_MEDIA_ENABLED = '0'
& $py -B -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --no-access-log
```

Separate frontend terminal:

```powershell
npm.cmd run dev
```

Open `http://127.0.0.1:5173`. Vite proxies `/api` to 8000. `npm.cmd run build` performs strict TypeScript checking and a production Vite build. Restart the API after building to serve the compiled frontend at port 8000.

- Vite scripts use `--configLoader native` to avoid a Windows sandbox/esbuild configuration-read problem.
- If local runtimes are absent, follow fresh-machine setup in [README.md](README.md), using a Python 3.13 venv and [requirements-dev.txt](requirements-dev.txt). Do not commit local dependencies.
- `.env` is not automatically loaded by application code. Export settings or use Uvicorn's `--env-file .env` with python-dotenv installed.
- Defaults from [.env.example](.env.example): 100 MiB upload per batch, 12 files, 2 processors, 8 queued jobs, 300-second timeout, 300 MiB output, 60-minute retention, 30 submissions/minute.
- Local versions inspected during the media review: yt-dlp 2026.12.06, gallery-dl 1.32.22, requests 2.34.2, yt-dlp-ejs 0.9.0. These are local observations, not deployed-version claims. Requirements already include yt-dlp[default], gallery-dl, and requests; Docker already supplies Node 22 plus native engines. No packages were installed for media safety.

## Prior validation evidence

These are historical results from implementation and deployment work. Fresh review results are documented above; do not substitute historical live-provider success for verification of the new restricted mode.

- Production frontend build passed after the final UI changes.
- Full Python integration suite: **11 tests passed**. A subsequent focused audiovisual test passed with full FFmpeg/FFprobe and exercised stabilization, interpolation, 480p output and 30 fps. Final targeted image/document checks also passed.
- Fixtures verify actual output dimensions/formats, image/video/PDF size reduction, retained PDF text and page structure, encryption/unlocking, CSV/XLSX and document readability, archive traversal rejection, invalid-file errors, batch partial success, cancellation, expired downloads and physical expiration cleanup.
- PDF fixture rendered and visually inspected. Playwright verified search, real upload/processing, before/after UI, browser download and JPEG decoding; the sample went from 192.4 KiB PNG to 112.2 KiB JPEG (41.7% smaller). Dark-mode mobile layout/menu checked at 375px.
- Before the local media limits were added, an authorized live Blender Big Buck Bunny sample exposed YouTube 144p through 2160p; downloaded MP4/MP3 were about 634.62 seconds. That sample now exceeds the 180-second limit and must be rejected. It does not validate the new testing mode or Render provider access.
- `npm audit --omit=dev` reported no vulnerabilities at that time; `pip check` reported no broken requirements. Neither is a comprehensive security audit.
- Workflow YAML was already valid when a VS Code syntax error was reported. Quoted `"on"` and explicit `push: {}`/`pull_request: {}` were added for clarity/parser compatibility. Official actionlint 1.7.12 accepted the result; VS Code diagnostics were clear. All six check steps were preserved.
- CI runs npm install/build, Python dependency install/unittest, Compose config validation and Docker image build. A follow-up inspection confirmed that runs for `3d85495` and `e92658e` failed. The aggregate-byte unit test reached the missing-FFprobe guard before its simulated download hook. The CI fix patches engine availability only inside the hook and resolution unit tests, and adds explicit missing-FFprobe rejection coverage. Production validation and CI configuration remain unchanged; real MP4/MP3 integration coverage still requires installed FFmpeg/FFprobe. Consult the latest GitHub Actions run for the fix's CI outcome.
- Typical test command: `& '.runtime/cpython/tools/python.exe' -B -m unittest discover -s tests -v`. Set FFmpeg/FFprobe overrides above to test the full build. The .NET run-tests skill does not apply to this Python suite.

## Remaining work, known limitations and priorities

1. **Keep media disabled:** the safety review and push are complete. Independently verify the resulting CI and Vercel/Render release versions; health checks alone do not establish release identity. Then verify worker/network isolation before planning controlled short authorized provider smoke tests. Public enablement and Render flag changes are not authorized.
2. **Verify hosting and isolation:** Render Free was documented as 0.1 CPU / 512 MB, with idle sleep, ephemeral files, and possible suspension for unusually high service-initiated traffic. Recheck current provider limits before operational decisions. Small direct downloads may be plausible; heavy video transcoding/public download traffic is not validated. Exact deployed downloader versions, host egress policy, memory/disk isolation, concurrent media/conversion load, and proxy abuse controls remain unverified. Upgrade/separate workers if appropriate rather than weakening checks.
3. **Verify CI, Docker, optional engines, and live providers:** Docker is unavailable locally; full Compose isolation has not been tested here. Inspect GitHub Actions separately from Vercel deployment status. Render advertises Office/OCR capabilities, but real LibreOffice and Tesseract conversion fixtures still need execution on that host; local optional engines were absent. After review/approval and isolation, test short authorized YouTube/TikTok/Instagram video/photo/share links with the new bounds. Unknown-size formats, platform bot checks, login walls, regional restrictions, and allowlist changes may prevent downloads; do not claim service-wide support.
4. **AI enhancement is not implemented:** `aiImage`/`aiVideo` are false. No Real-ESRGAN, face-restoration model, learned background segmentation, GPU detection/backend or GPU acceleration. Existing enhancement is conventional. If implementing AI, add real model/capability checks and resource bounds.
5. **Document fidelity is limited:** editable PDF conversion is extraction, not layout-perfect reconstruction; spreadsheets export first-sheet cached values. Raster/animated conversions and browser preview support vary. Legacy binary DOC/XLS/PPT input is not advertised by the backend.
6. **Production isolation and load:** subprocess separation is not a full sandbox for native parsers. The media relay validates allowlisted HTTPS destinations, checks DNS answers and connects to checked IPs; public deployment still needs network-level egress restrictions and isolated untrusted conversion workers. Review concurrent disk/memory usage and hostile files, queue behavior, and proxy rate limiting under real load.
7. **Licensing:** assess PyMuPDF AGPL/commercial terms and FFmpeg build/codec licensing before hosting or distribution. Keep extraction libraries and native engines updated.
8. **Additional coverage:** not every listed tool, format combination or setting has been exercised. Expand targeted tests around changed paths; preserve existing fixtures and real browser download checks.
9. **Non-blocking warnings:** README's stale repository-creation instructions were corrected in this review. The existing Starlette/httpx TestClient deprecation warning and browser empty CSS-color warnings remain; tests and the real browser conversion/download passed. No dependency or unrelated frontend changes were made to suppress them.

Compression targets are best-effort and may be unattainable at the user's minimum quality; output may grow and must be reported honestly. Video merge normalizes to a 720p canvas. Background removal only handles a sampled solid color. Cropping PDF pages is not secure redaction. Closing a browser page does not cancel its server job.

## Security and deployment decisions to preserve

- Upload/content validation, bounded file/page/pixel/archive sizes, command argument arrays (no shell interpolation), sanitized SVG/HTML/XML, restricted Office objects/relationships, cross-site request blocking, safe attachments and preview types, and temporary retention are implemented.
- [.gitignore](.gitignore) excludes dependencies, venvs, environment variants (retaining `.env.example`), generated media/output, caches, logs and common key files. The upload secret scan found no embedded credentials; password variables in PDF processing were confirmed to be user inputs, not hardcoded secrets.
- Docker prepares native FFmpeg/FFprobe, LibreOffice, Tesseract and Node 22, and runs as a non-root user. Compose adds a read-only filesystem, dropped capabilities, bounded tmpfs/CPU/memory/PIDs, and loopback port 8000. The existing Render deployment does not establish that Compose protections are active; no new Docker/Compose deployment was performed during media safety work.
- Keep frontend/API same-origin (proxy if hosted separately). GitHub Pages alone cannot run the Python/native processors.
- The latest 1080p publication-review request authorizes commit/push of the verified five intended files to existing `main`, plus read-only CI/hosting verification. Media must remain disabled and hosting environment variables unchanged. No live third-party media may be used without appropriate authorization.

## Installed skills and continuation workflow

- User-level skills: `C:/Users/User/.agents/skills/human-code`, `playwright`, `ui-ux-pro-max`. Codex discovery verified all three enabled. Human-Code was preserved unchanged throughout setup.
- Human-Code: primary code quality; read relevant responsibility references. UI UX Pro Max: actually used for design-system/accessibility searches. Its search now works with the project-local Python interpreter; it still requires a working Python on other machines.
- Playwright: installed CLI wrapper at `C:/Users/User/.agents/skills/playwright/scripts/playwright_cli.sh`; use Git Bash and snapshot-before-interaction. Do not copy upstream's outdated `.codex/skills` path. Use a dedicated named session and keep test artifacts in ignored `output/playwright/`.
- PDF skill: used for output rendering/readability verification; TypeScript Setup: used for scaffolding/strict build. Sites guidance was consulted for local preview; Cloudflare Workers hosting was not selected because the app needs native Python/media/document engines.
- React Best Practices is not installed. Other bundled skills exist, but no dedicated backend/media/Docker/Git skill was used. Rediscover the available catalog in a new conversation; load only applicable skills. .NET-specific skills are irrelevant here.
- First continuation steps: read this file and AGENTS, inspect Git state and the affected files, select relevant skills, then run the smallest meaningful checks. Avoid rescanning dependencies/generated storage or rereading unchanged references. Preserve real output verification and disclose unavailable capabilities.
