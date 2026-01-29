import os
import time
import json
import hmac
import hashlib
from urllib.parse import quote_plus

import requests
from flask import Flask, request, jsonify
from redis import Redis
# Try to fall back to fakeredis when a real Redis server isn't available.
try:
    import fakeredis
except Exception:
    fakeredis = None

APP = Flask(__name__)
SAMPLE_INIT_URL = "http://52.12.72.126/call.initiate"

TOKEN = os.getenv("IVR_TOKEN", "dc8f8f777fddf890ce3f27c5034b6c4f")
PUBLIC_BASE = os.getenv("PUBLIC_BASE", "https://your-public-domain.ngrok.io")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")

# Redis client (try real Redis, else fallback to fakeredis)
try:
    redis_client = Redis.from_url(REDIS_URL, decode_responses=True)
    # test connection
    redis_client.ping()
except Exception:
    if fakeredis:
        redis_client = fakeredis.FakeStrictRedis(decode_responses=True)
    else:
        # last-resort in-memory dict if fakeredis isn't installed
        class _DictRedis:
            def __init__(self):
                self.store = {}

            def get(self, k):
                return self.store.get(k)

            def set(self, k, v):
                self.store[k] = v

        redis_client = _DictRedis()


def redis_get_call(call_id):
    raw = redis_client.get(f"call:{call_id}")
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return {"raw": raw}


def redis_set_call(call_id, data):
    redis_client.set(f"call:{call_id}", json.dumps(data))


def build_initiate_url(phone, jumpTo="start", callId=None):
    params = {
        "numbertodial": phone,
        "jumpTo": jumpTo,
        "callId": callId or f"call-{phone}",
        "phone": phone,
        "token": TOKEN,
    }
    qs = "&".join(f"{k}={quote_plus(str(v))}" for k, v in params.items())
    qs += f"&callback_url={quote_plus(PUBLIC_BASE + '/webhook/call_event')}"
    return f"{SAMPLE_INIT_URL}?{qs}"


def verify_signature(req):
    """Verify HMAC-SHA256 signature in header 'X-Signature'. Returns True if ok or no secret set."""
    if not WEBHOOK_SECRET:
        return True
    sig = req.headers.get("X-Signature") or req.headers.get("X-Hub-Signature-256")
    if not sig:
        return False
    # allow header with or without 'sha256=' prefix
    if sig.startswith("sha256="):
        sig = sig.split("=", 1)[1]
    body = req.get_data() or b""
    computed = hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, sig)


@APP.route("/start_call", methods=["POST"])
def start_call():
    body = request.get_json(silent=True) or {}
    phone = body.get("phone") or request.args.get("phone")
    if not phone:
        return jsonify({"error": "missing phone"}), 400
    call_id = f"call-{phone}-{int(time.time())}"
    url = build_initiate_url(phone, jumpTo="start", callId=call_id)
    try:
        resp = requests.get(url, timeout=10)
        provider_txt = resp.text
        provider_status = resp.status_code
    except Exception as e:
        provider_txt = str(e)
        provider_status = 0
    state = {"state": "initiated", "phone": phone, "created": int(time.time())}
    redis_set_call(call_id, state)
    return jsonify({"initiated": True, "callId": call_id, "provider_status": provider_status, "provider_response": provider_txt}), 200


@APP.route("/webhook/call_event", methods=["POST", "GET"])
def call_event():
    if not verify_signature(request):
        return jsonify({"error": "invalid signature"}), 401
    data = request.get_json(silent=True) or request.values.to_dict()
    call_id = data.get("callId") or data.get("CallSid") or data.get("call_id")
    event = data.get("event") or data.get("status") or data.get("CallStatus")
    if call_id:
        curr = redis_get_call(call_id) or {}
        curr["last_event"] = data
        if event in ("completed", "hangup", "answered"):
            curr["state"] = event
        elif event in ("failed", "no-answer"):
            curr["state"] = "failed"
        redis_set_call(call_id, curr)
    return jsonify({"ok": True}), 200


@APP.route("/ivr/<call_id>", methods=["POST", "GET"])
def ivr(call_id):
    if not verify_signature(request):
        return jsonify({"error": "invalid signature"}), 401
    state = redis_get_call(call_id) or {"state": "start"}
    digit = request.values.get("Digits")
    if state.get("state") == "start":
        state["state"] = "menu"
        redis_set_call(call_id, state)
        twiml = f'''<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say voice="alice">Welcome to the demo IVR. Press 1 for sales, 2 for support.</Say>
  <Gather numDigits="1" action="/ivr/{call_id}" method="POST"/>
  <Hangup/>
</Response>'''
        return APP.response_class(twiml, mimetype="text/xml")
    else:
        if digit == "1":
            state["state"] = "sales"
            redis_set_call(call_id, state)
            twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say voice="alice">You selected sales. Transferring you now. Goodbye.</Say>
  <Dial>+15551231234</Dial>
  <Hangup/>
</Response>"""
            return APP.response_class(twiml, mimetype="text/xml")
        elif digit == "2":
            state["state"] = "support"
            redis_set_call(call_id, state)
            twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say voice="alice">You selected support. Please hold while we connect you.</Say>
  <Hangup/>
</Response>"""
            return APP.response_class(twiml, mimetype="text/xml")
        else:
            state["state"] = "invalid"
            redis_set_call(call_id, state)
            twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say voice="alice">Invalid choice. Goodbye.</Say>
  <Hangup/>
</Response>"""
            return APP.response_class(twiml, mimetype="text/xml")


if __name__ == "__main__":
    APP.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=True)
