# Cloudflare free-tier deployment (synthetic demo only)

## Architecture

```
Browser -> Workers Static Assets (Kanban HTML)
        -> JS Worker gateway -> private Python/FastAPI Worker -> D1
Signed voice simulator -> gateway -> private FastAPI Worker -> D1
```

The gateway has a strict method/path allowlist, bounded JSON bodies (4 KiB), independent staff and voice authentication checks, approximate per-IP and weighted per-role rate limits, non-cacheable API responses and no network fetch to arbitrary origins. FastAPI independently authenticates staff and validates signed voice intake. The backend has `workers_dev = false`, `preview_urls = false` and no route, so it is reachable only by the gateway's service binding. D1 uses a unique partial index and atomic audit triggers for consistent decisions. Cloud responses return at most 100 recent cases and 200 recent audit records.

## Cost and outage policy

Use **Workers Free + D1 Free only**; verify the selected Cloudflare account's plan and existing usage before creating resources. Do not upgrade, attach paid Workers AI/telephony, or configure a paid origin or retry/fallback. Static assets are served directly where possible. Cloudflare's [Workers limits](https://developers.cloudflare.com/workers/platform/limits/) list 100,000 requests per account per UTC day and 10 ms CPU per HTTP invocation on Free. [D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/) lists 5 million rows read and 100,000 rows written per day, plus 5 GB account storage; queries beyond Free limits fail. Those platform limits, not a Worker rate-limiter counter, are the hard cost boundary.

The [rate-limit binding](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/) is approximate per Cloudflare location. Its two limits throttle probes and authenticated usage, but cannot ensure precise global quota or uptime under a distributed denial-of-service attack. For a Cloudflare-managed domain, add the Free WAF rate-limit rule before the Worker, and ensure the route is fail-closed (never bypass the gateway). The default workers.dev demo URL has no origin fallback. Service binding or D1 failure returns an error; never retry to a paid service. Cloudflare platform limits protect Cloudflare charges only while account remains Free. Before enabling any model/telephony provider, implement provider-specific hard spending limits and authenticated strict daily admission control; no external paid services are used in this demo. A DDoS may make the demo unavailable until quota resets. Do not use this configuration for clinical availability or PHI.

## Verify locally first

From repository root:

```sh
python -m unittest discover -s tests -v
python -m unittest discover -s cloudflare/backend/tests -v
node --test cloudflare/gateway/test.mjs
python cloudflare/backend/stage.py
sh cloudflare/gateway/stage-assets.sh
```

The cloud database tests exercise the actual SQL migration against a local SQLite stand-in for D1. The actual local Wrangler D1 migration and both gateway/locked Python Worker deployment dry runs also passed; the Python Worker upload compressed to about 2.4 MiB. Live local Pyodide HTTP startup was blocked by the build environment’s network-interface restriction. No remote Worker has been deployed yet, and the 10 ms Free CPU budget still needs a real runtime smoke test and measurement. The native Python Worker runtime requires Python 3.13+ and `uv`, `pywrangler` and Wrangler. See [FastAPI on Workers](https://developers.cloudflare.com/workers/languages/python/packages/fastapi/) and [Python D1 examples](https://developers.cloudflare.com/d1/examples/query-d1-from-python-workers/).

## Deploy with an authenticated Free account

**Do not run remote steps until account and plan are verified.** No token or credentials should be sent in chat or committed. Authorize `wrangler login` in your own trusted CLI/browser and verify `wrangler whoami` and the dashboard plan. If selecting among accounts, confirm which Free account should host this demo. All credentials are Wrangler secrets.

1. Create one D1 database `nurture-surgical-demo` on the Free account:

   ```sh
   npx wrangler d1 create nurture-surgical-demo
   ```

   Replace the placeholder `database_id` in `cloudflare/backend/wrangler.toml` with the result. Do not change `workers_dev`, `preview_urls` or the service name.
2. Stage shared core and run the local backend tooling and migration first. Apply remote migration only after the local checks pass:

   ```sh
   python cloudflare/backend/stage.py
   cd cloudflare/backend
   uv run --locked pywrangler d1 migrations apply nurture-surgical-demo --local
   uv run --locked pywrangler d1 migrations apply nurture-surgical-demo --remote
   uv run --locked pywrangler deploy
   uv run --locked pywrangler secret put NURTURE_DEMO_KEY
   uv run --locked pywrangler secret put NURTURE_VOICE_SIGNING_KEY
   uv run --locked pywrangler secret put NURTURE_ADMIN_KEY
   ```

   Select three independent randomly generated secrets (at least 16 characters): one for client staff, one for synthetic machine voice intake, and one for admin aggregate access. Backend can remain private and is fail-closed until configured.
3. Deploy the gateway only after the private backend is ready:

   ```sh
   cd ../gateway
   sh stage-assets.sh
   npx wrangler@4.177.0 deploy --dry-run
   npx wrangler@4.177.0 secret put NURTURE_DEMO_KEY
   npx wrangler@4.177.0 secret put NURTURE_VOICE_SIGNING_KEY
   npx wrangler@4.177.0 secret put NURTURE_ADMIN_KEY
   npx wrangler@4.177.0 deploy
   ```

   Use the same corresponding credentials on each service. If a secret command offers to create a Worker that does not exist, check the target name and Free plan; do not activate a paid plan. Gateway deployment without configured secrets rejects protected endpoints with 503. Do not enable a public route on the backend.
4. On the resulting gateway URL verify the static dashboard loads, unauthorized API requests return 401, oversized or incorrectly signed requests are rejected, an authorized synthetic referral enters the pending Kanban column, an approved case moves to the booked column, and an audit event exists. Verify backend has no public URL. Test rate limits with a **small** controlled local/synthetic sequence, not a DDoS against Cloudflare.
5. Check the account's Workers/D1 usage dashboard after the smoke tests. Record actual usage and deployment URLs only after verification.

This is a deployment path for a portfolio demonstration, not a live clinical or regulated workload. Individual identity-provider authentication, full authorization and tenant boundaries, managed secrets, risk assessment, backup/restore and applicable agreements remain production prerequisites.
