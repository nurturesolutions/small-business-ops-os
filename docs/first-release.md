# First release — surgical coordination

## Objective and boundaries
Help staff follow an administrative referral from initial contact to scheduling decision without a lost or duplicate request. A local prototype validates the workflow with synthetic data only; this is not a production EHR, a clinical decision system, or a claim of HIPAA compliance.

## Acceptance criteria
- A voice or email event with a unique identifier creates a pending task.
- Retrying the same event returns the same case; conflicting replay is rejected.
- No slot is reserved before a staff decision; rejection never reserves a slot.
- Two approvals for the same synthetic slot cannot succeed.
- Staff can list cases and inspect the audit events, and state survives restarts.
- No live external system or patient record is accessed.

## Design decision
Use FastAPI, a server-served HTML dashboard and SQLite for the first locally runnable slice. A transaction protects state changes and their associated audit events; database uniqueness prevents duplicate events and mock double bookings. A staff bearer credential protects staff endpoints; a separate machine HMAC credential authorizes normalized synthetic voice intake only. The staff and machine roles cannot substitute for each other. Approval and intake events identify their demo actor. The mocked voice/email entry points accept a narrow structured payload, avoiding free-form patient data and prompt injection exposure in this release. No framework or agent service is needed to prove the core workflow.

Before a deployment using patient information, replace the demo credentials with authenticated individual users and managed machine identities and role-based authorization, enforce tenant isolation, implement secure secret handling, audit access and tamper resistance, backup/restore procedures, observability and incident response. Use authorized vendor integrations, data minimization, documented risk analysis, and applicable agreements. Real clinical and scheduling requirements must be validated with a practice and qualified privacy/security professionals.

## Delivery milestones
- [x] Local synthetic referral/task/approval path
- [x] Signed synthetic Dograh-style voice intake adapter
- [x] Visual Kanban and separate demo staff/machine access boundaries
- [ ] Deploy Dograh and test an authenticated signing bridge with synthetic calls
- [ ] Constrained email extraction and offline evaluation set
- [ ] Epic/FHIR sandbox integration and failure-path tests
- [ ] Customer discovery and pilot readiness checklist

## Evaluation plan
Record baseline task completion and failure cases with synthetic scenarios. Measure successful referral capture, duplicate rates, approval integrity, scheduling conflicts, latency and, once model use is introduced, extraction correctness and abstention behavior. Do not report real customer outcomes until observed in an authorized pilot.
