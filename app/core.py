"""Shared synthetic API contracts, credential and signature validation."""
import hmac
import time
from datetime import datetime, timezone
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

SLOTS = ("2030-01-15 09:00 UTC", "2030-01-15 10:00 UTC")

class Referral(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID
    source: Literal["voice", "email"]
    demo_patient: str = Field(pattern=r"^DEMO-[0-9]{3}$", min_length=8, max_length=8)
    requested_slot: Literal["2030-01-15 09:00 UTC", "2030-01-15 10:00 UTC"]


class DograhReferral(BaseModel):
    """Synthetic payload template, not Dograh's default webhook payload."""
    model_config = ConfigDict(extra="forbid")
    run_id: int = Field(gt=0, le=2**63 - 1, strict=True)
    demo_patient: str = Field(pattern=r"^DEMO-[0-9]{3}$", min_length=8, max_length=8)
    requested_slot: Literal["2030-01-15 09:00 UTC", "2030-01-15 10:00 UTC"]
    call_disposition: Literal["appointment_request"]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]


def now():
    return datetime.now(timezone.utc).isoformat()


def validate_config(demo_key: str, voice_key: str, staff_actor: str, admin_key: str = "", admin_actor: str = "admin-demo"):
    keys = [key for key in (demo_key, voice_key, admin_key) if key]
    if not demo_key or any(not 16 <= len(key) <= 256 for key in keys):
        raise ValueError("Configured demo credentials must be 16–256 characters; staff credential is required")
    if len(set(keys)) != len(keys):
        raise ValueError("Staff, voice and admin credentials must be distinct")
    if any(not actor.strip() or len(actor) > 64 for actor in (staff_actor, admin_actor)):
        raise ValueError("Configured actor labels must be 1–64 characters")


def credential_matches(authorization: str, key: str):
    scheme, _, token = authorization.partition(" ")
    return bool(key) and scheme.lower() == "bearer" and hmac.compare_digest(token.encode(), key.encode())


def staff_identity(authorization: str, demo_key: str, staff_actor: str):
    if not credential_matches(authorization, demo_key):
        raise HTTPException(401, "Invalid staff demo credential", headers={"WWW-Authenticate": "Bearer"})
    return staff_actor


def admin_identity(authorization: str, admin_key: str, admin_actor: str):
    if not admin_key:
        raise HTTPException(503, "Synthetic admin access not configured")
    if not credential_matches(authorization, admin_key):
        raise HTTPException(401, "Invalid admin demo credential", headers={"WWW-Authenticate": "Bearer"})
    return admin_actor


def session_identity(authorization: str, demo_key: str, staff_actor: str, admin_key: str, admin_actor: str):
    if credential_matches(authorization, admin_key):
        return {"actor": admin_actor, "role": "admin", "mode": "synthetic-only"}
    return {"actor": staff_identity(authorization, demo_key, staff_actor), "role": "staff", "mode": "synthetic-only"}


# Bounded anonymous aggregate: no patient aliases, event IDs, or individual audit records.
ADMIN_COUNTS_SQL = """SELECT COUNT(*) AS cases,
    COUNT(CASE WHEN status='pending' THEN 1 END) AS pending,
    COUNT(CASE WHEN status='approved' THEN 1 END) AS approved,
    COUNT(CASE WHEN status='rejected' THEN 1 END) AS rejected,
    COUNT(CASE WHEN source='voice' THEN 1 END) AS voice,
    COUNT(CASE WHEN source='email' THEN 1 END) AS email,
    (SELECT COUNT(*) FROM (SELECT id FROM audit ORDER BY id DESC LIMIT 200)) AS audit_events
    FROM (SELECT status,source FROM cases ORDER BY id DESC LIMIT 100)"""


def admin_overview(counts, storage: str, voice_key: str):
    return {"status": "ok", "mode": "synthetic-only", "storage": storage,
            "counts": dict(counts), "limits": {"cases": 100, "audit_events": 200},
            "integrations": {"voice_intake_configured": bool(voice_key), "telephony_live": False,
                             "email_live": False, "ehr_live": False, "llm_live": False},
            "role_model": "shared-demo-credentials", "tenant_isolation": False}


async def signed_voice_referral(request: Request, voice_key: str, timestamp: str, signature: str) -> Referral:
    if not voice_key:
        raise HTTPException(503, "Synthetic voice intake not configured")
    if (not timestamp.isascii() or not timestamp.isdecimal() or len(timestamp) > 12
            or abs(time.time() - int(timestamp)) > 300):
        raise HTTPException(401, "Invalid voice signature or timestamp")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 4096:
            raise HTTPException(413, "Synthetic webhook payload too large")
        body.extend(chunk)
    expected = "sha256=" + hmac.digest(voice_key.encode(), timestamp.encode() + b"." + bytes(body), "sha256").hex()
    if not hmac.compare_digest(expected.encode(), signature.encode()):
        raise HTTPException(401, "Invalid voice signature or timestamp")
    try:
        payload = DograhReferral.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(422, "Invalid synthetic voice referral") from exc
    return Referral(event_id=uuid5(NAMESPACE_URL, f"nurture-demo/dograh/{payload.run_id}"),
                    source="voice", demo_patient=payload.demo_patient, requested_slot=payload.requested_slot)
