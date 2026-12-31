import tempfile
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
        self.client = TestClient(create_app(self.path, 'test-key-123456789'))
        self.client.headers.update({'Authorization': 'Bearer test-key-123456789'})

    def payload(self, **changes):
        return dict(event_id=str(uuid4()), source='voice', demo_patient='DEMO-001', requested_slot=SLOTS[0]) | changes

    def intake(self, payload=None):
        result = self.client.post('/api/referrals', json=payload or self.payload())
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def decide(self, case, decision='approved'):
        return self.client.post(f"/api/cases/{case['id']}/decision", json={'decision': decision})

    def test_auth_and_demo_boundary(self):
        anonymous = TestClient(create_app(self.path, 'test-key-123456789'))
        self.assertEqual(anonymous.get('/api/cases').status_code, 401)
        self.assertEqual(anonymous.post('/api/referrals', json=self.payload()).status_code, 401)
        self.assertEqual(anonymous.post('/api/cases/1/decision', json={'decision': 'approved'}).status_code, 401)
        self.assertEqual(anonymous.get('/api/audit').status_code, 401)
        self.assertEqual(self.client.post('/api/referrals', json=self.payload(demo_patient='Real Name')).status_code, 422)
        self.assertEqual(self.client.post('/api/referrals', json=self.payload(patient_name='Do not accept')).status_code, 422)
        self.assertEqual(self.client.get('/healthz').json()['mode'], 'synthetic-only')
        self.assertIn('SYNTHETIC DATA ONLY', self.client.get('/').text)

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
