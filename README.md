IVR Python demo

Quickstart

1. Create a virtualenv and install:

```bash
python -m venv .venv
.venv\Scripts\activate    # Windows
python -m pip install -r requirements.txt
```

2. Run the app locally:

```bash
set IVR_TOKEN=dc8f8f777fddf890ce3f27c5034b6c4f
set PUBLIC_BASE=https://<your-ngrok-id>.ngrok.io
python app.py
```

3. Expose to the internet for webhooks (use ngrok):

```bash
ngrok http 5000
```

Set `PUBLIC_BASE` to the generated ngrok URL (https://xxxx.ngrok.io).

4. Start a call (replace number):

```bash
curl -X POST -H "Content-Type: application/json" -d '{"phone":"+15551234567"}' http://localhost:5000/start_call
```

Notes

- This demo uses an in-memory `CALL_STATE`; replace with Redis for persistence in production.
- Provider webhook and IVR instruction formats vary. Adapt `/ivr/<call_id>` and `/webhook/call_event` to match your provider (JSON, XML/TwiML, etc.).
- Secure webhooks by validating tokens/signatures before trusting requests.

Redis & webhook signing

- **Redis:** this scaffold now stores call state in Redis. Set `REDIS_URL` (e.g. `redis://localhost:6379/0`) before running.
- **Webhook signing:** to require HMAC-SHA256 validation of incoming webhooks, set `WEBHOOK_SECRET` to a shared secret. The app expects the provider to send a header `X-Signature` containing the hex HMAC-SHA256 of the raw request body (optionally prefixed with `sha256=`).

Environment example (Windows cmd):

```bash
set REDIS_URL=redis://localhost:6379/0
set WEBHOOK_SECRET=change-me-to-a-secret
set PUBLIC_BASE=https://<your-ngrok-id>.ngrok.io
set IVR_TOKEN=dc8f8f777fddf890ce3f27c5034b6c4f
python app.py
```

Next steps

- I'll implement stronger call-flow state persistence (Redis) and add example tests if you want.

Docker

Run the app and Redis with Docker Compose (no local Python required):

Windows / PowerShell or any shell with Docker:

```bash
docker compose up --build
```

You can set environment variables when launching (example):

```powershell
# $env:WEBHOOK_SECRET='change-me'
# $env:IVR_TOKEN='dc8f8f777fddf890ce3f27c5034b6c4f'
docker compose up --build
```

Notes:
- The compose file sets `REDIS_URL` to `redis://redis:6379/0` and exposes port `5000`.
- When running inside Docker on Windows, `PUBLIC_BASE` is set to `http://host.docker.internal:5000` by default so your machine can receive callbacks; override as needed.

Quick test (after `docker compose up` completes):

```bash
curl -X POST -H "Content-Type: application/json" -d '{"phone":"+15551234567"}' http://127.0.0.1:5000/start_call
# copy returned callId, then hit webhook (unsigned example):
curl -X POST -H "Content-Type: application/json" -d '{"callId":"<callId>","event":"answered"}' http://127.0.0.1:5000/webhook/call_event
curl http://127.0.0.1:5000/ivr/<callId>
```