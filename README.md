# ContractPulse
**APIs break. Agents adapt. Evidence decides.**

A verification-first autonomous compatibility layer for AI agent tools. Built as a synthetic, inspectable hackathon prototype, not a production integration gateway.

## Why it matters

HTTP 200 and a schema-valid request can still change business meaning. In the synthetic booking quote fixture, a legacy value of 100 SAR must become 10,000 halalas. A flawed migration can return HTTP 200 with only 100 halalas. ContractPulse evaluates a restricted adapter against an independent verifier and blocks promotion until mandatory assertions and a human approval pass.

## Live prototype

- App: https://contractpulse-q2ob.onrender.com/
- GitHub: https://github.com/HissahKhalid/ContractPulse
- Live model: Groq, `openai/gpt-oss-120b` (server-side credentials).
- On 30 Dec 2026, the deployed prototype completed standard repair and semantic recovery and correctly blocked unsafe migration. 26 regression tests passed. See [live acceptance](docs/LIVE_ACCEPTANCE.md).

## Run locally (Python 3.12)

Extract the source directory, then use a terminal in **ContractPulse**:

```bash
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows PowerShell (instead):
# .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` (macOS/Linux: `cp .env.example .env`; Windows: `Copy-Item .env.example .env`). Configure server-side `LLM_API_KEY`, `LLM_MODEL`, and `LLM_BASE_URL` for an authorized OpenAI-compatible model provider that supports chat completions and JSON-object response format. Use the exact model ID available in your account. The API may incur charges; check quota and pricing before enabling public access. Never commit your .env, and never paste credentials into the browser. Without keys, the application still runs real deterministic sandbox cases but correctly stops before live autonomous generation.

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. API docs: http://127.0.0.1:8000/docs.

## Judge quick start

1. Choose **Semantic recovery**. The explicitly labelled seeded adapter is evaluated against the synthetic provider. It passes HTTP/schema for the primary case yet fails the monetary invariant.
2. With valid model credentials, the analyst and repair roles are invoked through the real configured API; a candidate is schema-validated and independently tested on five request fixtures.
3. If verification passes, approve the exact candidate; final replay must pass before sandbox activation. Select prior candidates or trace events to examine evidence. Download JSON receipt.
4. Choose **Unsafe migration**. Required customer consent is missing, so the independent policy gate blocks without a model call.
5. Choose **Standard repair** to exercise the live analyst and repair roles without a seeded candidate.

The seeded failure is deliberate, not attributed to an LLM. A failed model call is not replaced with a fake response.

## Architecture

```mermaid
flowchart LR
 UI[Web workspace] --> API[FastAPI]
 API --> O[Bounded orchestrator]
 O --> A[Live analyst role]
 O --> R[Live repair role]
 A --> M[Configured model API]
 R --> M
 O --> D[Restricted mapping interpreter]
 D --> S[Synthetic ASGI API]
 S --> V[Independent verifier]
 V -->|Failed checks| O
 V -->|Verified| G[Human approval]
 G --> F[Final replay + sandbox activation]
 O --> DB[(SQLite or PostgreSQL)]
 DB --> E[JSON receipt]
```

- **LLM**: semantic analysis and constrained mapping selection/replanning.
- **Deterministic**: diff, field/evidence validation, exact Decimal conversion, schema testing, HTTP replay, business invariants, budget enforcement, approval and receipt.
- **No arbitrary code**: only COPY, TO_INTEGER, SAR_TO_HALALAS.
- **No production integrations**: both API versions are local ASGI routes, invoked through HTTPX ASGITransport.
- **Persistence**: run snapshots, candidate history, events and checkpoints in SQLite or PostgreSQL. One web worker only.

## Tests and current evidence

```bash
python -m unittest discover -s tests -v
```

The tests use an injected, scripted model boundary **only in offline tests** to exercise orchestration and approval. Such test doubles are not part of the served product or demo. The live adapter calls the configured model service, and missing credentials produce an explicit failure.

See docs/TEST_REPORT.md for observed results and docs/evidence/ for actual no-credential HTTP smoke evidence. Do not represent offline scripted-model tests as real provider execution.

## Deployment preparation

1. Create a GitHub repository (public when ready and authorized), push this directory, and ensure .env and local DBs are excluded. Do not publish secrets.
2. Create a Render Web Service from the repo. Set build and start commands from render.yaml; use one worker. Set the environment variables securely.
3. For persistence across restarts or sleep, set DATABASE_URL to an authorized PostgreSQL connection string. SQLite is local/ephemeral on free web services. The PostgreSQL code path requires psycopg and has not been integration-tested in this workspace.
4. Health check /api/health. Confirm model_configured is true. Test the three scenarios in an incognito browser and verify all real model calls and evidence before publishing a Devpost entry.
5. Record actual screen footage. Provide the live link, public repo, 2–4 minute video, and setup summary. Never present a test double as a working AI demo.

The live web service and public repository are available above. The Devpost entry has not been submitted. Free-tier and quota conditions can change. Use the host's current settings.

## Known limitations

- Supports the included flat primitive request contracts, not arbitrary OpenAPI documents.
- Synthetic fixture metadata and finite regression checks; no guarantee for all inputs.
- Live model execution requires a valid configured provider; the deployed Groq integration was exercised successfully in two scenarios.
- A single worker and session-cookie ownership; no enterprise authentication or multi-instance locking.
- The UI is same-origin HTML/CSS/JavaScript; the published application was visually reviewed and exercised in a remote Chromium browser.
- Publicly accessible model endpoints incur cost/rate-limit risk; global daily calls and per-session limits are basic prototype protections, not distributed abuse prevention.
- No general-purpose external tool execution, no real payments, no production deployment of generated adapters.
- Interrupted runs resume from committed data, keeping prior call and candidate budgets; interrupted promotion cannot be retried automatically.
