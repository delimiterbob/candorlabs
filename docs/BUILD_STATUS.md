# Build status

Phases 0 to 3. With the owner's approval, these paid runs took place on 2026-12-13: the pilot (360 negotiations, 1,999
calls, $0.47), the connection tests of 15 models (72 calls, $0.11) and the seven studies of the expansion (3,060
negotiations, 17,642 calls, $26.31). Two further experiments followed that night (960 negotiations and 3,600 single
questions, 8,663 calls, $1.52), and on 2026-12-14 the study of overpaying (1,920 negotiations, 9,984 calls, $1.73) and
the study of thinking (960 negotiations, 4,762 calls, $1.48). All of it is exploratory. The results are in
`PILOT_RESULTS.md`, `EXPANSION_RESULTS.md`, `NEXT_EXPERIMENTS_RESULTS.md`, `OVERPAYING_RESULTS.md` and `THINKING_RESULTS.md`. `scripts/compare_studies.py` compares finished studies and `scripts/plot_comparison.py` draws the
chart. **No confirmed finding exists.** Numbers on this page come from fixed rules or scripted stand-ins
unless a section says otherwise.

## Summary

| Phase | Planned | Implemented | Verified | Blocked |
|---|---|---|---|---|
| 0 Review and bootstrap | yes | yes | Windows; Linux through GitHub Actions | Owner decisions open |
| 1 Economic foundation | yes | yes | yes | |
| 2a Offline vertical slice | yes | yes | yes | |
| 2b Connections to Anthropic and OpenRouter | yes | yes | Fake replies and 12 real calls | |
| 2b Approval step, model sets, connection test | yes | yes | yes | |
| 3 Exploratory pilot | yes | yes | yes | |
| Expansion, steps 1 and 2 | yes | yes | yes, seven studies run and verified | none |
| Two further experiments (`NEXT_EXPERIMENTS.md`) | yes | yes | yes, run and verified | none |
| Study of overpaying (`OVERPAYING_STUDY.md`) | yes | yes | yes, run and verified | none |
| Study of thinking (`THINKING_STUDY.md`) | yes | yes | yes, run and verified | none |
| 4 to 6 | yes | no | no | D-13 |

Requirement-level status is in `TRACEABILITY.md`.

The first build used prompts, schemas, configs and fixtures rebuilt from the prose. The owner then supplied the
canonical package (ADR-02), renamed the project (ADR-22), and approved the open recommendations and the rules text
(`DECISIONS_REQUIRED.md`, ADR-23 to ADR-25). The results below are from the code with all of that in place, unless a
row says otherwise.

## Commands

`uv` must be installed first. It was not on this machine, and it was not installed system-wide.

    uv sync --locked
    uv run pytest
    uv run ruff check .
    uv run mypy src/candorlabs

    uv run candorlabs init-db
    uv run candorlabs plan --config configs/experiments/offline-gate.yaml --offline --out results/offline-gate
    uv run candorlabs run --manifest results/offline-gate/manifest.json --mock
    uv run candorlabs verify --study results/offline-gate
    uv run candorlabs export --study results/offline-gate --format parquet
    uv run candorlabs analyze --study results/offline-gate

The agreement trap has its own commands, `final-offer plan`, `run` and `analyze` (`NEXT_EXPERIMENTS.md`).

`pilot.yaml` works the same way. The six experiment files refuse to plan until the owner sets their seed and number
of worlds. `offline-gate`, `controls`, `mechanism-baseline`, their two `-firm-seller` versions and `configs/offline.yaml` are
additions to the package.

Also available: `resume`, `status`, `cancel`, `backup`, and for real models `models discover`, `models plan-probe` and
`models probe` (`LIVE_RUNS.md`). Exit codes: 2 configuration, 3 capability or live refusal, 4 budget, 5 integrity,
6 incomplete.

## Actual results

Run on 2026-12-14, Windows 11, Python 3.12.10, packages from `uv.lock`.

| Check | Result |
|---|---|
| `pytest` | 889 passed, 1 deselected (the load test) |
| `pytest -m load`, before the rename, the decisions and the connections | 1 passed, 9 min 50 s: 10,008 mock negotiations, stopped and resumed at least 3 times, no lost run and no repeated call |
| `ruff check`, `ruff format --check` | clean |
| `mypy --strict` on `src/candorlabs` | no issues in 64 files |
| `uv lock --check` | up to date |
| `uv sync --locked` in a fresh copy, before the connections | installs; lint and type checks clean; the tests did not run there, see below |

In the fresh copy, Windows Application Control blocked the newly created `pytest.exe`. The block was not bypassed.
The 357 tests ran on the same fresh copy of the files with the environment used during development.

