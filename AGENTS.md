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
Run `python -m pytest -q` (offline, uses the mock client). Run `TRIBUNAL_MOCK=1 python app.py` and open the page. Do not make paid calls unless asked.

## Conventions
Python 3.11+, standard library first. Small functions. Report gaps instead of guessing.

## Decisions log
- (date) Chose ... because ...
