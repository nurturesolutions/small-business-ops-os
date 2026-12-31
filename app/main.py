"""Synthetic referral coordination demo. No clinical data or real appointments."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from app.core import (ADMIN_COUNTS_SQL, Decision, Referral, SLOTS, admin_identity, admin_overview,
                      now, session_identity, signed_voice_referral, staff_identity, validate_config)
SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    id INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL,
    source TEXT NOT NULL CHECK(source IN ('voice','email')),
    demo_patient TEXT NOT NULL, requested_slot TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_booking_per_slot ON cases(requested_slot)
    WHERE status = 'approved';
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id),
    action TEXT NOT NULL, occurred_at TEXT NOT NULL, actor TEXT NOT NULL
);
"""


def create_app(db_path: str | Path, demo_key: str, voice_key: str = "", staff_actor: str = "staff-demo",
               admin_key: str = "", admin_actor: str = "admin-demo") -> FastAPI:
    validate_config(demo_key, voice_key, staff_actor, admin_key, admin_actor)

    def connect():
        db = sqlite3.connect(db_path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    with closing(connect()) as db, db:
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        if "actor" not in {row["name"] for row in db.execute("PRAGMA table_info(audit)")}:
            db.execute("ALTER TABLE audit ADD COLUMN actor TEXT NOT NULL DEFAULT 'legacy-demo'")

    app = FastAPI(title="Nurture Surgical OS — synthetic demo", version="0.2.0")
    app.mount("/assets", StaticFiles(directory=Path(__file__).with_name("assets")), name="assets")

    def authorize(authorization: str = Header(default="")):
        return staff_identity(authorization, demo_key, staff_actor)

    def write_audit(db, case_id, action, actor):
        db.execute("INSERT INTO audit(case_id, action, occurred_at, actor) VALUES (?, ?, ?, ?)", (case_id, action, now(), actor))

    @app.middleware("http")
    async def prevent_cache(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/healthz")
    def health():
        return {"status": "ok", "mode": "synthetic-only"}

    @app.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(Path(__file__).with_name("dashboard.html"))

    @app.get("/api/session")
    def session(authorization: str = Header(default="")):
        return session_identity(authorization, demo_key, staff_actor, admin_key, admin_actor)

    @app.get("/api/admin/overview")
    def platform_overview(authorization: str = Header(default="")):
        admin_identity(authorization, admin_key, admin_actor)
        with closing(connect()) as db:
            return admin_overview(db.execute(ADMIN_COUNTS_SQL).fetchone(), "sqlite", voice_key)

    def create_referral(referral: Referral, actor: str):
        values = (str(referral.event_id), referral.source, referral.demo_patient, referral.requested_slot)
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            record = db.execute("SELECT * FROM cases WHERE event_id = ?", (values[0],)).fetchone()
            if record:
                if tuple(record[k] for k in ("event_id", "source", "demo_patient", "requested_slot")) != values:
                    raise HTTPException(409, "Event ID already used with different data")
                return dict(record)
            cursor = db.execute("INSERT INTO cases(event_id, source, demo_patient, requested_slot, created_at) VALUES (?, ?, ?, ?, ?)", (*values, now()))
            write_audit(db, cursor.lastrowid, "referral_received", actor)
            write_audit(db, cursor.lastrowid, "staff_approval_requested", actor)
            return dict(db.execute("SELECT * FROM cases WHERE id = ?", (cursor.lastrowid,)).fetchone())

    @app.post("/api/referrals")
    def intake(referral: Referral, actor: str = Depends(authorize)):
        return create_referral(referral, actor)

    @app.post("/api/voice/dograh")
    async def voice_intake(request: Request, x_nurture_timestamp: str = Header(default=""),
                           x_nurture_signature: str = Header(default="")):
        """Local signed simulator/bridge; Dograh native payload auth is not HMAC."""
        referral = await signed_voice_referral(request, voice_key, x_nurture_timestamp, x_nurture_signature)
        # Keep the SQLite transaction out of the async request event loop.
        return await run_in_threadpool(create_referral, referral, "dograh-demo")

    @app.get("/api/cases", dependencies=[Depends(authorize)])
    def cases():
        with closing(connect()) as db:
            return [dict(row) for row in db.execute("SELECT * FROM cases ORDER BY id DESC")]

    @app.post("/api/cases/{case_id}/decision")
    def staff_decision(case_id: int, decision: Decision, actor: str = Depends(authorize)):
        try:
            with closing(connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                record = db.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
                if not record:
                    raise HTTPException(404, "Case not found")
                if record["status"] == decision.decision:
                    return dict(record)  # Safe retry, no duplicate audit entry.
                if record["status"] != "pending":
                    raise HTTPException(409, "Case already decided")
                db.execute("UPDATE cases SET status = ? WHERE id = ?", (decision.decision, case_id))
                write_audit(db, case_id, "staff_" + decision.decision, actor)
                if decision.decision == "approved":
                    write_audit(db, case_id, "synthetic_slot_reserved", actor)
                return dict(db.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone())
        except sqlite3.IntegrityError as exc:
            if "cases.requested_slot" not in str(exc):
                raise
            raise HTTPException(409, "Demo slot already reserved. Case remains pending.") from exc

    @app.get("/api/audit", dependencies=[Depends(authorize)])
    def audit():
        with closing(connect()) as db:
            return [dict(row) for row in db.execute("SELECT * FROM audit ORDER BY id DESC")]

    return app


def from_env():
    return create_app(os.environ.get("NURTURE_DB", "nurture-demo.sqlite3"), os.environ.get("NURTURE_DEMO_KEY", ""),
                      os.environ.get("NURTURE_VOICE_SIGNING_KEY", ""), os.environ.get("NURTURE_STAFF_ACTOR", "staff-demo"),
                      os.environ.get("NURTURE_ADMIN_KEY", ""), os.environ.get("NURTURE_ADMIN_ACTOR", "admin-demo"))