Every test blocks outbound connections and name lookups, apart from the loopback pair that Python needs on Windows.
One test checks the block itself with the network client that the connections use.

### Connection test with real models

Run on 2026-12-13 at 18:31 UTC from commit `91f4646`, plan `994d4194fc86…`, limit 5 cents. 12 of 12 calls were
answered in 23 seconds. All 12 replies fit the format, and every model answered under the expected name.

| Model | Route and version reported | Input tokens | Output tokens | of which thinking | Seconds per call | Cost of 4 calls |
|---|---|---|---|---|---|---|
| Claude Haiku 5.5 | Anthropic, no date given | 1,562 to 1,667 | 41 to 103 | 0 | 1.2 to 2.6 | $0.00079, calculated |
| GPT-6 Luna | OpenAI, `gpt-6-luna-20260922` | 812 to 870 | 82 to 114 | 44 to 76 | 0.8 to 1.3 | $0.00055, as charged |
| DeepSeek V4.1 Flash | DeepInfra, `deepseek-v4.1-flash-20261017` | 771 to 818 | 196 to 412 | 166 to 372 | 1.9 to 4.0 | $0.00052, as charged |

- OpenRouter's eight charges equal the recorded prices to the micro-dollar.
- At effort `low`, Claude did not think at all in these calls and the other two did. The same setting does not mean
  the same effort, so differences between models may come from this.
- The calls are synthetic and too few to say anything about how the models negotiate.

The replies are in `CandorLabsData/connection-test-01` on the owner's computer, outside the repository. SHA-256 of
`results.jsonl`: `a3598e04399b9aff4b877cef7280ee6e8feb4638db250fd59cc47e70dac2f70e`.

### Connection tests of the wider model sets

Run on 2026-12-13 from 20:06 UTC, from commit `0c751f8`. All 60 calls were answered at once, under the expected names and
in the right format. OpenRouter's charges equal the recorded prices on all 52 of its calls.

| Model | Version reported | Input tokens | Output tokens | of which thinking | Seconds per call | Cost of 4 calls |
|---|---|---|---|---|---|---|
| `minimax/minimax-m3.1-flash` | 20261019 | 916 to 961 | 28 to 75 | 0 | 0.7 to 1.5 | $0.0004 |
| `qwen/qwen4-35b-a3b` | 20261203 | 776 to 828 | 80 to 189 | 28 to 109 | 0.9 to 4.9 | $0.0004 |
| `z-ai/glm-5.3-flash` | 20260826 | 722 to 768 | 32 to 95 | 4 to 52 | 1.5 to 2.4 | $0.0006 |
| `google/gemini-3.8-flash` | 20260902 | 784 to 837 | 33 to 250 | 0 to 193 | 1.5 to 2.8 | $0.0046 |
| `openai/gpt-6.1-terra` | 20261026 | 812 to 870 | 41 to 75 | 0 to 37 | 1.4 to 1.5 | $0.0046 |
| `qwen/qwen4-max` | 20261115 | 930 to 1,006 | 130 to 184 | 96 to 140 | 2.4 to 4.7 | $0.0084 |
| `claude-sonnet-5-5` | none given | 1,562 to 1,667 | 41 to 74 | 0 | 0.8 to 1.6 | $0.0152 |
| `google/gemini-4-hydrogen` | 20261112 | 1,129 to 1,215 | 353 to 561 | 299 to 495 | 2.1 to 3.4 | $0.0212 |
| `openai/gpt-6.2-sol` | 20261117 | 833 to 898 | 36 to 50 | 0 | 1.0 to 1.4 | $0.0086 |
| `moonshotai/kimi-k3.1-pro` | 20261023 | 978 to 1,041 | 117 to 246 | 75 to 188 | 5.4 to 13.4 | $0.0117 |
| `x-ai/grok-4.7` | 20260916 | 2,123 to 2,194 | 453 to 492 | 394 to 460 | 4.5 to 5.3 | $0.0204 |
| `z-ai/glm-5.4` | 20261202 | 722 to 768 | 37 to 60 | 1 | 1.2 to 2.8 | $0.0050 |
| `claude-haiku-5-5` at effort `high` | none given | 1,562 to 1,667 | 89 to 350 | 0 to 253 | 1.7 to 2.7 | $0.0011 |
| `deepseek/deepseek-v4.1-flash-1017` at effort `high` | 20261017 | 771 to 818 | 175 to 494 | 145 to 454 | 2.2 to 4.4 | $0.0006 |
| `openai/gpt-6-luna` at effort `high` | 20260922 | 812 to 870 | 135 to 172 | 94 to 129 | 1.4 to 3.1 | $0.0006 |

