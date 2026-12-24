# The Tribunal: specification

Status: implemented from the course asset pack ("The Tribunal: the Jon Snow case asset pack", version 1.0). The charge sheet, the four advocate profiles, and the three judge profiles in `case/` are taken from that pack. The pack's workflow (four separate advocate briefs, then three separate rulings) supersedes the draft's earlier placeholder of three debate rounds and 15 calls.

## Purpose
The Tribunal lets a user weigh a hard judgment: whether Jon Snow was justified in killing Daenerys Targaryen (case TRB-JS-001). Language-model agents argue and rule through a fixed workflow. The final judgment stays with the user.

## User model
A reader who wants to think the question through, not be handed an answer. They will read full arguments and full rulings. So the main screen shows every advocate's argument with its side, then each judge's ruling and reasons separately.

## Participants (7)
- 4 advocates, 2 arguing "justified" and 2 "not justified", in the asset pack's order:
  - `jon-snow` — Jon Snow (justified / `for`), defense, speaks for himself
  - `tyrion-lannister` — Tyrion Lannister (justified / `for`), defense, speaks for Jon
  - `daenerys-targaryen` — Daenerys Targaryen (not justified / `against`), prosecution, speaks for herself
  - `grey-worm` — Grey Worm (not justified / `against`), prosecution, speaks for Daenerys
- 3 judges, each ruling independently without seeing the others:
  - `judge-a` — Judge A — Duty and Right (profile based on Kant)
  - `judge-b` — Judge B — Harm and Liberty (profile based on Mill)
  - `judge-c` — Judge C — Power and Responsibility (profile based on Arendt)
- Each profile lives under its own heading in `case/profiles.md`, with an explicit `ID:` line and an explicit `Side: justified` or `Side: not justified` line for advocates. Config maps `justified` to `side: "for"` and `not justified` to `side: "against"`; it never infers a side from a name. The judges do not pretend to be Kant, Mill, or Arendt and make no claim to know what those thinkers would have decided.

## Two versions (both in one repository and one deployed app)
- Version 1: the same LLM plays all 7 participants. It uses the first model listed below.
- Version 2: 7 different LLMs, one per participant, in the order below.

The seven OpenRouter model ids below were chosen in December 2026 from different companies and low-cost tiers. The runtime ids live only in `tribunal/config.py`; this list is the course record and must stay in sync with that file.

| Role | Version 2 model |
| --- | --- |
| Jon Snow | `openai/gpt-5-nano` |
| Tyrion Lannister | `google/gemini-2.5-flash-lite` |
| Daenerys Targaryen | `meta-llama/llama-3.3-70b-instruct` |
| Grey Worm | `deepseek/deepseek-v4.1-flash-1214` |
| Judge A — Duty and Right | `qwen/qwen3.7-flash` |
| Judge B — Harm and Liberty | `mistralai/mistral-small-24b-instruct-2501` |
| Judge C — Power and Responsibility | `amazon/nova-lite-v1` |

Everything else (case, workflow, prompts, outputs, screens) is identical. The user picks the version before a run. `models_for(version)` returns a fresh role-to-model map for version 1 or 2 and raises `ConfigError` if version 2 does not have 7 distinct models or any role is missing.

## Workflow
One run makes 7 model calls: 4 advocates, each called separately, followed by 3 judges, each called separately.

### Advocates
Each advocate receives the same full charge sheet and only its own profile. Advocates do not see one another's arguments. Each argues only its own assigned side. The four calls happen in this order: Jon Snow, Tyrion Lannister, Daenerys Targaryen, Grey Worm.

Each advocate must produce the five parts required by the asset pack: Position, Argument, Strongest point against you, Doubt, and Closing. Closing is capped at 120 words. For reliable parsing, the prompt asks for one JSON object with exactly these keys:

```json
{
  "position": "one sentence saying whether the killing was justified and why",
  "argument": "three points, each backed by facts from the charge sheet",
  "strongest_point_against": "state the strongest point against the side fairly, then answer it",
  "doubt": "one unclear fact or what-if that could change the outcome",
  "closing": "120 words or fewer arguing the side and leaving the verdict to the judges"
}
```

The parsed parts are stored and rendered as the advocate's `text`; if the reply is not readable JSON in that shape, the raw reply is kept as `text` with `parsed: false`. Every speech record carries `round` (`"argument"`), `round_title`, `speaker` (id), `title`, `side` (`for` or `against`), `model`, `text`, `parsed`, and the five parsed fields (or `null`). Closing is cut at 120 words if a reply exceeds the limit.

