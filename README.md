# Nurture Surgical OS

**AI-native coordination for independent surgical practices.**

Part of `small-business-ops-os`, NurtureSolutions' modular operations platform for conversations, knowledge, scheduling, and human-approved actions. Our vision is to give practice teams one workspace for the administrative journey from referral to follow-up, while keeping staff in control of consequential actions and integrating with existing clinical systems.

[View the live synthetic demo](https://nurture-surgical-gateway.nurturesolutions.workers.dev) · [First-release design](docs/first-release.md) · [Cloudflare deployment guide](cloudflare/README.md)

> **Portfolio demonstration only.** Use synthetic data exclusively. The demo is not an EHR, clinical decision support, patient-facing production service, or claim of HIPAA compliance. The interactive public preview uses only browser-local sample data; staff actions against the synthetic backend require the configured demo credential. No real patients, calls, email accounts, Epic system or clinical services are connected.

## How it works

1. A simulated voice or email referral enters the workspace as a pending scheduling task.
2. Staff review the request on a Kanban board and approve or reject it.
3. Approval reserves a synthetic slot; conflicting bookings are rejected.
4. An audit trail records intake, decision and simulated reservation, with actor identities.

Duplicate referrals are handled idempotently. A machine voice credential cannot approve tasks or inspect staff data. No language model is necessary for this first deterministic workflow.

## Features

| Capability | Status |
|---|---|
| Synthetic referral intake and visual Kanban | Implemented |
| Human-approved scheduling, rejection and mock booking-conflict protection | Implemented |
| Durable case state and actor-attributed audit events | Implemented |
| Login screen, client workspace, separate platform admin overview | Implemented; demo shared keys, no individual identities |
| Separate client/staff and admin bearer credentials, HMAC-signed machine access | Implemented; no cross-role data access |
| Normalized Dograh-style webhook simulator and replay protection | Implemented; Dograh not connected |
| Local FastAPI/SQLite and protected Cloudflare Workers/D1 | Implemented |
| Interactive credential-free synthetic browser preview | Implemented; local-only sample actions |
| Overview, patient directory, referral Kanban, mock schedule, communications and audit views | Implemented |
| Live voice agent and trusted signing bridge | Planned |
| Email extraction with constrained outputs and offline evaluation | Planned |
| FHIR/Epic scheduling sandbox and failure-path tests | Planned |
| Surgical task templates, documentation drafts and staff copilot | Exploration |
| Individual identity, tenant isolation and pilot readiness review | Required before real practice use |

## Architecture

```mermaid
flowchart TD
    Staff[Staff browser / Kanban]
    Voice[Synthetic voice simulator]
    Gateway[Cloudflare Worker gateway]
    Backend[Private Python / FastAPI Worker]
    D1[(Cloudflare D1)]
    Local[Local FastAPI server]
    SQLite[(SQLite)]
    Staff -->|Bearer-authenticated actions| Gateway
    Voice -->|HMAC-signed referral| Gateway
    Gateway -->|Service binding| Backend
    Backend --> D1
    Staff -. Local development .-> Local
    Voice -. Local development .-> Local
    Local --> SQLite
```

The cloud gateway restricts methods and paths, bounds request bodies, checks authentication, and applies approximate rate limits. The backend independently validates access. D1 enforces booking uniqueness and writes audit events atomically. The local SQLite path uses transactions and database constraints. Both paths share synthetic API contracts and signature validation.

## Run locally (Python 3.12)

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
export NURTURE_DEMO_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(24))')
export NURTURE_VOICE_SIGNING_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(24))')
export NURTURE_ADMIN_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(24))')
echo "$NURTURE_DEMO_KEY"
uvicorn app.main:from_env --factory --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Select Explore client demo or Explore admin demo to see browser-local previews without credentials. In the client login, use the configured staff key for synthetic backend referrals and decisions. In the admin login, use the independent admin key for aggregate system status only. The Kanban displays pending, approved and rejected tasks alongside the audit trail. The demo database persists by default in `nurture-demo.sqlite3`. Local interactive API docs: `/docs`.

Alternatively, with Docker and Compose installed, export the same independent demo keys and run `docker compose up --build`. The port is bound to localhost and the demo database persists in a named volume.

### Simulate a signed voice referral

