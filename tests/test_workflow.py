import hmac
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from app.main import create_app, SLOTS


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'demo.db'
        self.client = TestClient(create_app(self.path, 'test-key-123456789', 'voice-key-12345678', 'test-staff'))
        self.client.headers.update({'Authorization': 'Bearer test-key-123456789'})

    def payload(self, **changes):
        return dict(event_id=str(uuid4()), source='voice', demo_patient='DEMO-001', requested_slot=SLOTS[0]) | changes

    def intake(self, payload=None):
        result = self.client.post('/api/referrals', json=payload or self.payload())
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def decide(self, case, decision='approved'):
        return self.client.post(f"/api/cases/{case['id']}/decision", json={'decision': decision})

    def voice(self, payload=None, timestamp=None, key='voice-key-12345678'):
        body = json.dumps(payload or {'run_id': 123, 'requested_slot': SLOTS[0],
                                      'demo_patient': 'DEMO-009', 'call_disposition': 'appointment_request'}).encode()
        timestamp = str(int(time.time()) if timestamp is None else timestamp)
        signature = hmac.digest(key.encode(), timestamp.encode() + b'.' + body, 'sha256').hex()
        return self.client.post('/api/voice/dograh', content=body, headers={
            'Content-Type': 'application/json', 'X-Nurture-Timestamp': timestamp,
            'X-Nurture-Signature': 'sha256=' + signature})

    def test_auth_and_demo_boundary(self):
        anonymous = TestClient(create_app(self.path, 'test-key-123456789'))
        self.assertEqual(anonymous.get('/api/cases').status_code, 401)
        self.assertEqual(anonymous.get('/api/session').status_code, 401)
        self.assertEqual(self.client.get('/api/session').json(), {'actor': 'test-staff', 'role': 'staff', 'mode': 'synthetic-only'})
        self.assertEqual(anonymous.post('/api/referrals', json=self.payload()).status_code, 401)
        self.assertEqual(anonymous.post('/api/cases/1/decision', json={'decision': 'approved'}).status_code, 401)
        self.assertEqual(anonymous.get('/api/audit').status_code, 401)
        self.assertEqual(self.client.post('/api/referrals', json=self.payload(demo_patient='Real Name')).status_code, 422)
        self.assertEqual(self.client.post('/api/referrals', json=self.payload(patient_name='Do not accept')).status_code, 422)
        self.assertEqual(self.client.get('/healthz').json()['mode'], 'synthetic-only')
        self.assertIn('SYNTHETIC DATA ONLY', self.client.get('/').text)

    def test_voice_intake_authentication_and_roles(self):
        self.assertEqual(self.voice(key='invalid-voice-signature').status_code, 401)
        self.assertEqual(self.voice(key='test-key-123456789').status_code, 401)
        self.assertEqual(self.voice(timestamp=int(time.time()) - 301).status_code, 401)
        self.assertEqual(self.voice(timestamp=int(time.time()) + 301).status_code, 401)
        self.assertEqual(self.client.post('/api/voice/dograh', content=b'{}').status_code, 401)
        self.assertEqual(self.client.post('/api/voice/dograh', content=b'x' * 4097,
                         headers={'X-Nurture-Timestamp':str(int(time.time()))}).status_code, 413)
        unconfigured = TestClient(create_app(Path(self.tmp.name) / 'no-voice.db', 'test-key-123456789'))
        self.assertEqual(unconfigured.post('/api/voice/dograh', content=b'{}').status_code, 503)
        with self.assertRaises(ValueError):
            create_app(self.path, 'test-key-123456789', 'test-key-123456789')
        voice_only = TestClient(create_app(self.path, 'test-key-123456789', 'voice-key-12345678'))
        voice_only.headers.update({'Authorization': 'Bearer voice-key-12345678'})
        self.assertEqual(voice_only.get('/api/cases').status_code, 401)
        self.assertEqual(voice_only.get('/api/audit').status_code, 401)
        self.assertEqual(voice_only.post('/api/referrals', json=self.payload()).status_code, 401)
        self.assertEqual(voice_only.post('/api/cases/1/decision', json={'decision':'approved'}).status_code, 401)
        self.assertEqual(self.client.get('/api/cases').json(), [])

    def test_signed_voice_replay_and_actor_audit(self):
        result = self.voice()
        self.assertEqual(result.status_code, 200, result.text)
        case = result.json()
        self.assertEqual((case['source'], case['status']), ('voice', 'pending'))
        self.assertEqual(self.voice().json(), case)
        conflicting = {'run_id':123, 'requested_slot':SLOTS[1], 'demo_patient':'DEMO-009',
                       'call_disposition':'appointment_request'}
        self.assertEqual(self.voice(conflicting).status_code, 409)
        invalid = conflicting | {'demo_patient':'Real Patient', 'recording_url':'https://example.invalid/audio'}
        result = self.voice(invalid)
        self.assertEqual(result.status_code, 422)
        self.assertNotIn('Real Patient', result.text)
        self.assertEqual(len(self.client.get('/api/cases').json()), 1)
        self.assertEqual(self.decide(case).status_code, 200)
        actors = {a['action']:a['actor'] for a in self.client.get('/api/audit').json()}
        self.assertEqual(actors, {'referral_received':'dograh-demo', 'staff_approval_requested':'dograh-demo',
                                 'staff_approved':'test-staff', 'synthetic_slot_reserved':'test-staff'})

    def test_admin_and_staff_roles_are_isolated(self):
        admin_key = 'test-admin-key-12345'
        app = create_app(self.path, 'test-key-123456789', 'voice-key-12345678', 'test-staff', admin_key, 'test-admin')
        admin = TestClient(app, headers={'Authorization': 'Bearer ' + admin_key})
        staff = TestClient(app, headers=self.client.headers)
        self.assertEqual(admin.get('/api/session').json(), {'actor':'test-admin', 'role':'admin', 'mode':'synthetic-only'})
        self.assertEqual(staff.get('/api/session').json()['role'], 'staff')
        self.assertEqual(staff.get('/api/admin/overview').status_code, 401)
        for path in ('/api/cases', '/api/audit'):
            self.assertEqual(admin.get(path).status_code, 401)
        self.assertEqual(admin.post('/api/referrals', json=self.payload()).status_code, 401)
        case = staff.post('/api/referrals', json=self.payload()).json()
        self.assertEqual(admin.post(f"/api/cases/{case['id']}/decision", json={'decision':'approved'}).status_code, 401)
        self.assertEqual(self.voice(key=admin_key).status_code, 401)
        self.assertEqual(self.voice().status_code, 200)
        result = admin.get('/api/admin/overview')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['counts'], {'cases':2, 'pending':2, 'approved':0, 'rejected':0, 'voice':2, 'email':0, 'audit_events':4})
        self.assertEqual(result.json()['role_model'], 'shared-demo-credentials')
        self.assertFalse(result.json()['tenant_isolation'])
        self.assertTrue(result.json()['integrations']['voice_intake_configured'])
        self.assertNotIn('DEMO-001', result.text)
        self.assertNotIn('DEMO-009', result.text)

    def test_optional_admin_key_and_collision(self):
        self.assertEqual(self.client.get('/api/admin/overview').status_code, 503)
        self.assertEqual(self.client.get('/api/session').status_code, 200)
        for key in ('test-key-123456789', 'voice-key-12345678', 'short'):
            with self.assertRaises(ValueError):
                create_app(self.path, 'test-key-123456789', 'voice-key-12345678', admin_key=key)

    def test_legacy_audit_actor_migration(self):
        db_path = Path(self.tmp.name) / 'legacy.db'
        with sqlite3.connect(db_path) as db:
            db.executescript("CREATE TABLE audit(id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL, action TEXT NOT NULL, occurred_at TEXT NOT NULL); INSERT INTO audit VALUES(1,1,'legacy','timestamp');")
        old = TestClient(create_app(db_path, 'test-key-123456789'), headers=self.client.headers)
        self.assertEqual(old.get('/api/audit').json()[0]['actor'], 'legacy-demo')

    def test_intake_and_retries(self):
        payload = self.payload(source='email')
        case = self.intake(payload)
        self.assertEqual(case['status'], 'pending')
        self.assertEqual(case, self.intake(payload))
        self.assertEqual(self.client.post('/api/referrals', json=payload | {'source': 'voice'}).status_code, 409)
        self.assertEqual(len(self.client.get('/api/cases').json()), 1)
        self.assertEqual(len(self.client.get('/api/audit').json()), 2)

    def test_approval_and_double_booking(self):
        first, second = self.intake(), self.intake(self.payload(demo_patient='DEMO-002'))
        self.assertEqual(self.decide(first).json()['status'], 'approved')
        self.assertEqual(self.decide(first).status_code, 200)
        self.assertEqual(self.decide(first, 'rejected').status_code, 409)
        self.assertEqual(self.decide(second).status_code, 409)
        self.assertEqual(self.client.get('/api/cases').json()[0]['status'], 'pending')
        actions = [a['action'] for a in self.client.get('/api/audit').json()]
        self.assertEqual(actions.count('synthetic_slot_reserved'), 1)
        self.assertEqual(actions.count('staff_approved'), 1)

    def test_rejected_case_and_persistence(self):
        case = self.intake()
        self.assertEqual(self.decide(case, 'rejected').json()['status'], 'rejected')
        self.assertEqual(self.decide(case).status_code, 409)
        other = self.intake(self.payload(demo_patient='DEMO-002'))
        self.assertEqual(self.decide(other).status_code, 200)
        restarted = TestClient(create_app(self.path, 'test-key-123456789'), headers=self.client.headers)
        self.assertEqual(len(restarted.get('/api/cases').json()), 2)
        self.assertEqual(restarted.get('/api/cases').json()[0]['status'], 'approved')


if __name__ == '__main__':
    unittest.main()
