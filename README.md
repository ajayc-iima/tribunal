# The Tribunal — case TRB-JS-001

A small web app where four advocate agents argue, three judge agents rule independently, and the reader makes the final judgment on one hard question:

> Was Jon Snow justified in killing Daenerys Targaryen?

The agents are language models reached through OpenRouter. The case text and profiles come from the course asset pack. Nothing in the app decides for the reader: every advocate argues its assigned side and every judge's ruling is shown on its own terms. The final judgment stays with the user.

## The two versions

One app, one page, one deployment, with two ways to assign models:

- **Version 1:** one model plays all seven roles. It uses the first model on the Version 2 list (`openai/gpt-5-nano`).
- **Version 2:** seven different models, one per role.

Model ids live only in `tribunal/config.py`. The current Version 2 map is:

| Role | Version 2 model |
| --- | --- |
| Jon Snow (advocate, justified) | `openai/gpt-5-nano` |
| Tyrion Lannister (advocate, justified) | `google/gemini-2.5-flash-lite` |
| Daenerys Targaryen (advocate, not justified) | `meta-llama/llama-3.3-70b-instruct` |
| Grey Worm (advocate, not justified) | `deepseek/deepseek-v4.1-flash-1214` |
| Judge A — Duty and Right | `qwen/qwen3.7-flash` |
| Judge B — Harm and Liberty | `mistralai/mistral-small-24b-instruct-2501` |
| Judge C — Power and Responsibility | `amazon/nova-lite-v1` |

Both versions use the same speakers in the same order and differ only in model assignment.

## What one run does

One run makes **7 model calls**:

1. **Four advocates, called one at a time**, in this order: Jon Snow, Tyrion Lannister, Daenerys Targaryen, Grey Worm. Each gets the same full charge sheet and only its own profile. Advocates do not see one another's arguments. Each is asked for a JSON brief with `position`, `argument` (three fact-backed points), `strongest_point_against`, `doubt` and `closing` (capped at 120 words). Each stored speech carries its `side` (`for` or `against`).
2. **Three judges, called one at a time**, in this order: Judge A, Judge B, Judge C. Each gets only its own profile, the charge sheet and all four advocate arguments. No judge sees another judge's ruling. Each is asked for JSON with `verdict` (`justified` or `not_justified`), `main_principle`, `reasons` (at least two fact-backed), `strongest_objection` and `doubt`.

Rules enforced by the code:

- Verdicts are never counted, merged, or turned into a single answer. Rulings are stored and displayed one by one.
- If a judge's reply cannot be read as valid JSON containing a valid verdict and non-empty reasons, the raw reply is kept and the ruling is marked `readable: false` with its verdict and other parsed fields left `null`. A verdict is never guessed.
- Every model call goes through the single OpenRouter client in `tribunal/llm.py`, which records role, model, prompt tokens, completion tokens, cost, latency in seconds and outcome (`ok` or the failure type) in a call log. Costs are derived only from that call log.
- The client caps `max_tokens` at 400. Because some models otherwise spend that cap on hidden reasoning and return no visible text, `openai/gpt-5*` calls request minimal reasoning and `deepseek/*` / `qwen/*` calls disable reasoning. Prompts set short word limits, and an advocate `argument` may be returned as a JSON string or a list of points (joined as a numbered string).
- A failed model call is logged, the run stops visibly, and no completed run files are written.
- The OpenRouter key is read only from `OPENROUTER_API_KEY` in the environment. It is never written to a file, log, page, response or commit.

## Run locally

Requirements: Python 3.11 or newer (developed on 3.12) and `pytest` for the tests. The app itself uses only the Python standard library; `requirements.txt` is intentionally empty.

### Mock mode (free, offline)

Mock mode replaces OpenRouter with `MockClient` and makes no network calls. In PowerShell:

```powershell
$env:TRIBUNAL_MOCK = "1"
python app.py
```

Or in bash:

```bash
TRIBUNAL_MOCK=1 python app.py
```

Open <http://localhost:8000>. Pick Version 1 or Version 2 and press **Run Tribunal**. Each run saves `runs/<run_id>/protocol.json` and `runs/<run_id>/budget.json`; mock mode is meant for checking the page and files, not for real rulings.

Stop the server with Ctrl+C. In PowerShell clear the setting with `Remove-Item Env:TRIBUNAL_MOCK`; in bash it is only set for that command.

### Live mode (spends money)

