# Test report — 30 December 2026

**Update:** the regression suite now has 26 passing tests and three live acceptance scenarios were exercised on the public deployment. See [LIVE_ACCEPTANCE.md](LIVE_ACCEPTANCE.md) for observed results. The historical no-model tests below remain preserved as a separate baseline.

## Observed results
- Python compilation: passed.
- JavaScript syntax (`node --check`): passed.
- Automated regression suite: **24 tests passed** using Python unittest.
- Local Uvicorn HTTP server: started successfully; /api/health, frontend HTML, JS and all three scenario endpoints responded.
- Actual no-credential sandbox smoke test (tests/smoke_http.py): passed its asserted behaviors.

| Scenario | Actual runtime state | Observed evidence |
|---|---|---|
| Standard repair | FAILED — model configuration missing | Legacy request rejected by the actual synthetic v2 provider; zero LLM requests |
| Semantic recovery | FAILED — model configuration missing after deterministic verification | Seeded faulty adapter received HTTP 200; baseline was 10,000 halalas and candidate 100 halalas; mandatory semantic assertion failed; zero LLM requests |
| Unsafe migration | BLOCKED | Required consent has no authorized legacy source; no adapter activation, zero LLM requests |

Actual JSON receipts for these three no-model runs are included in docs/evidence. The seeded adapter is a deliberately faulty fixture, not an LLM output.

## Offline model-boundary tests
The suite injects a scripted test-only model interface to exercise completion, recovery, exact-hash approval, rejection, budget and session ownership. The interpreter, synthetic API and verifier operate normally during these tests. Passing these tests does **not** establish quality or performance of a real remote LLM.

## Historical baseline limitations (before live deployment)
- Live model API requests: credentials were not provided. No such requests were claimed or fabricated.
- PostgreSQL service integration: driver path provided; no database credentials or server available.
- Visual browser rendering / full browser interactions: local Chromium launcher existed but its browser executable was missing. The frontend was served and JS syntax checked, but a visual screenshot review was not completed.
- Public hosting and Devpost submission: not performed.
- No performance, accuracy or production reliability claim beyond these specific checks.

## Reproduce
```bash
python -m unittest discover -s tests -v
python tests/smoke_http.py
node --check app/static/app.js
```

The smoke test temporarily starts a local Uvicorn service on port 8766 and intentionally clears model settings. It rewrites the actual evidence JSON files.
