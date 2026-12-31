"""Send one signed, synthetic Dograh-style event to the local demo."""
import hashlib
import hmac
import json
import os
import time
from urllib.request import Request, urlopen

secret = os.environ['NURTURE_VOICE_SIGNING_KEY'].encode()
body = json.dumps({
    'run_id': time.time_ns() // 1000,
    'demo_patient': 'DEMO-042',
    'requested_slot': '2030-01-15 10:00 UTC',
    'call_disposition': 'appointment_request',
}).encode()
timestamp = str(int(time.time()))
signature = hmac.new(secret, timestamp.encode() + b'.' + body, hashlib.sha256).hexdigest()
request = Request('http://127.0.0.1:8000/api/voice/dograh', data=body, headers={
    'Content-Type': 'application/json',
    'X-Nurture-Timestamp': timestamp,
    'X-Nurture-Signature': 'sha256=' + signature,
})
with urlopen(request, timeout=5) as response:
    print(response.read().decode())
