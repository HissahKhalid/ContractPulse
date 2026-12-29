# Threat model
Scope: synthetic quote endpoints; no unrestricted network access, real financial actions, real bookings or generated-code execution.

| Threat | Control |
|---|---|
| Prompt injection in descriptions | Fixed trusted fixture data, role prompts, strict structured model output |
| Arbitrary execution | Allowlisted mapping operations only; no eval/exec/shell |
| Unknown fields / invented consent | Evidence references and required target check; deterministic missing consent block |
| Incorrect conversion | Decimal conversion, schema + independent legacy/new replay checks |
| Unsafe activation | Stored candidate hash, actual check results, session ownership, human approval and final replay |
| Session access | Random HttpOnly SameSite Strict cookie and hashed session ownership |
| Resource exhaustion | Configurable model, candidate, concurrency, per-session and global daily limits |
| Duplicate approval | State transition and exact candidate idempotency |
| Secret leakage | Server-side environment only; generic provider errors; no credentials logged |
| Tampered or interrupted state | Persist checkpoints, preserve evidence, reject stale candidates; no auto-resume promotion |

Residual risk: local DB trust, single-worker locking, basic quotas, finite fixture coverage, no enterprise authentication, no general-purpose isolation certification. Public deployment needs review of provider terms, quota, costs, TLS and stronger abuse prevention.
