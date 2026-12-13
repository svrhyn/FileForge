# Free, ad-free, no-login media roadmap

Active direction as of 2026-12-13. No login, registration, accounts, passwords,
invitations or subscriptions. The invite-only draft is removed. No account code
was implemented, and none is required for this direction. Sharing with friends
does not make an enabled internet-facing endpoint private: design for anonymous
abuse from the first request.

The latest requirement is cloud-only operation with the owner's laptop off: no
local hosting, USB, tunnels or purchased domain. See the current
[cloud comparison and exact deployment gates](CLOUD_MEDIA_DEPLOYMENT.md).
Keep Vercel and Render for the verified existing tools. A future Railway Free
sandbox is a no-card investigation candidate, not an implemented media host.
The earlier Oracle VM proposal requires owner card verification and does not meet
the current no-card requirement. Neither candidate has verified media egress
controls or a permanent-uptime guarantee. Earlier local test evidence below is
not the deployment recommendation.

## What exists and what stays disabled

Keep public/deployed `FILEFORGE_MEDIA_ENABLED=0` until the release gates below pass.
The separately authorized `fileforge_local.py --media` loopback launcher enables
only its own local process for operator testing; it is not public activation.
The current publication request authorizes reviewed UI/backend code publication,
not bypassing media activation gates. Preserve the
existing React/Vite site, FastAPI converters, PDF/document tools and API contract.

The committed TikTok metadata compatibility fix and native quality selection
remain unchanged. One authorized Windows sample produced real 960x720 MP4/MP3;
that proves neither TikTok-wide availability nor native 1080p for that video.
Linux GitHub Actions passed 54 offline fixtures on `c57b439`, not real provider
downloads. `01064a9` records that result; its standard CI also passed. These are
repository/test facts, not proof of the current Render release or live isolation.

Preserve all existing URL/domain/redirect checks, DNS validation and checked-IP
connections, livestream rejection, FFprobe verification and native input protocol
restrictions. Keep 180 seconds, native short edge <=1080/long edge <=1920,
50,000,000-byte source/output/relay bounds, one simultaneous media job, current
rate limiting, 300-second default worker timeout, cancellation and cleanup.

The local shutdown guard also denies status, cancellation, previews, files and
bundles of existing media jobs while disabled, before progress-file reads. Its
four tests are now named `tests/test_media_shutdown.py`; the behavior is unchanged.
Publication results for this guard are recorded in `PROJECT_CONTEXT.md`. Sharing
a deployed site URL does not enable its downloader.

## Browser versus backend

These are candidates, not newly implemented browser features. Current processing
still uses the existing backend. Do not migrate working tools in this preparation.

| Work | Practical execution boundary |
| --- | --- |
| Resize/crop/rotate locally selected JPEG/PNG/WebP and basic lossy compression | Good first browser candidate using built-in image/Canvas APIs; cap dimensions/pixels and memory, verify output format, release object URLs and test orientation/alpha/metadata behavior |
| Inspect a user-selected audio/video file for playback, duration and dimensions | Browser can provide useful previews where codecs are supported; this is not FFprobe validation of provider metadata or proof of safety |
| Small local audio transforms/remux/transcode | Possible future WebCodecs/WASM work with feature detection and codec/memory tests; not a drop-in replacement for current MP4/MP3 outputs |
| Provider share-link resolution, yt-dlp extraction and CDN fetching | Existing native backend required for the current implementation; arbitrary provider responses cannot be read by browser JavaScript without provider CORS cooperation |
| Verified MP4 merges/H.265-to-H.264 conversion, MP3 extraction and full decode | Existing isolated FFmpeg/FFprobe worker; browser replacements need separate dependency/performance/security review |
| Office conversion, OCR, advanced PDF operations and existing batch tools | Keep the current backend; selected simple PDF/image work might move later but no new library is justified now |

Browser processing can remove server upload/CPU costs for user-selected files.
It does not make cross-origin provider downloading reliable. `no-cors` fetch,
public CORS proxies, disabled browser security and CAPTCHA/authentication bypasses
are not acceptable alternatives. FFmpeg.wasm is slower than native and its
multithreaded mode increases memory/CPU demands; do not add it speculatively.

## Simplest realistic architecture and zero-cost assessment

Keep Vercel for the existing frontend, Render for existing conversions, and GitHub
for source/CI. A future media executor must be isolated from public conversion
processes, credentials, storage and resource budgets. Reuse media validation and
encoding code; do not rewrite extractors or add a generic URL-fetch proxy.

| Option | Decision |
| --- | --- |
| Current shared Render Free worker | Not ready for public media: no verified enforceable egress boundary; native tools share its UID/environment/resources with conversions |
| Another Render Free service | Separation may reduce conversion disruption but alone proves neither outbound isolation nor sufficient capacity; account quotas and traffic still apply |
| Vercel Functions as FFmpeg workers | Not a drop-in zero-cost replacement: execution/package/transfer constraints and isolation still need solving. Default function request and non-streamed response limits are 4.5 MB, below the media cap; these are function limits, not a claim about the current external rewrites |
| GitHub Actions as user-triggered processing/CDN | Reject. Retain offline/manual software tests only; Actions terms restrict CDN/serverless use. Do not expose dispatch credentials to the frontend or publish media artifacts |
| Browser-only website | Feasible for selected local-file transforms, not a reliable replacement for the current provider downloader |
| Separate Always Free cloud VM | Conditional cloud-only candidate: isolate a disposable worker, enforce kernel egress/resource limits, validate HTTPS and free-account quotas. See the current cloud plan; no VM has been created or verified |

