# Turn log

One entry per OpenCode turn: what I asked, what the agent changed, which check I ran and what it showed.

> Note: these entries were drafted from the build session so nothing is lost; review and rewrite them in your own words before submitting, as the walkthrough asks.

## Setup
- What I asked: Prepare the repo from the course setup and paste in the official asset pack (charge sheet, four advocate profiles and three judge profiles), with explicit `Side:` lines and the seven OpenRouter model ids in `SPEC.md`.
- What the agent changed: Added `.gitignore`, `SPEC.md`, `case/charge_sheet.md` and `case/profiles.md` from the asset pack; replaced the draft workflow with the pack's four advocates then three judges. Commit `4b80587` ("Add case material and model choices from the asset pack").
- Check I ran and what it showed: Reviewed the pasted profiles and the seven distinct model ids in `SPEC.md`/`case/`; `git status` clean after the setup commit. The walkthrough attachment and asset pack `.docx` stay gitignored.

## Turn 1
- What I asked: Create the stdlib `tribunal` package with case text, participants, sides, V1/V2 model maps and `models_for(version)`, plus config tests.
- What the agent changed: Added `tribunal/__init__.py`, `tribunal/config.py` and `tests/test_config.py`; sides come from the `Side:` lines in the profiles (4 advocates, 2 per side; 3 judges), V1 puts the first model on all 7 roles, V2 maps 7 distinct models.
- Check I ran and what it showed: `python -m pytest -q` → 19 passed. Commit `4c1c6df` ("Turn 1: roles, sides and V1/V2 model maps").

## Turn 2
- What I asked: Add the single OpenRouter client with a call log and the offline `MockClient`, with tests using only the mock.
- What the agent changed: Added `tribunal/llm.py` (`OpenRouterClient.chat` posts to OpenRouter with `urllib`, `max_tokens` 400 and usage included, reads the key only from `OPENROUTER_API_KEY`, logs every call including failures with role, model, tokens, cost, latency and outcome, redacts errors; `MockClient` returns fixed structured replies and supports custom responses/failures) and `tests/test_llm.py`.
- Check I ran and what it showed: `python -m pytest -q` → 24 passed; no network or paid calls made. Commit `f98fd91` ("Turn 2: single OpenRouter client with call log and mock").

## Turn 3
- What I asked: Build the session engine for the asset pack workflow (four separate advocate calls, then three separate judge calls), saving `protocol.json` and `budget.json` without any tally or summary of verdicts.
- What the agent changed: Added `tribunal/engine.py` and `tests/test_engine.py`. Advocates get only the charge sheet, their own profile and side; judges get only their own profile, the charge sheet and all four arguments; JSON parsing keeps unparseable replies raw (judges marked `readable: false`, verdict `null`); closing is capped at 120 words; failures stop the run with no files; budget comes only from the call log.
- Check I ran and what it showed: `python -m pytest -q` → 51 passed; `git grep --untracked -niE "tally|majority" -- tribunal` printed nothing; a mock run showed 4 speeches and 3 rulings, 7 roles/7 records in the budget. Commit `928e925` ("Turn 3: session engine writes protocol and budget, no verdict count").

## Turn 4
- What I asked: Create the stdlib web app and single-page screen with the case, version choice and model table, Run button, labelled advocate arguments, separate ruling panels and run totals, with safe text rendering and error display.
- What the agent changed: Added `app.py` (`GET /`, `GET /api/config`, `POST /api/run`, binds `0.0.0.0`, reads `PORT` default 8000, mock mode via `TRIBUNAL_MOCK=1`), `web/index.html` (offline editorial page; inserts model text with `textContent`; shows each ruling separately; error box) and `tests/test_app.py`.
- Check I ran and what it showed: `python -m pytest -q` → 74 passed; a headless-browser mock run loaded the page, showed 7 roles with 1 model in V1 and 7 distinct models in V2, rendered 4 labelled arguments and 3 separate ruling panels, and the page contained no key, tally or majority wording. Commit `b2ec0b7` ("Turn 4: web app serving both versions from one page").