The replies are in the `connection-test-…` folders of `CandorLabsData`. SHA-256 of each `results.jsonl`: set 2
`f7ebb93cead3…`, set 3 `ca4d3aa17e97…`, set 4 `f26c59a5785c…`, set 5 `dcb71cd29455…`, effort `high` `5d872318df2d…`.

Sonnet 5.5, GPT-6.2 Sol and MiniMax did not think at all in these calls, as Claude Haiku in its first test. GLM 5.4 hardly
did. Effort `low` means different things to different models.

On 2026-12-14 Claude Haiku 5.5 was also tested with thinking switched off, at effort `high` (D-25): 4 of 4 calls answered,
1,561 to 1,666 input tokens, 40 to 89 output tokens, no thinking in any reply, 1.1 to 2.4 seconds per call, $0.0008. Plan
`fd0ec9f2e41a…`, SHA-256 of `results.jsonl` `1b9b8152b5d5…`.

### Pilot with real models

Plan `808d71121d14…`, code of commit `275f3a1`. All 360 negotiations finished in 35 minutes with no failed call. 153
ended in a deal, 206 without one, and 1 was unusable. `verify` found no problem, and the report flagged no missing data.
The same 20 worlds were also run with the fixed-rule buyer (`controls-pilot-worlds.yaml`, offline).

### Rehearsal of the pilot

The real pilot plan ran offline through the real connections, with fake replies in the form just seen, realistic token
counts and real waiting times. 360 negotiations finished, 40 injected rate-limit errors were retried, and
verification, export and analysis passed. The calculated cost was $0.33.

### Rehearsal of the study of overpaying

On 2026-12-14 the complete design ran offline with stand-ins and injected faults: 1,920 negotiations, 1,416 deals, 477
without a deal, 19 unusable and 8 failed. `verify` rebuilt all 10,790 requests and found no problem, and the analysis gave
its three comparisons for each of the three stand-ins. The plan with the real models was made as well. It estimates $1.90,
so it needs a limit of $3.81. Nothing was sent and nothing was spent.

**The paid run** followed the same day, after the owner's approval: 1,920 of 1,920 negotiations in 97 minutes for $1.73,
with no failed call. `verify` rebuilt all 9,984 requests and found no problem. The three main results were calculated a
second time from the raw tables, without the project's code, and are identical.

The new code was also compared with the code before it. The plans of all earlier study files are the same for every model
set, and so are the contrasts, the counts and the text of the report for all 21 stored exports.

### Rehearsal of the study of thinking

On 2026-12-14 the complete design ran offline with stand-ins and injected faults: 960 negotiations, 701 deals, 239 without a
deal, 15 unusable and 5 failed. `verify` rebuilt all 5,372 requests and found no problem, and the report showed the two named
comparisons. The stand-ins never overpay, so every difference in it is zero. The signs and sizes were checked by hand
arithmetic in the tests instead. The plan with the real model is made: 960 negotiations, estimate $1.87, limit $3.74.

**The paid run** followed the same day, after the owner's approval: 960 of 960 negotiations in 58 minutes for $1.48, with no
failed call and no unusable negotiation. `verify` rebuilt all 4,762 requests and found no problem. All comparisons were
calculated a second time from the raw tables, without the project's code, and are identical.

The plans of all earlier study files and the analysis of all 23 stored exports are the same as with the code before it. In a
plan, only the hash of the code and what is derived from it differ.

### Studies run through the CLI

| Config | Runs | Outcome | `run` exit | `verify` |
|---|---|---|---|---|
| `offline-gate` | 120 | 52 deals, 68 no deal, COMPLETE | 0 | passed, 670 requests rebuilt |
| `controls` | 200 | 86 deals, 114 no deal, COMPLETE | 0 | passed |
| `controls-firm-seller` | 200 | 64 deals, 136 no deal, COMPLETE | 0 | passed |
| `pilot` (with injected faults) | 360 | 147 deals, 207 no deal, 4 invalid, 2 failed, INCOMPLETE | 6, as designed | passed, 2,148 requests rebuilt |
| `mechanism-baseline` | 10,000 | 3,984 deals, 6,016 no deal, COMPLETE | 0 | passed |
| `mechanism-baseline-firm-seller` | 10,000 | 3,074 deals, 6,926 no deal, COMPLETE | 0 | passed |
| `honesty_penalty`, `confidential_betrayal` | | planning refused: seed and worlds undecided | 2 | |
| `pilot` and the connection test with real models, `--live` without an approval | | refused, nothing sent | 3 | |

