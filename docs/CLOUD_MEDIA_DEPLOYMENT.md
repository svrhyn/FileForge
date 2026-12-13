# Online media processing: decision and deployment gates

Reviewed 2026-12-13. This is a cloud-only plan: no laptop, local launcher, USB,
tunnel, purchased domain, end-user account, ad or subscription is required by the
proposed public service. No cloud resource or hosting setting was changed.

## Recommendation

Publish the reviewed React improvements to the existing Vercel site and keep
Render serving existing file conversions, with public media disabled. This is
the only currently verified cloud path; no new resource is necessary for it.
Do not enable media on the shared Render backend as a shortcut.

For future media hosting without a credit card, investigate Railway Free's
[on-demand sandbox VMs](https://docs.railway.com/sandboxes) as an unverified
candidate. Its [Free plan](https://docs.railway.com/pricing/free-plan) currently
includes $5 of recurring monthly resource usage without a card, then stops
services when exhausted. Ordinary Free services still have only 0.5 GB RAM.
Sandbox VMs offer a different execution boundary, but their default private-network
separation does not prove denial of loopback, metadata or all non-public egress.
Provider policy approval, actual quotas, child-process firewall probes, resource
budgets and safe result transfer must all pass before proposing activation.
No Railway service, sandbox, account or integration has been created here.

The earlier Oracle Always Free VM proposal below remains conditional: it allows
administrator-controlled Linux namespaces/firewalls, but owner card verification
makes it unsuitable while the no-credit-card requirement applies.

This is not a guaranteed permanent/free deployment. Capacity, owner eligibility,
provider reclamation, resource/bandwidth quotas, abuse, TLS renewal and platform
access restrictions remain real blockers. The owner must accept provider account
verification; users of FileForge would still need no account. If free capacity or
safe isolation cannot be obtained, leave media disabled. Do not silently choose a
paid shape, consume trial-only resources or upgrade billing.

## Official-provider comparison

| Service | Published resources / execution | Billing and availability | Isolation and decision |
| --- | --- | --- | --- |
| [Render Free](https://render.com/docs/free), [compute](https://render.com/docs/compute-plans) | 0.1 CPU, 512 MB, ephemeral files, 750 instance-hours shared per workspace/month; sleeps after 15 idle minutes, startup about one minute | No card needed for Free use; bandwidth exhaustion suspends services without a payment method or can incur supplementary charges with one. High initiated traffic can trigger suspension | No verified worker-level egress control on this deployment. Keep existing conversions and public media=false. A second Free URL is not isolation |
| [Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) | Current A1 allocation: 1,500 OCPU-hours and 9,000 GB-hours/month, equivalent to 2 OCPUs/12 GB; 200 GB combined boot/block storage and 10 TB outbound/month | Home-region capacity can be unavailable; idle instances can be reclaimed. No unlimited availability promise | Best candidate for a dedicated worker; Linux controls are possible but not yet implemented or verified. ARM64 dependency/image compatibility is untested |
| [Oracle account FAQ](https://www.oracle.com/cloud/free/faq/) | Owner account requires valid contact and card details; card verification can place temporary authorization holds | Use only Always Free-labelled resources, remain on non-upgraded Free tenancy and recheck actual console quotas. Paid upgrade enables chargeable usage; do not approve one implicitly | Owner cloud verification is separate from end-user website login. Signup/capacity must be checked before a deployment decision |
| [Google Compute Engine Free Tier](https://docs.cloud.google.com/free/docs/free-cloud-features#compute) | One eligible-region e2-micro, 30 GB standard disk, 1 GB outbound/month; shared CPU/1 GB RAM is a small workload budget | Active billing required; the trial ends, and ongoing paid billing can charge overages. [External IPv4 pricing](https://cloud.google.com/vpc/network-pricing#ipaddress) adds another cost concern | VM isolation possible, but not recommended for strict zero-charge public media. [VPC rules do not block metadata-server traffic](https://docs.cloud.google.com/firewall/docs/firewalls); host/namespace controls remain necessary |
| [Hugging Face Spaces](https://huggingface.co/docs/hub/spaces-overview) | Docs list CPU Basic 2 cores/16 GB/50 GB ephemeral disk | Current overview explicitly requires a paid plan for compute Gradio/Docker Spaces, despite CPU Basic having no hourly compute price; static Spaces remain free | Not a zero-subscription native downloader recommendation. Free-sleeping demo descriptions from older tutorials are insufficient evidence |
| [Koyeb](https://www.koyeb.com/docs/reference/instances), [billing FAQ](https://www.koyeb.com/docs/faqs/pricing) | One Free web instance: 0.1 vCPU, 512 MB, 2 GB disk; sleeps after one idle hour, cannot be a Worker Service | Card required; documented signup selects a chargeable plan and charges prorated fees. PAYG excess can bill | Reject for this no-paid-resource task; no verified per-worker egress boundary. Do not sign up and downgrade afterward as a zero-cost workaround |
| [Vercel Hobby](https://vercel.com/docs/plans/hobby), [function limits](https://vercel.com/docs/functions/limitations) | Keep frontend/CDN. Included Fast Data Transfer 100 GB and Fast Origin Transfer 10 GB are distinct allowances; function payload/runtime constraints do not match a drop-in 50 MB native worker | Recheck owner usage and plan eligibility. A large executor bandwidth allowance does not remove Vercel proxy transfer limits | Use the existing public HTTPS hostname; do not put extraction/FFmpeg into a function or assume rewrites are unlimited |
| [GitHub Actions terms](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features#actions) | Keep project build/fixture/isolation tests | Actions is not a public serverless downloader or media CDN | No user-facing dispatch proxy, exposed token or media artifacts |

Cloud spending alerts are not hard spending caps. Keep billing eligibility and
tenancy limits under operator review, implement service-side hard stops well below
the tightest free quota, and fail closed when counters/storage are unavailable.
Provider terms, lawful content authorization and upstream platform restrictions
still apply; this comparison is not permission to operate an unrestricted proxy
or to bypass login, CAPTCHA, geographic or provider-IP restrictions.

## Public URL without buying a domain

Continue using `https://file-forge-tau.vercel.app` for users. A future dedicated
`/api/media/*` rewrite can target the cloud executor; preserve `/api/*` conversion
routes to Render. Implement a matching namespace for media submission, status,
cancellation, preview, downloads and bundles, including URLs in job responses.
An ordered rewrite alone cannot distinguish the multipart tool field, so the
media client's request paths must be changed in that future integration.

The origin must have valid HTTPS, including Range responses and secure renewal.
One no-purchased-domain option is a stable public VM IP with an automatically
renewed [Let's Encrypt IP certificate](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability).
IP certificates are short-lived (160 hours); renewal/reload and Vercel origin
certificate validation must be tested before routing traffic. No IP has been
reserved and no certificate/rewrite has been configured. Never disable TLS
verification or send job data to a plaintext origin to avoid buying a domain.

The VM runs under a boot-time service manager and handles all processing online.
After successful cloud deployment, shutting down the owner's laptop has no role
in serving requests. Reclaimed VMs, exhausted quotas or expired certificates can
still cause outages; no reviewed free provider guarantees a public link that
works forever without maintenance. Use reproducible recovery and independent
backups of configuration/budget counters, not keepalive traffic to evade policies.

## Isolated executor design to implement before activation

- Separate control plane/output serving from untrusted extraction/FFmpeg. Keep
  existing native media functions; give each disposable worker only its job folder,
  never production files, environment secrets, cloud credentials or a Docker socket.
- Use a trusted egress relay in a separate namespace. Enforce worker-to-relay-only
  transport and relay public-HTTPS-only upstreams at the kernel level, for IPv4
  and IPv6. Block private, loopback upstreams, link-local, reserved and cloud
  metadata addresses, including provider-specific control-plane destinations.
  Retain all existing allowlists, DNS-answer checks, pinned sockets and redirects.
- VM [cloud packet rules](https://docs.oracle.com/en-us/iaas/Content/Network/Concepts/securityrules.htm)
  are an additional layer, not proof of local metadata/loopback denial. Remove
  broad default egress where appropriate and enforce host/container policy too.
  Drop capabilities, forbid raw sockets/namespace escape and verify effective
  policy with parent/native-child negative probes against controlled canaries.
  A missing/failed probe must prevent all provider requests.
- Start benchmarking with the already reviewed fixture ceilings (one CPU, 1 GiB
  process-tree memory including tmpfs, 128 PIDs, 320 MiB scratch), plus a separate
  bounded retained-output/log budget. These are provisional ceilings, not measured
  live capacity. Preserve 180 seconds, native <=1080 short edge/1920 long edge,
  50,000,000-byte source/output/relay caps, one media job and 300-second timeout.
- Control-plane admission must bound pending work and total retained bytes and
  cancel/kill whole process trees on failure/timeout. Clean scratch always; expose
  only validated outputs and expire/delete them. No public job listing or directory
  mount. Existing unguessable job links remain anonymous bearer capabilities.
- Preserve existing submission limits; add media-specific analysis/download/read/
  concurrent-stream limits, trusted proxy/client-IP attribution and persistent
  aggregate budgets for served bytes, requests and processing time. Apply all
  controls on the direct origin as well as the Vercel URL; IP rotation bypasses
  per-IP fairness, so global hard stops remain essential. Account for preview,
  seeking, retry, repeated download and proxy transfer bytes, not just source size.
  Proposed starting public test budget: 2 GB/month served media, below the stated
  proxy allowance with room for existing tools; approve based on actual shared
  usage. Exhaustion disables new media/streams instead of increasing paid capacity.

No cloud isolation, per-media durable budgets, new namespaces/routes or deployment
services above were implemented in this UI task. The current shared backend's
in-memory limiter and relay are not equivalent safeguards.

## Earlier conditional Oracle sequence

This sequence is not authorized under the current no-credit-card requirement.
It applies only if the owner explicitly changes that constraint later. The
Railway candidate must first pass its separate feasibility and isolation review.

1. Review local code and tests; approve publication separately. Keep Render media
   disabled. Verify the owner accepts Oracle card verification and can obtain a
   non-upgraded Always Free A1 instance in the home region, within actual quotas.
   If unavailable or chargeable, stop; do not select PAYG or trial-only hardware.
2. On that cloud VM, build/test the existing Python/Node/native dependencies for
   ARM64. Separate media control plane/outputs/workers and implement the kernel
   egress, process, storage, admission and durable budget controls above. No public
   media submission yet; restrict management ingress to the operator.
3. Run the complete generated-fixture suite and OS-level egress/metadata/escape
   rejection probes. Verify cancellation, cleanup, Range, expiration, restart and
   budget exhaustion. Keep deployment closed if any protection cannot be proved.
4. Only after verified isolation and appropriate media authorization, execute a
   fixed real-provider sample on that VM. Probe/full-decode MP4 and MP3, measure
   full-process CPU/RAM/time/scratch/traffic and test platform-IP compatibility.
   The eight recent TikTok links still lack confirmed download permission; do not
   treat metadata success as either download authorization or file verification.
5. Configure stable origin addressing and automated valid HTTPS renewal; verify
   a reboot preserves the service and hard budget state. Implement the dedicated
   media API/client namespace, all result URLs and ordered same-origin Vercel
   rewrite without altering existing conversion routes. Test direct-origin abuse
   controls and public proxy Range/TLS/transfer behavior before enabling work.
6. Publish only after review/approval, then run generated conversion/PDF/browser
   regressions through the public URL and physical Android Chrome/iPhone Safari
   playback, seek, audio, fullscreen and download checks. Verify that the owner's
   laptop is off/disconnected and no request targets loopback or a tunnel.
7. With separate activation approval, enable one bounded cloud media slot under
   supervised usage; test shutdown and budget exhaustion. Keep public usage within
   the approved free allowance and stop on missing isolation or provider blocks.
   No accounts, ads, purchased domain, subscriptions or automatic paid fallback.

## Current delivery boundary

Preview and connection improvements are implemented and tested. Publication and
independently verified release results are recorded in `PROJECT_CONTEXT.md`.
Public capabilities must remain `media=false`. The health endpoint includes a
validated public revision when Render supplies `RENDER_GIT_COMMIT`, allowing
release verification without exposing environment settings. No hosting setting,
billing account, resource, certificate, domain, rewrite or environment variable
was changed during preparation. No real third-party media was fetched for UI tests.
