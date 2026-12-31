"""Private FastAPI Worker API: synthetic-only D1 persistence via service binding."""
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from core import (ADMIN_COUNTS_SQL, Decision, Referral, admin_identity, admin_overview, now,
                  session_identity, signed_voice_referral, staff_identity, validate_config)

app = FastAPI(title="Nurture Surgical OS — synthetic D1 API", version="0.3.0", docs_url=None, redoc_url=None, openapi_url=None)
CASE_FIELDS = "id,event_id,source,demo_patient,requested_slot,status,created_at"


def config(request: Request):
    env = request.scope["env"]
    def setting(name, default=""):
        value = getattr(env, name, None)
        return value if isinstance(value, str) else default
    key, voice, actor = setting("NURTURE_DEMO_KEY"), setting("NURTURE_VOICE_SIGNING_KEY"), setting("NURTURE_STAFF_ACTOR", "staff-demo")
    admin, admin_actor = setting("NURTURE_ADMIN_KEY"), setting("NURTURE_ADMIN_ACTOR", "admin-demo")
    try:
        validate_config(key, voice, actor, admin, admin_actor)
    except ValueError as exc:
        raise HTTPException(503, "Synthetic credentials not configured") from exc
    return key, voice, actor, admin, admin_actor


async def authorize(request: Request, authorization: str = Header(default="")):
    key, _, actor, _, _ = config(request)
    return staff_identity(authorization, key, actor)


async def rows(db, sql, *params):
    result = await db.prepare(sql).bind(*params).all()
    values = result.results
    return values.to_py() if hasattr(values, "to_py") else values


async def create_referral(db, referral, actor):
    values = (str(referral.event_id), referral.source, referral.demo_patient, referral.requested_slot)
    await db.prepare("INSERT INTO cases(event_id,source,demo_patient,requested_slot,created_at,created_by) VALUES(?,?,?,?,?,?) ON CONFLICT(event_id) DO NOTHING").bind(*values, now(), actor).run()
    record = (await rows(db, f"SELECT {CASE_FIELDS} FROM cases WHERE event_id=?", values[0]))[0]
    if tuple(record[k] for k in ("event_id", "source", "demo_patient", "requested_slot")) != values:
        raise HTTPException(409, "Event ID already used with different data")
    return record


@app.middleware("http")
async def prevent_cache(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.get("/healthz")
async def health():
    return {"status": "ok", "mode": "synthetic-only"}


@app.get("/api/session")
async def session(request: Request, authorization: str = Header(default="")):
    key, _, actor, admin, admin_actor = config(request)
    return session_identity(authorization, key, actor, admin, admin_actor)


@app.get("/api/admin/overview")
async def platform_overview(request: Request, authorization: str = Header(default="")):
    _, voice, _, admin, admin_actor = config(request)
    admin_identity(authorization, admin, admin_actor)
    counts = (await rows(request.scope["env"].DB, ADMIN_COUNTS_SQL))[0]
    return admin_overview(counts, "cloudflare-d1", voice)


@app.post("/api/referrals")
async def intake(request: Request, referral: Referral, actor: str = Depends(authorize)):
    return await create_referral(request.scope["env"].DB, referral, actor)


@app.post("/api/voice/dograh")
async def voice_intake(request: Request, x_nurture_timestamp: str = Header(default=""), x_nurture_signature: str = Header(default="")):
    _, voice, _, _, _ = config(request)
    referral = await signed_voice_referral(request, voice, x_nurture_timestamp, x_nurture_signature)
    return await create_referral(request.scope["env"].DB, referral, "dograh-demo")


@app.get("/api/cases", dependencies=[Depends(authorize)])
async def cases(request: Request):
    return await rows(request.scope["env"].DB, f"SELECT {CASE_FIELDS} FROM cases ORDER BY id DESC LIMIT 100")


@app.post("/api/cases/{case_id}/decision")
async def staff_decision(request: Request, case_id: int, decision: Decision, actor: str = Depends(authorize)):
    db = request.scope["env"].DB
    # Conditional UPDATE and partial unique index prevent a read-before-write race.
    # Audit trigger writes events in the same statement as the successful decision.
    await db.prepare("""UPDATE cases SET status=?, decided_at=?, decided_by=?
        WHERE id=? AND status='pending' AND (? <> 'approved' OR NOT EXISTS (
            SELECT 1 FROM cases AS reserved WHERE reserved.requested_slot=cases.requested_slot AND reserved.status='approved'))""").bind(decision.decision, now(), actor, case_id, decision.decision).run()
    records = await rows(db, f"SELECT {CASE_FIELDS} FROM cases WHERE id=?", case_id)
    if not records:
        raise HTTPException(404, "Case not found")
    record = records[0]
    if record["status"] == decision.decision:
        return record
    if record["status"] != "pending":
        raise HTTPException(409, "Case already decided")
    raise HTTPException(409, "Demo slot already reserved. Case remains pending.")


@app.get("/api/audit", dependencies=[Depends(authorize)])
async def audit(request: Request):
    return await rows(request.scope["env"].DB, "SELECT id,case_id,action,occurred_at,actor FROM audit ORDER BY id DESC LIMIT 200")
