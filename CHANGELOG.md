# Changelog

## Surgical workspace preview

- Responsive surgical-practice workspace with overview metrics, synthetic patient directory, referral Kanban, mock scheduling, communications, and audit views.
- Interactive public, browser-local preview with seeded sample cases. Staff sign-in uses the existing protected synthetic backend, separate from preview state.
- Preview behavior and JavaScript checks, plus existing backend and gateway tests.

## Cloudflare deployment checkpoint

- Deployed a static frontend and rate-limited Worker gateway, private FastAPI Worker, and US-jurisdiction D1 database on the confirmed Free account.
- Verified remote signed synthetic voice intake, staff approval, and an actor-attributed audit trail.
- Verified private backend routing, invalid credentials/signatures (401) and oversized payloads (413).

## Initial synthetic workflow

- FastAPI with local SQLite persistence and staff approval of mock scheduling tasks.
- Separate signed synthetic voice intake, idempotency, double-booking prevention, and audit events.
