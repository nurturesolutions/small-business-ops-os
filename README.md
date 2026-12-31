# small-business-ops-os

Secure, modular AI operations platform for small businesses: conversations, knowledge, scheduling, and human-approved actions.

## First vertical: Nurture Surgical OS

A **synthetic-data-only** prototype for surgical-practice coordination, not an EHR or clinical decision support product. The first slice models a normalized referral arriving by voice or email, a scheduling task, a staff decision, and a mock slot reservation with an audit trail.

### Run locally (Python 3.12)

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
export NURTURE_DEMO_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(24))')
export NURTURE_VOICE_SIGNING_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(24))')
echo "$NURTURE_DEMO_KEY"
uvicorn app.main:from_env --factory --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000, enter the demo key, create a synthetic referral, then approve or reject it. The visual Kanban shows pending, approved and rejected tasks alongside the audit trail. The demo database persists by default in `nurture-demo.sqlite3`. Interactive API docs: `/docs`.

Alternatively, with Docker and Compose installed, export the same key and run `docker compose up --build`. The port is bound to localhost and the demo database persists in a named volume.

### Authentication and authorization

The local prototype has two distinct trust boundaries: staff access via the configured bearer credential, and machine voice intake via a separate HMAC signing credential. Signed voice intake can create pending tasks only, never approve requests or inspect the task board. `GET /api/session` reports the demo staff identity and role. `NURTURE_STAFF_ACTOR` optionally names the demo staff actor in the audit record. No real patient data or live external calls are supported. Production requires individual identity-provider-backed accounts, validated roles, tenant isolation and the additional safeguards in the design document.

### Phone-assistant adapter (synthetic)

With the independent `NURTURE_VOICE_SIGNING_KEY` exported in the server and test shell, simulate a signed call result:

```sh
python scripts/simulate_voice.py
```

Refresh the Kanban; a new pending voice referral appears. The input contract models a normalized Dograh webhook result with a run ID, a synthetic patient alias, a mock slot, and an appointment-request disposition. The adapter validates a signed request and prevents duplicate referral creation. [Dograh webhook configuration](https://docs.dograh.com/developer/webhooks) supports custom payloads and authentication headers; a trusted bridge must sign its normalized payload for this endpoint. Dograh itself is not deployed or connected. No phone number, speech model, provider key or patient call is needed for the simulator.

### Verify

```sh
python -m unittest discover -s tests -v
```

Covered: credential enforcement and separated trust roles, signed intake freshness and replay protection, input boundaries, duplicate webhooks, conflicting replays, staff approval/rejection, double-booking protection, durable state and audit actors. Gateway tests: `node --test cloudflare/gateway/test.mjs`.

### What is deliberately not connected

No real patient data, live phone calls, email accounts, LLM, Epic or other clinical system. The two fixed synthetic slots demonstrate the scheduling contract only. No live bookings or clinical recommendations are made. The local demo credentials are not production identity management. Do not expose this prototype publicly or enter patient information. See [scope and design](docs/first-release.md).

### First integration roadmap

1. Deploy and test a Dograh voice agent and its trusted webhook bridge using fictional scenarios.
2. Inbound email adapter with synthetic messages and constrained model extraction.
3. FHIR scheduling sandbox: read availability and book only after approved action (subject to supported API configuration).
4. Real practice pilot only after security, privacy, operational, integration and contractual readiness review.

## Cloudflare deployment

See [free-tier Worker gateway + private FastAPI Worker + D1 deployment](cloudflare/README.md). The local Docker and SQLite development path remains supported. A Cloudflare deployment requires an authenticated Free account and real D1 database ID.