Set the key only in your app terminal, never in a file in this repo:

```powershell
$env:OPENROUTER_API_KEY = "your-key-here"
python app.py
```

```bash
export OPENROUTER_API_KEY="your-key-here"
python app.py
```

Open <http://localhost:8000>. A live run makes seven model calls and can take a minute or two. `.env.example` shows the variable names with an empty key placeholder; the app does not automatically load `.env` files. The live runs made on 2026-12-24 took about 14–16 seconds each and are saved in `examples/`; see [COMPARISON.md](COMPARISON.md) for the figures.

### Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | unset | Required for live model calls. Secret; never commit or log it. |
| `TRIBUNAL_MOCK` | unset | Set to `1` to use the offline `MockClient` in the web app and CLI. |
| `MAX_RUNS_PER_DAY` | `20` | Daily cap for `POST /api/run`, counted in memory per local calendar day. Invalid or negative values fall back to 20; `0` blocks all runs. |
| `PORT` | `8000` | Port for `app.py`; it listens on `0.0.0.0`. |

The daily cap reserves a slot for every accepted run request before calling a model, so a failed attempt still uses a slot. Invalid requests do not. Once the cap is reached, `POST /api/run` returns HTTP 429 and the page shows the message. The count is in memory per server process: it resets on a new local day or when the server restarts.

## Command line and saved-run comparison

Run one session from the terminal:

```bash
python -m tribunal.cli --version 1
python -m tribunal.cli --version 2
```

The CLI saves the run under `runs/` and prints the run id, total tokens and total cost. It uses the live client by default; add `TRIBUNAL_MOCK=1` in the environment (PowerShell: `$env:TRIBUNAL_MOCK = "1"`) to try it offline. `--runs-dir <dir>` is optional.

To report on saved runs:

```bash
python compare.py
```

`compare.py` reads every `runs/*/protocol.json` and `runs/*/budget.json` and prints, for each version: the number of saved runs, average total tokens, average cost, average seconds, and every judge's verdict for each run. It never calls a model and never combines rulings. `--runs-dir <dir>` is optional. If no runs have been saved yet it prints a friendly message and exits normally; incomplete or unreadable run folders are skipped with a warning.

## Tests

The suite is offline and uses only `MockClient` and local test servers; it never makes a paid call:

```bash
python -m pytest -q
```

Current status: **108 passed**. The tests cover configuration and the model maps, the single client, call log and reasoning controls, the engine's workflow for both versions, unreadable judge replies and list-form arguments, the HTTP API and page checks, the daily cap, CLI, `compare.py`, the Render config, and security regressions (`tests/test_security.py`).

Before every push, check that the OpenRouter key prefix appears nowhere in the repo (the check should print nothing). `tests/test_security.py` also scans tracked and untracked non-ignored files for the prefix and verifies that `.env.example` keeps an empty key placeholder.

> **Key hygiene note:** a key value was pasted into the working-tree copy of `.env.example` during the Turn 5 security review and again during live testing on 2026-12-24. Both times it was removed and the file restored to the empty placeholder before any commit; it never entered git history, the call log, saved runs, or the page. If that value was a real key or is considered exposed, rotate or revoke it with OpenRouter and keep the new key only in your terminal environment or the Render dashboard. A Render API key shared for deployment was likewise used only in memory and never saved in the repo; rotate it if considered exposed. Details are in [docs/security-review.md](docs/security-review.md).

## Saved files

Each completed run creates `runs/<run_id>/` (ignored by git):

### `protocol.json`

- `run_id`, `case_id` (`TRB-JS-001`), `case` (full charge sheet), `version` (1 or 2)
- `models`: role id → model id for all seven roles
- `speeches`: four records in speaking order, each with `round` (`argument`), `round_title` (`Argument`), `speaker`, `title`, `side` (`for` or `against`), `model`, `text`, `parsed` (boolean), and the parsed fields `position`, `argument`, `strongest_point_against`, `doubt`, `closing` (or `null` when not parsed). For a parsed speech, `text` is the labelled rendering of those parts; for an unparsed reply, the raw reply is kept as `text` and `parsed` is `false`. The closing is capped at 120 words.
- `rulings`: three records in judge order, each with `judge`, `title`, `model`, `readable` (boolean), and `verdict` (`justified` or `not_justified`), `main_principle`, `reasons`, `strongest_objection`, `doubt`. For an unreadable reply, those five fields are `null`, `readable` is `false`, and `raw_text` keeps the reply. A minimal judge JSON with only `verdict` and `reasons` is accepted; missing optional parts stay `null`.
- `seconds`: wall-clock duration of the run; `created_at`: UTC ISO timestamp.

