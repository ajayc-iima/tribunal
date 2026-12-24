# Context file for OpenCode (keep this current every session)

## What this project is
The Tribunal: a web app where 4 advocate agents and 3 judge agents, all language models reached through OpenRouter, examine case TRB-JS-001 (was Jon Snow justified in killing Daenerys Targaryen). The user makes the final judgment. Read SPEC.md before any change.

## Fixed points (do not change without asking)
- Two versions in one app: V1 one model for all 7 roles, V2 seven different models. Model ids live only in the config module.
- All model calls go through the single OpenRouter client, which appends to the call log. Never call a model anywhere else.
- No majority, no count, no summary of verdicts anywhere.
- Every speech carries its side as data.
- Each run writes protocol.json and budget.json under runs/<run_id>/.
- OPENROUTER_API_KEY comes from the environment only. Never write it to a file, a log, a commit or the page.

## Left to you
Internal structure of modules, HTML layout and styling, test layout.

## How to verify
Run `python -m pytest -q` (offline, uses the mock client). Run `TRIBUNAL_MOCK=1 python app.py` and open the page. Do not make paid calls unless asked. Offline CLI check: `TRIBUNAL_MOCK=1 python -m tribunal.cli --version 1` and `python compare.py`. Before any push, check that the OpenRouter key prefix appears nowhere in the repo (the check must print nothing); `tests/test_security.py` also guards this.

## Current state (as of 2026-12-24)
- Implemented: `tribunal/config.py`, `tribunal/llm.py` (`OpenRouterClient` + `MockClient`), `tribunal/engine.py`, `tribunal/cli.py`, `app.py`, `web/index.html`, `compare.py`, `render.yaml`, empty `requirements.txt`, docs and tests.
- Case material and profiles are the official asset pack's, in `case/charge_sheet.md` and `case/profiles.md`; the asset pack `.docx` and walkthrough files are gitignored attachments.
- Tests: 105 passed offline. No live/paid OpenRouter calls were made during this build.
- Pending user action: live runs, copying real runs to `examples/`, filling `COMPARISON.md` with real `compare.py` figures, Render deployment/live URL, and personalizing `docs/turn-log.md`. All local build commits were pushed to `origin/main` (as of 2026-12-24).
- Key hygiene: a key value was found in the working-tree `.env.example` during Turn 5 and removed before commit (never in git history). If real, rotate it. `.env.example` must stay empty; `.env` is ignored.

## Conventions
Python 3.11+, standard library first. Small functions. Report gaps instead of guessing.

## Decisions log
- (2026-12-24) Chose the official asset pack workflow over the draft placeholder: one run = 4 independent advocate calls then 3 independent judge calls (7 calls total). Each advocate gets only the charge sheet, its own profile and its own side; each judge gets only its own profile, the charge sheet and all four advocate arguments (never another judge's ruling). The draft's 3 rounds/15 calls were superseded by the pack.
- (2026-12-24) Chose explicit `ID:` and `Side:` metadata in `case/profiles.md` parsed by `config.py`, mapping `justified` → `for` and `not justified` → `against`. Sides are never inferred from names. Config enforces 4 advocates (2 per side), 3 judges, unique ids.
- (2026-12-24) Chose model assignments from the asset pack/SPEC: V1 uses `openai/gpt-5-nano` for all 7 roles; V2 uses 7 distinct low-cost models from different companies (ids only in `tribunal/config.py`; `models_for(version)` validates completeness and distinctness).
- (2026-12-24) Chose JSON prompts for reliable storage: advocate keys `position`, `argument`, `strongest_point_against`, `doubt`, `closing`; judge keys `verdict`, `main_principle`, `reasons`, `strongest_objection`, `doubt`. Parser also accepts a judge reply with only `verdict` and `reasons` (other fields `null`), accepts a single JSON code fence, caps closing at 120 words, and keeps unparseable replies raw (`parsed: false` for advocates; `readable: false`, all parsed fields `null`, `raw_text` kept for judges) without guessing. No verdict aggregation anywhere.
- (2026-12-24) Chose one `OpenRouterClient.chat(model, messages, role)` in `tribunal/llm.py`: POST with stdlib `urllib`, `max_tokens` 400, `"usage": {"include": true}`, key read from env at call time, every call (including failures) appended to `call_log` with `role, model, prompt_tokens, completion_tokens, cost, latency_seconds, outcome`; failures logged then raised as `LLMError` with the key redacted. `MockClient` matches the interface for all tests.
- (2026-12-24) Chose engine failure behavior: a client failure stops the run via `SessionError` and no completed protocol/budget files are written; budget tokens/cost come only from the current run's slice of the call log, per role and total.
- (2026-12-24) Chose stdlib `ThreadingHTTPServer` web app with strict routes; `/api/config` never exposes secrets; `POST /api/run` accepts only integer 1 or 2 (not bool/string), redacts the key from error text, and the page inserts all model text with `textContent` only plus a CSP. Each ruling renders in its own panel; no totals or combined ruling anywhere.
- (2026-12-24) Chose in-memory `RunLimiter` for `MAX_RUNS_PER_DAY` (default 20, lock-protected, resets on local calendar day, invalid/negative env values fall back to 20, 0 blocks all): reserves before a run starts so failed accepted runs count, invalid requests do not; over-cap returns HTTP 429 with a message shown on the page.
- (2026-12-24) Security review: only `tribunal/llm.py` makes model HTTP calls; key is read only to authorize or redact (`llm.py`, `app.py`, `cli.py`); no verdict aggregation. Found a key value in the working-tree tracked `.env.example` (not in any commit); restored empty placeholder and added `tests/test_security.py` (empty `.env.example` + git-files key-prefix scan). Rotate that key if it was real.
- (2026-12-24) Chose CLI and compare design: `python -m tribunal.cli --version 1|2` saves under repo `runs/` by default, prints run id/total tokens/total cost, supports `TRIBUNAL_MOCK=1` and optional `--runs-dir`; `compare.py` reads only saved files, lists per-version run count and averages of tokens/cost/seconds plus each judge's verdict per run (unreadable shown, never merged), skips bad folders with warnings, friendly when empty.
- (2026-12-24) Because no paid calls were made, `COMPARISON.md` is an honest four-heading scaffold marked pending live runs; `examples/` holds only a README explaining how to copy real runs. Live runs need an environment key and user permission.
- (2026-12-24) Render blueprint (`render.yaml`): one free Python web service `tribunal`, build `pip install -r requirements.txt` (empty), start `python app.py`, `OPENROUTER_API_KEY` with `sync: false` (set by hand in dashboard), `MAX_RUNS_PER_DAY=20`. No secret in any file; deployment/live URL pending user's Render account.
- (2026-12-24) README written for a new engineer with verified mock-mode steps; `docs/turn-log.md` is drafted factually from the session and should be reviewed/personalized by the user before submission.