### Judges
After the four advocate arguments, the 3 judges rule one at a time in this order: Judge A, Judge B, Judge C. Each judge receives only its own profile, the charge sheet, and all four advocate arguments. No judge sees another judge's reasons or verdict. Each must rule on the asset pack's required parts: Verdict (JUSTIFIED or NOT JUSTIFIED and nothing else), Main principle, Reasons (at least two, each based on facts), Strongest objection, and Doubt. The prompt asks for one JSON object with these keys:

```json
{
  "verdict": "justified or not_justified",
  "main_principle": "the principle from the judge's profile that matters most",
  "reasons": "at least two numbered reasons, each based on facts",
  "strongest_objection": "state the strongest objection, then answer it",
  "doubt": "the assumption that would most likely flip the verdict if it were wrong"
}
```

`verdict` must be exactly `"justified"` or `"not_justified"`. A reply that cannot be read as valid JSON with a valid verdict and non-empty reasons is kept as raw text and marked `readable: false`; its `verdict`, `reasons`, `main_principle`, `strongest_objection`, and `doubt` stay `null`. A verdict is never guessed. The parser also accepts the walkthrough's minimal shape `{"verdict": ..., "reasons": "..."}` and fills the other parts with `null`; it never infers a missing principle, objection, or doubt.

## Outputs of every completed run
1. Protocol (`runs/<run_id>/protocol.json`): `run_id`, `case_id`, `case` (full charge sheet), `version`, `models` (model for each of the 7 roles), all 4 `speeches`, all 3 `rulings`, `seconds` taken, and `created_at`.
2. Budget (`runs/<run_id>/budget.json`): `records` (every call-log record from this run), `roles` (prompt tokens, completion tokens, total tokens, and cost per role), `total_tokens`, and `total_cost`.

Both are saved per run. Costs are summed only from the client's call log.

## Fixed rules
- The verdicts stay apart and are never merged into one answer. No summary, no majority and no count of verdicts anywhere in the protocol, budget, CLI output, comparison report, or on screen. Rulings are listed one by one.
- Every model call goes through the single `OpenRouterClient` in `tribunal/llm.py`, which writes the call log: role, model, prompt tokens, completion tokens, cost, latency in seconds, and outcome (`ok` or the error type). A failed call is logged and then raised; the run stops visibly. Costs are read from the call log; no second store exists.
- A judge's reply that cannot be read as a verdict is shown as unreadable, never guessed.
- The OpenRouter key lives only in the environment variable `OPENROUTER_API_KEY`. It is never committed, logged, printed, or sent to the browser.
- The deployed app limits runs: `MAX_RUNS_PER_DAY` (default 20) is counted per calendar day in memory; once reached, `POST /api/run` returns HTTP 429 with a clear message that the page shows.
- Evidence rules come from the charge sheet: use only the agreed facts and what happens in the HBO TV series; label predictions as predictions; no novels, interviews, fan theories, or modern criminal law.

## Web app
- `GET /` serves `web/index.html`.
- `GET /api/config` returns the case text, participants, workflow, and both model maps; never the key.
- `POST /api/run` accepts `{"version": 1}` or `{"version": 2}`, runs one session, and returns `run_id`, `protocol`, and `budget`. Any other version returns HTTP 400. With `TRIBUNAL_MOCK=1` it uses `MockClient`. A failed model run returns HTTP 502 with a safe message. Too many runs in the day returns HTTP 429.
- The page shows the case, the version choice with the model for each role, a Run button with a note that a run takes a minute or two, every advocate's argument labelled with the speaker and side, each ruling in its own panel with its principle, reasons, objection, and doubt, and the run's total tokens, cost, and seconds. Model text is placed with `textContent`, never HTML.
- The server listens on `0.0.0.0` and reads `PORT` from the environment (default 8000).

## CLI and comparison
- `python -m tribunal.cli --version 1` (or `2`) runs one live session, saves it under `runs/`, and prints the run id, total tokens, and total cost.
- `python compare.py` reads every `runs/*/protocol.json` and `runs/*/budget.json` and reports, for each version: number of runs, average total tokens, average cost, average seconds, and each judge's verdict in each run. It never combines rulings into one answer.

## Analytics screen
Not built: the walkthrough does not require it. If added later, it must read only saved budgets and call logs, and show latency as a distribution rather than a mean per hour.

## Acceptance checks
- V1: all 7 roles report one model. V2: 7 distinct models.
- Same speakers and order in both versions.
- 3 rulings shown separately, no count or merged answer.
- Each completed run writes protocol and budget; budget lists 7 roles and a total.
- Key never appears in the repo, logs, or page source.
- All offline tests pass: `python -m pytest -q`.
