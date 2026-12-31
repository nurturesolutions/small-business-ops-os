"""CPython contract tests with SQLite exercising the actual D1 migration and SQL.
This is a local binding stand-in, not a Wrangler/Pyodide integration test.
"""
import hmac
import importlib.util
import json
import sqlite3
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base / "src"))
sys.path.insert(0, str(base.parent.parent / "app"))
spec = importlib.util.spec_from_file_location("d1_worker", base / "src/main.py")
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


class Statement:
    def __init__(self, db, sql):
        self.db, self.sql, self.params = db, sql, ()

    def bind(self, *params):
        self.params = params
        return self

    async def all(self):
        with self.db:
            result = self.db.execute(self.sql, self.params)
            return SimpleNamespace(results=[dict(row) for row in result.fetchall()])

    run = all


class LocalD1:
    def __init__(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript((base / "migrations/0001_synthetic.sql").read_text())

    def prepare(self, sql):
        return Statement(self.db, sql)


class D1WorkerTest(unittest.TestCase):
    def setUp(self):
        db = LocalD1()
        self.addCleanup(db.db.close)
        self.env = SimpleNamespace(DB=db, NURTURE_DEMO_KEY="demo-staff-key-1234", NURTURE_VOICE_SIGNING_KEY="demo-voice-key-1234")
        async def local_worker(scope, receive, send):
            await worker.app(dict(scope, env=self.env), receive, send)
        self.client = TestClient(local_worker)
        self.client.headers.update({"Authorization": "Bearer demo-staff-key-1234"})

    def payload(self, **overrides):
        return dict(event_id=str(uuid4()), demo_patient="DEMO-001", requested_slot="2030-01-15 09:00 UTC", source="email") | overrides

    def voice(self, **overrides):
        payload = dict(run_id=1, demo_patient="DEMO-001", requested_slot="2030-01-15 09:00 UTC", call_disposition="appointment_request") | overrides
        timestamp = str(int(time.time()))
        data = json.dumps(payload).encode()
        signature = hmac.digest(self.env.NURTURE_VOICE_SIGNING_KEY.encode(), timestamp.encode() + b"." + data, "sha256").hex()
        return self.client.post("/api/voice/dograh", content=data, headers={"X-Nurture-Timestamp":timestamp, "X-Nurture-Signature":"sha256="+signature})

    def decide(self, case, decision="approved"):
        return self.client.post(f"/api/cases/{case['id']}/decision", json={"decision": decision})

    def test_d1_referral_and_atomic_decision(self):
        payload = self.payload()
        first = self.client.post("/api/referrals", json=payload).json()
        self.assertEqual(first, self.client.post("/api/referrals", json=payload).json())
        self.assertEqual(self.client.post("/api/referrals", json=payload | {"source":"voice"}).status_code, 409)
        second = self.client.post("/api/referrals", json=self.payload(demo_patient="DEMO-002")).json()
        self.assertEqual(self.decide(first).status_code, 200)
        self.assertEqual(self.decide(first).status_code, 200)
        self.assertEqual(self.decide(second).status_code, 409)
        self.assertEqual(self.decide(second, "rejected").status_code, 200)
        self.assertEqual(self.decide(second).status_code, 409)
        audit = self.client.get("/api/audit").json()
        self.assertEqual(sum(a["action"] == "synthetic_slot_reserved" for a in audit), 1)
        self.assertEqual(len(audit), 7)
        self.assertEqual({a["actor"] for a in audit}, {"staff-demo"})

    def test_signed_voice_and_separate_authentication(self):
        self.assertEqual(self.client.post("/api/voice/dograh", content=b"{}").status_code, 401)
        self.assertEqual(self.voice().status_code, 200)
        self.assertEqual(self.voice().status_code, 200)
        self.assertEqual(self.voice(demo_patient="DEMO-002").status_code, 409)
        self.assertEqual(self.voice(demo_patient="real person").status_code, 422)
        self.assertEqual({a["actor"] for a in self.client.get("/api/audit").json()}, {"dograh-demo"})
        self.client.headers.update({"Authorization":"Bearer demo-voice-key-1234"})
        self.assertEqual(self.client.get("/api/cases").status_code, 401)
        self.assertEqual(self.client.post("/api/cases/1/decision",json={"decision":"approved"}).status_code, 401)
        self.env.NURTURE_VOICE_SIGNING_KEY = self.env.NURTURE_DEMO_KEY
        self.assertEqual(self.client.get("/api/session").status_code, 503)

    def test_admin_aggregate_only_and_role_isolation(self):
        self.env.NURTURE_ADMIN_KEY = 'demo-admin-key-1234'
        self.env.NURTURE_ADMIN_ACTOR = 'platform-demo'
        self.assertEqual(self.client.get('/api/admin/overview').status_code,401)
        case = self.client.post('/api/referrals', json=self.payload()).json()
        self.assertEqual(self.voice().status_code,200)
        self.client.headers.update({'Authorization':'Bearer demo-admin-key-1234'})
        self.assertEqual(self.client.get('/api/session').json(), {'actor':'platform-demo','role':'admin','mode':'synthetic-only'})
        self.assertEqual(self.client.get('/api/cases').status_code,401)
        self.assertEqual(self.client.get('/api/audit').status_code,401)
        self.assertEqual(self.client.post('/api/referrals',json=self.payload()).status_code,401)
        self.assertEqual(self.decide(case).status_code,401)
        result = self.client.get('/api/admin/overview')
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()['counts'],{'cases':2,'pending':2,'approved':0,'rejected':0,'voice':1,'email':1,'audit_events':4})
        self.assertEqual(result.json()['storage'],'cloudflare-d1')
        self.assertNotIn('DEMO-001',result.text)
        self.env.NURTURE_ADMIN_KEY=self.env.NURTURE_DEMO_KEY
        self.assertEqual(self.client.get('/api/admin/overview').status_code,503)

    def test_read_caps(self):
        for n in range(101):
            self.assertEqual(self.client.post("/api/referrals", json=self.payload()).status_code, 200)
        self.assertEqual(len(self.client.get("/api/cases").json()),100)
        self.assertEqual(len(self.client.get("/api/audit").json()),200)
        self.env.NURTURE_ADMIN_KEY='demo-admin-key-1234'
        self.client.headers.update({'Authorization':'Bearer demo-admin-key-1234'})
        counts=self.client.get('/api/admin/overview').json()['counts']
        self.assertEqual((counts['cases'],counts['audit_events']),(100,200))


if __name__ == "__main__":
    unittest.main()
