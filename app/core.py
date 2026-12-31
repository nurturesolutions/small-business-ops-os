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


def validate_config(demo_key: str, voice_key: str, staff_actor: str):
    if len(demo_key) < 16:
        raise ValueError("Set NURTURE_DEMO_KEY to at least 16 characters")
    if voice_key and (len(voice_key) < 16 or hmac.compare_digest(voice_key.encode(), demo_key.encode())):
        raise ValueError("NURTURE_VOICE_SIGNING_KEY must be distinct from the demo key and at least 16 characters")
    if not staff_actor.strip() or len(staff_actor) > 64:
        raise ValueError("NURTURE_STAFF_ACTOR must be 1–64 characters")


def staff_identity(authorization: str, demo_key: str, staff_actor: str):
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(token.encode(), demo_key.encode()):
        raise HTTPException(401, "Invalid staff demo credential", headers={"WWW-Authenticate": "Bearer"})
    return staff_actor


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
