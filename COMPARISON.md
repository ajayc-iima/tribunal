# Version 1 vs Version 2: comparison

Figures below are from `python compare.py` on the four live runs saved on 2026-12-24: two Version 1 runs and two Version 2 runs. The saved protocols and budgets are in `examples/`. Costs are the OpenRouter usage recorded in each run's call log. Two runs per version is a small sample; treat the averages as indicative, not stable estimates.

## Cost per run (V1 vs V2)

| Version | Runs | Average total tokens | Average cost per run | Individual run costs |
| --- | --- | --- | --- | --- |
| Version 1 | 2 | 17164.0 | $0.000951 | `20261224T110227Z-v1-cab4c4`: $0.001013; `20261224T110243Z-v1-e02a14`: $0.000890 |
| Version 2 | 2 | 16462.0 | $0.002218 | `20261224T110257Z-v2-d017b3`: $0.002273; `20261224T110310Z-v2-221d24`: $0.002163 |

Version 2 cost about 2.3 times as much per run as Version 1, even though its average token total was slightly lower. The difference is price per token, not reply length. In Version 2, Daenerys Targaryen's `meta-llama/llama-3.3-70b-instruct` calls were the largest single cost in each run ($0.001165 in `d017b3` and $0.001367 in `221d24`), while Version 1 used the inexpensive `openai/gpt-5-nano` for every role.

## Time per run

| Version | Average seconds | Individual run seconds |
| --- | --- | --- |
| Version 1 | 15.125 | `20261224T110227Z-v1-cab4c4`: 15.718; `20261224T110243Z-v1-e02a14`: 14.533 |
| Version 2 | 13.899 | `20261224T110257Z-v2-d017b3`: 13.106; `20261224T110310Z-v2-221d24`: 14.693 |

Version 2 was slightly faster on average in this sample (about 1.2 seconds), but the gap is small and both versions took roughly 14–16 seconds. Each run makes seven calls one after another, so the wall-clock time is dominated by sequential round trips and varies with provider load. Paying for seven different models did not buy a meaningful speed-up here.

## How the rulings differed

Each ruling is listed separately below; no combined answer is drawn. The exact stored rulings, with full reasons, objection, and doubt, are in each `examples/<run_id>/protocol.json`.

**Version 1 — `20261224T110227Z-v1-cab4c4`**
- Judge A — Duty and Right (`openai/gpt-5-nano`): **not justified** — private killing bypassed public judgment and treated Daenerys as a means; the collapse of public authority did not create a right to execute her alone.
- Judge B — Harm and Liberty (`openai/gpt-5-nano`): **justified** — continued mass killing was highly likely and no viable public process existed at that moment; the lack of due process was acknowledged as the main objection.
- Judge C — Power and Responsibility (`openai/gpt-5-nano`): **not justified** — a solitary killing without public process undermined political responsibility; urgency did not remove the need for public, debated judgment.

**Version 1 — `20261224T110243Z-v1-e02a14`**
- Judge A — Duty and Right (`openai/gpt-5-nano`): **justified** — immediate mass harm and collapsed public authority made decisive action necessary in that emergency.
- Judge B — Harm and Liberty (`openai/gpt-5-nano`): **justified** — continued mass killings were likely and no timely public process existed; the ruling called the act the least bad option in the available window.
- Judge C — Power and Responsibility (`openai/gpt-5-nano`): **justified** — imminent mass slaughter and the absence of a viable public process outweighed the process concerns.

**Version 2 — `20261224T110257Z-v2-d017b3`**
- Judge A — Duty and Right (`qwen/qwen3.7-flash`): **not justified** — Jon acted on a private prediction of future harm and denied Daenerys due process; institutional collapse demands rebuilding public order, not unilateral execution.
- Judge B — Harm and Liberty (`mistralai/mistral-small-24b-instruct-2501`): **justified** — Daenerys's destruction after surrender and refusal of mercy made immediate action necessary to prevent further harm.
- Judge C — Power and Responsibility (`amazon/nova-lite-v1`): **not justified** — there was no trial or public process, and the act replaced politics with violence and shut out other voices.

**Version 2 — `20261224T110310Z-v2-221d24`**
- Judge A — Duty and Right (`qwen/qwen3.7-flash`): **not justified** — Jon substituted private judgment and vengeance for lawful authority and treated Daenerys as an obstacle rather than a rational agent entitled to due process.
- Judge B — Harm and Liberty (`mistralai/mistral-small-24b-instruct-2501`): **justified** — Daenerys threatened mass killing and showed no mercy, and Jon had no time or safe route to stop her through public process or negotiation.
- Judge C — Power and Responsibility (`amazon/nova-lite-v1`): **not justified** — the killing lacked trial or public process, and alternatives such as arrest or open opposition were untested and risky at that moment.

## What the extra models bought

Version 2 bought stylistic and argumentative diversity, not savings or speed. With one model in Version 1, the four advocates and three judges used the same voice and phrasing habits across the page. In Version 2 the roles sounded visibly different: `meta-llama/llama-3.3-70b-instruct` gave Daenerys much terser briefs (323 and 337 characters, against 1119 and 1085 characters for Version 1's Daenerys), `deepseek/deepseek-v4.1-flash-1214` built Grey Worm's case around necessity, authority, and alternatives, and `google/gemini-2.5-flash-lite` cast Tyrion's points in short historical claims. The judges likewise wrote from noticeably different vocabularies: Qwen's Judge A reasoned in terms of universal law and treating persons as ends, Mistral's Judge B in terms of the greatest good counted fairly, and Nova's Judge C in terms of political responsibility and many voices.

The trade-off is cost: roughly 2.3 times the Version 1 price per run, mostly because `meta-llama/llama-3.3-70b-instruct` is much more expensive per token than `openai/gpt-5-nano`, while wall-clock time stayed in the same 14–16 second range. All four live runs stored every speech as parsed JSON and every ruling as readable; the extra models did not require changes to the case, workflow, or output schema. Whether the added variety improves the quality of the arguments or rulings is for the reader to judge from `examples/`; the app deliberately leaves the final judgment with the user and never combines the rulings into one answer.