## Turn 5
- What I asked: Add the in-memory daily run cap from `MAX_RUNS_PER_DAY` (default 20) with HTTP 429 and a page message, then review model calls, key handling and verdict handling.
- What the agent changed: Added `RunLimiter` in `app.py` (lock-protected, local calendar day, reserves before a run, invalid requests do not consume, failed accepted runs do), `tests/test_cap.py`, `tests/test_security.py`, `docs/security-review.md`, and cleared `MAX_RUNS_PER_DAY` in test helpers. Restored `.env.example` to its empty key placeholder after the review found a key value pasted into the working-tree copy (it was never in a commit).
- Check I ran and what it showed: `python -m pytest -q` → 85 passed. In a mock browser run with cap 1, the first run worked and the second showed "Daily run limit reached (1 per day)...". Review found: the only model HTTP call is `OpenRouterClient.chat` in `tribunal/llm.py`; the key is read only to authorize or redact and appears in no log, file, response or page; no verdicts are counted or merged. A scan of tracked/untracked non-ignored files found no key prefix. Commit `646a80b` ("Turn 5: daily run cap and security review").

## Turn 6
- What I asked: Add `tribunal/cli.py` and `compare.py`, then make four live runs (two per version) and write `COMPARISON.md` from the comparison output.
- What the agent changed: Added `tribunal/cli.py` (`python -m tribunal.cli --version 1|2` runs a session, saves under `runs/` and prints run id, total tokens and cost; mock via `TRIBUNAL_MOCK=1`), `compare.py` (reads `runs/*/protocol.json` and `budget.json`; reports per-version run count, average tokens/cost/seconds, and each judge's verdict per run; never combines rulings), `tests/test_cli.py`, `tests/test_compare.py`, an honest pending scaffold for `COMPARISON.md`, `examples/README.md`, and a line in the security review about CLI redaction.
- Check I ran and what it showed: `python -m pytest -q` → 102 passed offline with `MockClient`; a mock CLI/compare check printed run ids with 1400 tokens and `$0.000840`, and compare listed each ruling by run. **Live runs were not made in this turn** (no paid calls without permission/key): `examples/` had no live copies and `COMPARISON.md` was marked pending live figures. Commit `90d9da1` ("Turn 6: CLI and comparison script (live runs pending)"). Live runs were completed in the follow-up after Turn 8.

## Turn 7
- What I asked: Prepare Render deployment config with an empty `requirements.txt` and `render.yaml` for one free web service, keeping the key out of the repo.
- What the agent changed: Added empty `requirements.txt`, `render.yaml` (free Python web service `tribunal`, build `pip install -r requirements.txt`, start `python app.py`, `OPENROUTER_API_KEY` with `sync: false`, `MAX_RUNS_PER_DAY=20`) and `tests/test_render_config.py`.
- Check I ran and what it showed: `python -m pytest -q` → 105 passed; `requirements.txt` is 0 bytes; no key prefix in the repo. **Deployment not done**: Render sign-in, environment variable entry and the live URL remain for the account holder. Commit `7e30143` ("Turn 7: Render deployment config").

## Turn 8
- What I asked: Write `README.md` for a new engineer, update `AGENTS.md` with decisions, and bring `docs/turn-log.md` up to date.
- What the agent changed: Added `README.md` (what the app is, both versions, local mock/live steps, env vars, CLI/compare, tests, saved file schemas, Render deployment, current pending items, live address marked pending); rewrote `AGENTS.md` with the current state and dated decisions; filled this turn log. No code changed.
- Check I ran and what it showed: `python -m pytest -q` → 105 passed; the README's mock-mode steps were followed (server up, page and config loaded, a mock run ran, CLI and compare output matched); git key-prefix grep printed nothing. Turn 8 commit was pushed to `origin/main`. **Still pending after this turn:** live runs, real `examples/`, real `COMPARISON.md` figures, Render deployment/live URL, and personal review of this log. The live runs were completed in the follow-up below.

## Follow-up (after Turn 8): live verification with the shared key
- What I asked: Test it live; the key had been shared.
- What the agent changed: Fixed issues exposed by the first live calls: `OpenRouterClient.chat` now requests minimal reasoning for `openai/gpt-5*` and disables reasoning for `deepseek/*` and `qwen/*` so the 400-token cap leaves room for visible JSON, and includes `finish_reason` in no-content errors; prompts in `tribunal/engine.py` were tightened with word limits; `parse_advocate` accepts `argument` as either a string or a list of points (joined numbered). Added/updated tests in `tests/test_llm.py` and `tests/test_engine.py` (108 total). Ran four live sessions (two per version) with the key held in memory only, copied the four run folders (`20261224T110227Z-v1-cab4c4`, `20261224T110243Z-v1-e02a14`, `20261224T110257Z-v2-d017b3`, `20261224T110310Z-v2-221d24`) into `examples/`, wrote `COMPARISON.md` from the real `compare.py` output, and restored `.env.example` to the empty placeholder.
- Check I ran and what it showed: `python -m pytest -q` → 108 passed; `python compare.py` reported V1 average 17164.0 tokens / $0.000951 / 15.125 s and V2 average 16462.0 tokens / $0.002218 / 13.899 s; every speech parsed and every ruling was readable in all four live runs; the repo key-prefix scan printed nothing and `.env.example` has an empty key line. Committed as `dee657d` and pushed to `origin/main`.

## Follow-up (after live verification): Render deployment
- What I asked: Deploy on Render using the shared Render API key; do not save the secret in `.env.example` or anywhere in the repo.
- What the agent changed: Created the free Python web service `tribunal` from `https://github.com/ajayc-iima/tribunal` (`main`) through the Render API with build `pip install -r requirements.txt`, start `python app.py`, region Singapore, health check `/` and env var `MAX_RUNS_PER_DAY=20`. The Render API key was used only in memory and never written to any repo file. Updated `README.md` with the live URL and status, `AGENTS.md`, and this security review. No application code changed.
- Check I ran and what it showed: Render deploy status `live`; `GET /` returned HTTP 200 with the page title, `GET /api/config` returned HTTP 200, and `GET /api/nope` returned HTTP 404 over HTTPS at https://tribunal-fxir.onrender.com; the Render env key list is currently `['MAX_RUNS_PER_DAY']` only; the Render key-prefix and OpenRouter key-prefix scans of the repo printed nothing; `python -m pytest -q` → 108 passed. **Still pending:** add `OPENROUTER_API_KEY` in the Render service's Environment tab and run Version 1 and Version 2 once on the live URL, review/personalize this log, and rotate the shared Render API key if considered exposed.

## Follow-up (2026-12-24): Render env key set, full recheck and HTTP error hardening
- What I asked: Recheck everything after the OpenRouter key was added in the Render dashboard, confirm the live link, and push the code.
- What the agent changed: Confirmed via the Render API that the service environment now has `OPENROUTER_API_KEY` (non-empty; value never displayed) and `MAX_RUNS_PER_DAY=20`, and that the env-update deploy `dep-dcmguemq1p3s73d969og` was `live` at that check. Updated `README.md`, `AGENTS.md`, `docs/security-review.md` and this log for the verified env key. Hardened `app.py`: added `_discard_body()` and called it before `POST` 404 responses and oversized-body 413 responses so a client on Windows receives the JSON error instead of an intermittent `ConnectionAbortedError`.
- Check I ran and what it showed: `python -m pytest -q` initially hit one intermittent Windows socket abort in `test_unknown_routes_return_404` (107 passed, 1 failed); after the drain fix the full suite passed twice (108 passed each run) and the 404 test passed 20/20 repeats. `python compare.py --runs-dir examples` printed the expected V1/V2 averages and each judge's ruling separately. Live HTTPS checks at https://tribunal-fxir.onrender.com: `GET /` → 200 with the page title, CSP header and no OpenRouter key prefix; `GET /api/config` → 200 with `models` for versions 1 and 2 and no key prefix; `GET /api/nope` → 404 JSON. Repo scans for the Render key prefix and the OpenRouter key prefix (working tree and git history) printed nothing. No paid calls were made during this recheck; live Version 1/Version 2 runs on the deployed URL and personal review of this log remain for the user.
