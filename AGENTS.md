# Project working agreements

Build the smallest reliable vertical slice; reuse existing code and standard libraries before adding dependencies. The product uses synthetic data only. Do not introduce real patient information, clinical guidance, real scheduling or claims of HIPAA compliance without an authorized production readiness review.

- Keep the FastAPI contracts, explicit human approval, independent client/admin/machine authorization, signature and replay checks, unique booking constraint and audit integrity intact.
- Static public preview must never send mutations to backend APIs. Staff demo mode may only submit synthetic requests to the authenticated API.
- Keep the Cloudflare backend private, gateway paths and body sizes bounded, Free plan only and no paid external service/fallback. Do not alter account billing, existing unrelated Workers, or expose credential values. Never commit service tokens, API keys, local config, deployment credentials, generated vendored modules or patient data.
- Work on a reviewable branch, keep docs and actual behavior aligned, and run the smallest relevant tests. For broad changes: `python -m unittest discover -s tests -v`, `python -m unittest discover -s cloudflare/backend/tests -v`, `node --test cloudflare/gateway/test.mjs`, `node tests/test_dashboard.mjs`.
- Verify live deployments with small synthetic smoke tests; describe what is not verified. No public clinical or customer outcome claims without real evidence.