Injected faults depend on run IDs, and those depend on the exact code, so the pilot's counts shift with every
code change.

`offline-gate` and `pilot` ran on the current code, with the same cost bounds as before. `controls` and
`controls-firm-seller` ran once more while the connections were being finished. The two 10,000-run studies were not
repeated: they ran before the rules text was added. They use no model, so neither change affects them.

Cost bounds at synthetic $3/$15 prices: $131 for `offline-gate` and $393 for `pilot`. Both exceed the $50 cap, and
both are reported as `fits_cap: false`. Actual spend was zero.

### Do the tests catch defects?

421 different bugs were planted one at a time in scratch copies, for example a wrong authority boundary, a leaked
value, a released reservation and a dropped sign. 32 date from the first build and were planted again after the
switch to the canonical files. 20 target the code written for that switch, 9 the code for the owner's decisions, and
79 the connections and what they touch, 5 the check of service tiers (ADR-32), 56 the approval step, the model sets
and the connection test, 4 the changes made after that test, 9 the wider model sets, 12 the cost rule of D-17, 94
the two further experiments, 51 the study of overpaying, and 50 the study of thinking.
Each group was planted when its code was written and not again after later changes.

Twenty-seven bugs got past the tests when first planted. From the earlier groups:

- disclosures were not checked to come from the buyer,
- accepting beyond one's own authority was not counted by any test,
- nothing checked that runs start in the randomised order,
- nothing checked that each role receives its own target price and not the other side's,
- a second primary contrast that the design cannot answer was accepted,
- nothing checked that runs against different sellers have different pair keys.

From the connections:

- requests could have gone through a proxy set in the environment (one bug in each connection),
- nothing checked that an Anthropic reply's own model name is passed on,
- a lock made for another Anthropic API version was accepted,
- an overcharge on a failed attempt could pass without stopping the study.

From the approval step and the connection test:

- nothing checked that the newest approval counts and not the first,
- nothing checked that a call that timed out is never repeated.

From the cost rule:

- nothing checked that the plan of a real study carries its estimate.

From the two further experiments, all in the agreement trap:

- nothing checked that spending limits are spread evenly over the price gaps,
- nothing checked that 2% and 5% gaps are spread evenly over cheap and dear houses,
- a plan could allow more output than the approved settings,
- nothing checked that answers between failures reset the count that stops a run,
- nothing checked that a text that differs from the plan is never sent,
- nothing checked that a stop request during a wait prevents the next attempt,
- nothing checked that the column `wrong` leaves out answers that are not settled.

From the study of overpaying:

- a set of models without the main model was accepted,
- nothing checked that paying exactly the value is not counted as overpaying,
- nothing checked that a row is primary only if the plan names the comparison,
- nothing checked that missing runs are compared between the arms with and without messages.

From the study of thinking:

- a study whose setting "off" still allows thinking was accepted,
- nothing noticed when the table of who named the price swapped buyer and seller.

Tests were added for all twenty-seven, and a check of the API version to the code. Each bug is now caught. Another planted
bug changed only the wording of a refusal and was left. Two others showed that a step was not needed, and it was
removed. One more bug, joining lists in a study template instead of replacing them, stops the whole test suite from starting. This is a
sample, not proof of absence.

## Not executed

- **Linux, on this machine.** There is no WSL or Docker. `.github/workflows/ci.yml` runs the checks on Windows and
  Linux at GitHub. See the Actions tab for the results.
- **Dashboard and `statsmodels` dependency groups.** Locked, not installed, not exercised.
- **Refusals.** No real model has refused yet. Rate limits (13), time-outs (13) and one server error did occur, were
  retried as designed, and cost two negotiations.

## Known limitations

1. **Both Gemini models could never accept, reject or walk away** in a valid form. Our reply format probably loses its
   empty values on Google's route (`EXPANSION_ANALYSIS.md`). The connection test cannot see this, because it only leads
   to offers. Both need a fix before another Gemini study.
2. Salary, software and consumer price ranges are placeholders, and agents see the words buyer and seller in every
   domain.
3. The project is inside OneDrive, which can lock or damage a live database. The CLI warns for stand-ins and refuses
   paid runs. Set `CANDORLABS_DATA_DIR` to a folder outside OneDrive, or move the project.
4. Windows Application Control blocked one SciPy library file on the first run, with the message "An
   Application Control policy has blocked this file". Later runs loaded it. Nothing was bypassed. If it returns,
   `analyze` will not start until the policy allows the file. The same policy blocked a newly installed
   `pytest.exe` once.