Render currently lists 0.1 CPU/512 MB for Free, ephemeral files, idle sleep and no
persistent disk. Free services can send private-network requests and may be
suspended for high initiated traffic. The 336.64 MiB Linux fixture peak on a
one-CPU runner was not a Render/provider load test. Repeated 50 MB transfers,
H.265 transcoding, retained outputs and concurrent conversions can exhaust this
budget or hit timeouts. Remaining private-account quotas were not inspected.

There is no demonstrated safe, always-on, zero-cost public downloader using only
the current three services. Retain the current public site and disabled downloader,
keep fixture CI, and validate the separate cloud executor described in the new
plan before proposing activation. Local hardware, USB or tunnels are not fallback
deployment options. No paid option is introduced or required; if eligible free
cloud capacity or isolation cannot be obtained, remain disabled. Free access is a
product goal, not proof that unlimited processing has zero operating cost.

## Anonymous abuse prevention and output privacy

No accounts are needed for request validation, job capabilities or hard resource
ceilings. Current protections are valuable but incomplete for public activation.

- Preserve the existing IP-based submission limiter and bounded queue. Before
  release add separate media analysis/download/read/transfer limits so polling or
  repeated output requests cannot exhaust egress. Reject excess work before
  expensive parsing, reservation or extraction; preserve one global media slot.
- The current limiter uses `request.client.host`, not trusted forwarded headers.
  Verify actual Vercel-to-Render client attribution before relying on per-IP
  fairness. Blindly trusting X-Forwarded-For allows spoofing; treating the proxy as
  every client creates a shared bottleneck. Direct Render requests must receive
  the same backend admission rules. CORS/Origin checks do not stop scripted bots.
- Per-IP limits cannot reliably distinguish friends, CGNAT users or rotating bot
  addresses. Do not claim per-person quotas. Add bounded global CPU/time/traffic/
  retained-storage budgets, concurrency/queue admission and an automatic kill
  switch. Counters currently live in memory and reset on restart; durable aggregate
  budget accounting or a conservative fail-closed restart policy is still needed.
  Do not auto-increase capacity or incur overage charges to keep serving requests.
- Keep unguessable job URLs as limited bearer capabilities for anonymous clients,
  not account identity. Knowledge of a job URL grants its permitted access;
  sharing it shares the result and potentially cancellation. No public job listing,
  predictable identifiers, directory serving or outputs in logs/analytics. Preserve
  no-store/no-referrer headers, short existing retention and physical deletion.
  Verify Range/download behavior and cap concurrent streams/egress before release.
- Bound form/body sizes, metadata/playlist/photo counts, scratch and outputs. No
  open fetch/CONNECT endpoint, cookies supplied to extractors, secrets in child
  environments or unaudited third-party downloader/proxy service. Continue to
  respect rights, provider access restrictions and licensing.

## Exact release gates and safe next tests

1. Review this local plan/shutdown change. Do not commit, deploy or change provider
   environment variables automatically. No login/account work is on the roadmap.
2. Prepare an isolated Linux worker prototype using generated fixtures only. No
   production credentials, account files, host mounts, Docker socket or shared
   output storage. Enforce read-only/non-root/capability/PID/CPU/memory/scratch
   limits and verified process-tree timeout/cancellation/cleanup. Use measured
   headroom rather than treating the 50 MB output cap as a total memory/disk cap.
3. Enforce outbound controls on downloader, relay and every subprocess: deny
   private, loopback upstreams, link-local, cloud metadata and reserved IPv4/IPv6;
   allow only the intended proxy transport and approved public HTTPS. Preserve
   existing DNS checks/pinning/redirect validation. Verify kernel policy and
   parent/child denied-connect canaries, including namespace/raw-socket escape
   attempts, before any provider request. Docker `network=none` is fixture-only
   and retains loopback; application SSRF validation alone is not isolation.
4. After review/authorization and verified isolation, run only the previously
   authorized TikTok sample first. Verify resolved ID, sanitized metadata and
   eligible native formats; MP4/MP3 with FFprobe and full decode; source/output
   bounds, whole-process CPU/memory/time, scratch, cancellation and cleanup. Fail
   on provider restrictions without workarounds. Keep the website downloader off.
5. Add/test anonymous admission, trusted client-IP handling, bounded queue/read/
   output-stream limits and global budget kill switches. Prove direct backend
   access, spoofed forwarding headers, repeated analysis, oversized/unknown-size
   content and distributed load cannot bypass hard caps or disrupt conversions.
6. Verify the actual deployment applies the reviewed network/resource rules and
   is within free-account quotas/terms. Complete representative authorized platform
   tests, existing conversion regressions, restart/expiration cleanup and small
   supervised load tests. Until then, sharing with friends is not a safe substitute
   for public abuse testing.
7. Only after separate explicit activation approval, publish reviewed code and
   enable a bounded, supervised no-login media endpoint on the verified host.
   Preserve the existing public tools; keep a tested immediate shutdown path and
   stop serving on exhausted budgets. No ad, payment or registration flow.

## Evidence sources checked 2026-12-13

- [Render Free](https://render.com/docs/free), [compute plans](https://render.com/docs/compute-plans), [private networking](https://render.com/docs/private-network)
- [Vercel function limits](https://vercel.com/docs/functions/limitations)
- [GitHub Actions terms](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features#actions)
- [Browser CORS](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS)
- [FFmpeg.wasm FAQ](https://ffmpegwasm.netlify.app/docs/faq/)
