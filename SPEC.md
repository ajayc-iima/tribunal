# The Tribunal: specification (draft for Ajay to check and own)

Status: draft prepared with Claude from the course site (My program, Projects, study modules 7, 8, 9, 15) and Mikael Gorsky's mail of Dec 23. The asset pack itself (charge sheet, 4 advocate profiles, 3 judge profiles) could not be read from here; every place that needs it is marked ASSET PACK.

## Purpose
The Tribunal lets a user weigh a hard judgment: whether Jon Snow was justified in killing Daenerys Targaryen (case TRB-JS-001). Language-model agents argue and rule through a fixed workflow. The final judgment stays with the user.

## User model
A reader who wants to think the question through, not be handed an answer. They will read full speeches and full rulings. So the main screen shows every speech with its side, then each judge's ruling and reasons separately.

## Participants (7)
- 4 advocates, 2 arguing "justified" and 2 "not justified". Profiles: ASSET PACK (one is Hegel).
- 3 judges, each ruling independently without seeing the others. Profiles: ASSET PACK.
- Each speech record carries its side as a field. Never infer the side from the advocate's name.

## Two versions (both in one repository and one deployed app)
- Version 1: the same LLM plays all 7 participants.
- Version 2: 7 different LLMs, one per participant.
- Everything else (case, workflow, prompts, outputs, screens) is identical. The user picks the version before a run.

## Workflow
ASSET PACK: the rounds, speaking order and word limits. The reference code uses a placeholder of 3 rounds (opening, rebuttal, closing) of 4 speeches, then 3 independent rulings: 15 model calls per run.

## Outputs of every run
1. Protocol: case, version, models per role, every speech (round, speaker, side, model, text), every ruling (judge, model, verdict, reasons).
2. Budget: tokens per agent and total cost of the run.
Both are saved per run (runs/<run_id>/protocol.json and budget.json).

## Fixed rules
- No summary, no majority and no count of verdicts anywhere in the protocol or on screen.
- Every model call goes through one client, which writes the call log: model, agent role, prompt tokens, completion tokens, cost, latency, outcome. Costs are read from the call log; no second store.
- A judge's reply that cannot be read as a verdict is shown as unreadable, never guessed.
- A failed call is logged and stops the run visibly (failure plan: stop and report). Retry is a later option.
- The OpenRouter key lives only in the environment variable OPENROUTER_API_KEY. It is never committed, logged or sent to the browser.
- The deployed app limits runs (for example a daily cap) so strangers cannot drain the $5 key.

## Analytics screen (if required by the asset pack)
Reads only from saved budgets and call logs. Latency is shown as a distribution, not a mean per hour.

## Acceptance checks
- V1: all 7 roles report one model. V2: 7 distinct models.
- Same speakers and order in both versions.
- 3 rulings shown separately, no count.
- Each run writes protocol and budget; budget lists 7 roles and a total.
- Key never appears in the repo, logs or page source.