With `NURTURE_VOICE_SIGNING_KEY` exported in the server and test shell:

```sh
python scripts/simulate_voice.py
```

Refresh the Kanban to see the pending task. The synthetic contract models a normalized Dograh-style call result with a run ID, synthetic patient alias, mock slot and appointment-request disposition. [Dograh webhook configuration](https://docs.dograh.com/developer/webhooks) supports custom payloads and authentication headers; a trusted bridge must sign the normalized payload for this endpoint. No phone number, speech model, provider key or patient call is required.

### Access model

Client/staff access uses the configured bearer credential; `GET /api/session` reports the verified demo identity and role. `NURTURE_STAFF_ACTOR` names the demo staff actor in audit records. The independent optional `NURTURE_ADMIN_KEY` authorizes only the admin overview (`GET /api/admin/overview`), with aggregate synthetic counts and integration readiness; it cannot access case records, audit details or client mutation APIs. `NURTURE_ADMIN_ACTOR` names the demo admin. A separate machine HMAC key authorizes signed synthetic voice intake only. Server and gateway enforce these boundaries independently. Shared demo keys are not production identity management; client onboarding, individual account provisioning, role administration and tenant isolation remain planned. Keep credentials secret.

## Verification

```sh
python -m unittest discover -s tests -v
python -m unittest discover -s cloudflare/backend/tests -v
node --test cloudflare/gateway/test.mjs
node tests/test_dashboard.mjs
```

**Verified delivery:** 20 automated backend/gateway tests and the dashboard preview logic check passed, the local D1 migration passed, and a live signed synthetic voice referral was accepted through the deployed gateway, approved by staff, and recorded in the audit trail. Remote checks rejected missing staff credentials and voice credentials used as staff credentials (401), oversized payloads (413), and invalid voice signatures (401). Live client and admin sessions and the admin aggregate overview succeeded; cross-role and unauthenticated access returned 401. Browser navigation to the login, client and admin previews was verified. The backend’s workers.dev and preview URLs are disabled; the gateway is enabled and D1 uses US jurisdiction.

Tests cover credential enforcement, separated trust roles, signed intake freshness, input validation, duplicate and conflicting events, approval/rejection, booking conflicts, persistence and audit actors. These results validate the synthetic workflow, not clinical readiness, regulatory compliance, production uptime or customer outcomes.

## Roadmap

1. Deploy and test a Dograh voice agent and trusted signing bridge with fictional scenarios.
2. Add an inbound email adapter with synthetic messages, constrained extraction and an evaluation dataset.
3. Integrate a FHIR scheduling sandbox, reading availability and booking only through approved actions and supported API configuration.
4. Explore reusable surgical coordination templates, clinician-reviewed drafts and a permission-aware staff copilot.
5. Validate the workflow with practice operators; complete security, privacy, operational, contractual and integration readiness reviews before a real-data pilot.

The longer-term goal is a reusable operations layer that can coexist with an EHR. Replacing an EHR or supporting clinical decisions is outside the current release scope.

## Cloudflare deployment

See [the Worker gateway, private FastAPI Worker and D1 deployment guide](cloudflare/README.md) for configuration and cost boundaries. The existing demo is deployed at the gateway link above; the guide also documents the earlier dry-run checkpoint and the steps for a new deployment. A new deployment requires an authenticated Free account and a real D1 database ID. Do not expose the backend directly or send real patient information to the demo.

### OpenUI practice copilot (synthetic demonstration)

The client panel has a lightweight Copilot built on the open-source [OpenUI Lang](https://www.openui.com/docs/openui-lang/overview) parser and React renderer. Three sample prompts assemble typed metric, queue, note and navigation components from the currently loaded synthetic referrals. The UI can navigate to the existing staff review screens but cannot approve bookings or invoke write tools. Sample programs are deterministic, not LLM-generated; no provider, paid OpenUI Gateway, browser secrets, or external scripts are required. The runtime loads only when Copilot opens. Images are illustrative AI-generated editorial assets, not clinical images or actual patients.

To rebuild the checked-in local bundle and validate the OpenUI programs: `cd frontend && OPENUI_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1 npm ci && npm test && npm run build`. The runtime bundle is about 771 KiB uncompressed / 195 KiB gzip. A future live model integration should be separately configured per practice, with server-side credentials, authorization, safety and privacy review.
