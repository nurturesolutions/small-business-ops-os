"""Synthetic referral coordination demo. No clinical data or real appointments."""
import hmac
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

SLOTS = ("2030-01-15 09:00 UTC", "2030-01-15 10:00 UTC")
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
    action TEXT NOT NULL, occurred_at TEXT NOT NULL
);
"""


class Referral(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID
    source: Literal["voice", "email"]
    demo_patient: str = Field(pattern=r"^DEMO-[0-9]{3}$", min_length=8, max_length=8)
    requested_slot: Literal["2030-01-15 09:00 UTC", "2030-01-15 10:00 UTC"]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]


def now():
    return datetime.now(timezone.utc).isoformat()


def create_app(db_path: str | Path, demo_key: str) -> FastAPI:
    if len(demo_key) < 16:
        raise ValueError("Set NURTURE_DEMO_KEY to at least 16 characters")

    def connect():
        db = sqlite3.connect(db_path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    with closing(connect()) as db:
        db.executescript(SCHEMA)

    app = FastAPI(title="Nurture Surgical OS — synthetic demo", version="0.1.0")

    def authorize(authorization: str = Header(default="")):
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(token.encode(), demo_key.encode()):
            raise HTTPException(401, "Invalid demo credential", headers={"WWW-Authenticate": "Bearer"})

    def write_audit(db, case_id, action):
        db.execute("INSERT INTO audit(case_id, action, occurred_at) VALUES (?, ?, ?)", (case_id, action, now()))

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

    @app.post("/api/referrals", dependencies=[Depends(authorize)])
    def intake(referral: Referral):
        values = (str(referral.event_id), referral.source, referral.demo_patient, referral.requested_slot)
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            record = db.execute("SELECT * FROM cases WHERE event_id = ?", (values[0],)).fetchone()
            if record:
                if tuple(record[k] for k in ("event_id", "source", "demo_patient", "requested_slot")) != values:
                    raise HTTPException(409, "Event ID already used with different data")
                return dict(record)
            cursor = db.execute("INSERT INTO cases(event_id, source, demo_patient, requested_slot, created_at) VALUES (?, ?, ?, ?, ?)", (*values, now()))
            write_audit(db, cursor.lastrowid, "referral_received")
            write_audit(db, cursor.lastrowid, "staff_approval_requested")
            return dict(db.execute("SELECT * FROM cases WHERE id = ?", (cursor.lastrowid,)).fetchone())

    @app.get("/api/cases", dependencies=[Depends(authorize)])
    def cases():
        with closing(connect()) as db:
            return [dict(row) for row in db.execute("SELECT * FROM cases ORDER BY id DESC")]

    @app.post("/api/cases/{case_id}/decision", dependencies=[Depends(authorize)])
    def staff_decision(case_id: int, decision: Decision):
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
                write_audit(db, case_id, "staff_" + decision.decision)
                if decision.decision == "approved":
                    write_audit(db, case_id, "synthetic_slot_reserved")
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
    return create_app(os.environ.get("NURTURE_DB", "nurture-demo.sqlite3"), os.environ.get("NURTURE_DEMO_KEY", ""))
