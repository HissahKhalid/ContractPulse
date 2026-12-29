# Implementation notes
- app/fixtures.py: synthetic old/new API requests, trusted evidence, intentionally flawed seed, independent cases.
- app/model.py: real OpenAI-compatible HTTP calls; validated Pydantic outputs; no runtime fallback to scripted responses.
- app/engine.py: pure transformation interpreter and independent verification, replay using HTTPX against FastAPI ASGI routes.
- app/orchestrator.py: state transition allowlist, persisted checkpoints, bounded retry and promotion.
- app/store.py: durable run JSON and global daily model quota; one process / worker.
- app/main.py: session-scoped REST API, ownership, CSRF origin check, explicit candidate ID/hash gate and idempotent approval.
- app/static: original Evidence Chamber design, actual events, JSON inspector and receipt endpoint.

The verifier evaluates five fixture requests (including independent decimal, zero and boundary cases); it compares actual legacy/new responses for customer, date, currency and monetary amount. Model confidence is never a verifier input.
