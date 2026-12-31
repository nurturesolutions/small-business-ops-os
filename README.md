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
echo "$NURTURE_DEMO_KEY"
uvicorn app.main:from_env --factory --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000, enter the demo key, create a synthetic referral, then approve or reject it. The dashboard displays tasks and the audit trail. The demo database persists by default in `nurture-demo.sqlite3`. Interactive API docs: `/docs`.

Alternatively, with Docker and Compose installed, export the same key and run `docker compose up --build`. The port is bound to localhost and the demo database persists in a named volume.

### Verify

```sh
python -m unittest discover -s tests -v
```

Covered: credential enforcement, input boundaries, duplicate webhooks, conflicting replays, explicit approval/rejection, double-booking protection, durable case state, and audit events.

### What is deliberately not connected

No real patient data, phone calls, email accounts, LLM, Epic or other clinical system. The two fixed synthetic slots demonstrate the scheduling contract only. No live bookings or clinical recommendations are made. A single local demo credential is not production authentication. Do not expose this prototype publicly or enter patient information. See [scope and design](docs/first-release.md).

### First integration roadmap

1. Dograh: authenticated, signed, normalized synthetic call events.
2. Inbound email adapter with synthetic messages and constrained model extraction.
3. FHIR scheduling sandbox: read availability and book only after approved action (subject to supported API configuration).
4. Real practice pilot only after security, privacy, operational, integration and contractual readiness review.