### `budget.json`

- `run_id`, `version`
- `roles`: one entry per role, each with `model`, `prompt_tokens`, `completion_tokens`, `total_tokens` and `cost` — derived only from the call log
- `total_tokens` and `total_cost` for the run
- `records`: the call-log entries from this run (`role`, `model`, `prompt_tokens`, `completion_tokens`, `cost`, `latency_seconds`, `outcome`)

Four real runs are committed under `examples/`; see [examples/README.md](examples/README.md) for the run ids.

## Web routes

- `GET /` serves `web/index.html` (inline CSS/JS, no external assets; model text is inserted with `textContent` only, never HTML).
- `GET /api/config` returns the case, participants (advocates with sides, judges), workflow, both model maps, and whether mock mode is on. It never includes the key.
- `POST /api/run` accepts `{"version": 1}` or `{"version": 2}` (strictly an integer; anything else gets HTTP 400), runs one session, and returns `run_id`, `protocol` and `budget`. A failed run returns HTTP 502 with a redacted message; reaching the daily cap returns HTTP 429.

Errors shown on the page come from the JSON `error` field and never contain the API key.

## Deployment on Render

The app is deployed on Render as one free Python web service:

- **Live address:** <https://tribunal-fxir.onrender.com> (deployed 2026-12-24, free plan, Singapore)
- `name: tribunal`, `runtime: python`, `plan: free`
- `buildCommand: pip install -r requirements.txt`
- `startCommand: python app.py` (the server honors `PORT` and binds `0.0.0.0`)
- `OPENROUTER_API_KEY` with `sync: false` — enter its value by hand in the Render dashboard's Environment tab; it is never stored in this repo
- `MAX_RUNS_PER_DAY` set to `20`

`render.yaml` remains the source of truth for recreating the service, and the deployed service was created from this repo's `main` branch through the Render API. Its deploy is live, both `/` and `/api/config` respond over HTTPS, and `OPENROUTER_API_KEY` is set in the Render service's **Environment** tab (verified present without displaying the value), along with `MAX_RUNS_PER_DAY=20`. Render's free plan may sleep when idle, so the first visit can take about a minute. The agent did not make paid live runs on the deployed URL; press **Run Tribunal** on the page to run a version.

## What is complete and what is pending

Complete and verified:

- All application code, both versions, the offline mock client, the web page, the CLI and `compare.py`
- 108 offline tests passing (`python -m pytest -q`)
- Four live runs made on 2026-12-24 with a real OpenRouter key (two per version), all speeches parsed and all rulings readable; their `protocol.json` and `budget.json` files are committed under `examples/`
- [COMPARISON.md](COMPARISON.md) written from the real `python compare.py` figures for those runs
- Render configuration and test coverage for it
- Deployed on Render and live at <https://tribunal-fxir.onrender.com>; page and `/api/config` verified over HTTPS; `OPENROUTER_API_KEY` is present in the Render environment (value not displayed)
- HTTP error paths drain small request bodies before 404/413 responses (see `app.py` `_discard_body`), avoiding connection resets on Windows clients
- This README, `AGENTS.md`, `SPEC.md`, `docs/security-review.md` and `docs/turn-log.md`

Still pending user action:

- Running Version 1 and Version 2 once on the live URL to confirm end-to-end live runs with the Render key (the agent did not make paid calls on the deployed service)
- Reviewing and personalizing [docs/turn-log.md](docs/turn-log.md)

The build and deployment commits are pushed to `origin/main`.

## More documents

- [COMPARISON.md](COMPARISON.md) — Version 1 vs Version 2 figures and separate rulings from the live runs
- [examples/README.md](examples/README.md) — index of the four saved live runs
- [docs/turn-log.md](docs/turn-log.md) — turn-by-turn build log including the live verification follow-up (personalize before submitting)
- [docs/security-review.md](docs/security-review.md) — Turn 5 review of model calls, key handling and verdict handling, updated for the CLI and live testing
- [SPEC.md](SPEC.md) — full specification of participants, workflow, outputs and rules
- [AGENTS.md](AGENTS.md) — context file and decisions log for future coding sessions