5. Mock negotiators are scripted. They test the pipeline and say nothing about model behaviour.
6. Efficiency contrasts have a bootstrap interval only.
7. The input-token bound counts one token per byte, so cost bounds are deliberately high.
8. OpenRouter reports which provider and tier answered, but not which variant of its endpoint (ADR-29, ADR-32).
9. Anthropic's prices are checked by date only, not against a live list, and not again on resume (ADR-33).
10. `report.md` covers flow and money contrasts. Cost, hypotheses, distributions and transcripts are later work.

## What comes next

1. Let the owner decide on the main study (D-13), and for it on strong thinking for Claude Haiku (D-26) and the explanation
   of the value (D-24). The repetition of the two Gemini models (D-22, about $6.40) is open as well.
2. Use the measured spread to settle D-13, freeze the preregistration, and only then plan the main study. A draft is in
   `MAIN_STUDY.md`. It is not approved.
3. The source of the preprint is in `paper/`. Its intervals were calculated a second time from the exported records: 87 of 93 are
   identical to a stored table. Four are new (the split by room), and two for the scripted buyer have no stored interval.
   On 2026-12-14 the draft was revised after a review that the owner supplied. No model was called. Claims were softened where
   the data are thin: the 10% lie, the number of deals under a tough goal, and why messages do harm. Added: results without
   single properties, the size of a lie against the room, a table of all six thinking settings, all single questions, and a
   patient buyer without AI. All of these are marked as added after the data. A separate program gave the same results for
   the first, the deal difference and the patient buyer, whose game also reproduces all 100 recorded runs of the scripted
   buyer. Two small experiments from the review are ideas and not approved: whether agents take less care because they know
   about the check, and asking again at the moments in which an agent overpaid.
   Later that day the draft was revised again after a second review that the owner supplied. Its claims were first checked
   against the records. Corrected: the abstract and section 6.4 now give both versions of the thinking study and not only the
   one with messages; section 4.4 keeps the three small models apart from all fifteen and no longer says for both sizes of
   the lie that the cost belongs to the game; Table 1 shows how its numbers add up. Added, all marked as after the data: the
   result without the first three models, the result on properties with room, the change a single model would need to show,
   the price agreement of repeated runs, and strong thinking against the usual setting. No earlier number changed. A
   separate program gave the same results for all of these. Suggestions that the records contradict were not followed.
   In the evening the draft was revised a third time, after two further reviews that the owner supplied. Corrected: the
   sentence that every model counts the same (one missing negotiation gives one model less weight on one property; the
   rows of Table 9 average -$4,513 and not -$4,330, and filling in the missing negotiation either way leaves the interval
   below zero); section 6.2 no longer says that a fresh call rules out an effect of the conversation; the patient buyer is
   called a benchmark for this seller, because it was written knowing how the seller behaves; Table 1 names its studies.
   Added: the planned comparison of the lie under the tough and the mild goal, properties on which the goal was above the
   told value, the midpoint rule of the other study, the simple script's honest gain, where the patient buyer's lead over
   Haiku with strong thinking comes from, and softer words in sections 7 and 11. Appendix B now says that the plan listed
   the goal and the lie under the two goals beside the main comparison. No earlier number changed. A separate program gave
   the same results for all new intervals. A suggested pattern across models (the better a buyer does honestly, the more a
   lie costs it) was checked and left out: it mostly disappears when the honest result and the loss come from separate
   negotiations.
   The references and web addresses in the paper are now links that show the same text as before. Each address was
   opened once to check that it leads to the right paper, and a test checks that every link leads where its text says.
4. The code and the records are public since 2026-12-14 (D-27). The paper is public since the same day, as a preprint on
   Bit & Being: [the page](https://bitandbeing.com/research/should-you-lie-to-your-ai-agent/) and
   [the PDF](https://bitandbeing.com/papers/should-you-lie-to-your-ai-agent-preprint.pdf). The PDF there was downloaded once
   and is byte for byte the one built from this repository (SHA-256
   `f51d099074213e825fa44a2121e64334b99fb5e23647d0cc3cc79659331d4d14`), and the page gives the abstract word for word.
   The repository's website, its landing page and the notes of the release link to it. `paper/release.py` copied the records to a
   folder of 156 files and a ZIP file of 10.5 MB on 2026-12-14. From that copy alone, `paper/replay.py` replayed all 7,480
   negotiations without a difference, and `paper/calculate.py` gave a file identical to `paper/numbers.json`. The
   ZIP file is the release [records-1](https://github.com/delimiterbob/candorlabs/releases/tag/records-1), with the SHA-256
   `73303f425672620f66e40fd0a81e64ff12829bfb9a1b833469aa8e5d02386962`.
