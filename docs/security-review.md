# Security review (Turn 5)

Scope: where a model is called, where the OpenRouter key could reach a log, file, response or page, and whether verdicts are counted or summarised anywhere. Reviewed files: `tribunal/`, `app.py`, `web/index.html`, `.env.example`, `.gitignore`, `tests/`.

## Model calls
- The only model HTTP call in the project is `OpenRouterClient.chat` in `tribunal/llm.py` (`urllib.request.urlopen` to `https://openrouter.ai/api/v1/chat/completions`).
- That single call adds reasoning controls so the 400-token reply cap leaves room for visible JSON: `openai/gpt-5*` uses minimal reasoning, and `deepseek/*` / `qwen/*` disable reasoning. No model is called anywhere else.
- `app.py` chooses a client through the factory (`MockClient` when `TRIBUNAL_MOCK=1`, otherwise `OpenRouterClient`) and passes it to `tribunal.engine.run_session`; it never calls a model itself.
- `tests/` only calls the local test server through `urllib` and uses `MockClient`; no test calls a model.
- Model ids live only in `tribunal/config.py` (tests reference config values).

## Key handling
- `OPENROUTER_API_KEY` is read from the process environment only: in `tribunal/llm.py` to authorize a call, and in `app.py` `_safe_error` and `tribunal/cli.py` `_safe_error` only to redact it from error text. The key is not read from a file and there is no `.env` loader.
- `compare.py` reads only saved `protocol.json` and `budget.json` files; it never calls a model.
- The key is never written to the call log, `protocol.json`, `budget.json`, request bodies, page config, responses, or console output. Call-log records hold only role, model, token counts, cost, latency and outcome (the exception class name for failures).
- Errors are redacted twice before leaving the server: `tribunal/llm.py` `_redact` on upstream error detail, and `app.py` `_safe_error` before any error is returned as JSON.
- `.env.example` holds an empty key placeholder and `MAX_RUNS_PER_DAY=20`; `.env` is ignored by git.
- **Finding during this review:** a live-looking key value was present in the working-tree copy of the tracked `.env.example` file during Turn 5. It was not in any commit (`HEAD` and `origin/main` both had an empty placeholder). The file was restored to the empty placeholder, a scan of all tracked and untracked non-ignored files found no key-prefix occurrence, and `tests/test_security.py` now fails if `.env.example` has a value or any repo file contains the OpenRouter key prefix. If that value was a real key, it should be rotated or revoked.
- **Live-testing follow-up (2026-12-24):** the key was again pasted into the working-tree `.env.example` for the live test. It was loaded into process memory to run four live sessions, never written to the call log, protocol/budget files, `examples/`, or console output, and `.env.example` was restored to the empty placeholder before committing. The repo key-prefix scan is clean and the key never entered git history. If the key is considered exposed, rotate or revoke it.
- Deployment config (Turn 7) keeps the key out of the repo: `render.yaml` uses `sync: false` for `OPENROUTER_API_KEY`; the key is set only in the Render dashboard.
- **Render deployment follow-up (2026-12-24):** a Render API key was shared in chat to create the live service. It was used only in memory via `api.render.com` and was never written to a repo file, log, run or commit; the repo key-prefix scan is clean. Rotate it if considered exposed. The Render service is live at https://tribunal-fxir.onrender.com; on a later recheck its environment held `OPENROUTER_API_KEY` (verified present without displaying the value) and `MAX_RUNS_PER_DAY=20`, and the env-update deploy `dep-dcmguemq1p3s73d969og` was `live`. The OpenRouter key remains only in Render's environment and is not exposed by `/` or `/api/config`.

## Verdict handling
- `tribunal/engine.py` stores 4 speeches and 3 rulings separately; there is no place that adds, counts, averages or merges verdicts.
- `web/index.html` renders each ruling in its own panel; no verdict totals, majority or combined answer appear on the page or in `/api/config`.
- `MockClient` alternates mock verdict strings only to generate sample model replies; it is not application logic and no tally of them is computed.
- Tests assert that protocol/budget JSON and the page contain none of the prohibited combining terms. `tribunal/` itself has no such terms.
- `compare.py` lists runs and shows each judge's verdict per run; it computes only per-version run count and averages of total tokens, cost and seconds, never a combined verdict. A ruling marked unreadable is shown as unreadable.

## Other request-surface checks
- `POST /api/run` accepts only a JSON object with an integer `version` of 1 or 2 (booleans, strings and other values get HTTP 400); malformed/oversized bodies are rejected (400/413); unknown paths get 404. Small POST bodies are drained before 404/413 responses (`_discard_body`, capped at 64 KiB) so clients receive the JSON error instead of a connection reset.
- `/api/run` runs are capped per local calendar day by `RunLimiter` in `app.py` (`MAX_RUNS_PER_DAY`, default 20, in-memory, lock-protected); over the cap returns HTTP 429 with a clear message that the page shows. Invalid requests do not consume the cap; accepted attempts do, including ones that fail later.
- `web/index.html` inserts all model-supplied text with `textContent` / DOM nodes only (`innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` are absent), and responses carry a Content-Security-Policy, `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`.

## Changes made from this review
- Added the daily run cap and its tests.
- Restored `.env.example` to an empty key placeholder.
- Added `tests/test_security.py` guarding `.env.example` and scanning repo files for the key prefix.
- No other findings required code changes.
