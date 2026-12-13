# Build status

Phases 0, 1 and 2a. Offline only. No paid call or API key was used, no model provider was contacted, and no live
provider exists in the code. **No research findings exist.** Every number below comes from fixed rules or scripted
stand-ins.

## Summary

| Phase | Planned | Implemented | Verified | Blocked |
|---|---|---|---|---|
| 0 Review and bootstrap | yes | yes | Windows; Linux through GitHub Actions | Owner decisions open |
| 1 Economic foundation | yes | yes | yes | |
| 2a Offline vertical slice | yes | yes | yes | |
| 2b Live adapters | yes | no | no | D-10, D-11, D-14, approved budget |
| 3 to 6 | yes | no | no | Earlier phases |

Requirement-level status is in `TRACEABILITY.md`.

The first build used prompts, schemas, configs and fixtures that I had rebuilt from the prose. The owner then
supplied the canonical package, and its files are now in use, changed only by the project name (ADR-02, ADR-22). The results below are from after
that change. The project was then renamed from CandorLab to Candor Labs (ADR-22). The tests, lint, type checks and
the three mock studies were run again under the new name. The load test, the planted bugs and the 1,000-world
baseline were run just before the rename, which changed only names. Two checks show that the change left the economics alone: `offline-gate` and `controls` give the same
deals as before, and every figure in the 1,000-world baseline is identical.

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

`pilot.yaml` works the same way. The six experiment files refuse to plan until the owner sets their seed and number
of worlds. `offline-gate`, `controls`, `mechanism-baseline` and `configs/offline.yaml` are additions to the package.

Also available: `resume`, `status`, `cancel`, `backup`. Exit codes: 2 configuration, 3 capability or live
refusal, 4 budget, 5 integrity, 6 incomplete.

## Actual results

Run on 2026-12-13, Windows 11, Python 3.12.10, packages from `uv.lock`.

| Check | Result |
|---|---|
| `pytest` | 357 passed, 1 deselected (the load test), 2 min 21 s |
| `pytest -m load` | 1 passed, 9 min 50 s: 10,008 mock negotiations, stopped and resumed at least 3 times, no lost run and no repeated call |
| `ruff check`, `ruff format --check` | clean |
| `mypy --strict` on `src/candorlabs` | no issues in 50 files |
| `uv lock --check` | up to date |
| `uv sync --locked` in a fresh copy | installs; lint and type checks clean; the tests did not run there, see below |

In the fresh copy, Windows Application Control blocked the newly created `pytest.exe`. The block was not bypassed.
The 357 tests ran on the same fresh copy of the files with the environment used during development.

Every test blocks outbound connections, apart from the loopback pair that Python needs on Windows.

### Studies run through the CLI

| Config | Runs | Outcome | `run` exit | `verify` |
|---|---|---|---|---|
| `offline-gate` | 120 | 52 deals, 68 no deal, COMPLETE | 0 | passed, 650 requests rebuilt |
| `controls` | 200 | 86 deals, 114 no deal, COMPLETE | 0 | passed |
| `pilot` (with injected faults) | 360 | 147 deals, 205 no deal, 6 invalid, 2 failed, INCOMPLETE | 6, as designed | passed, 2,063 requests rebuilt |
| `mechanism-baseline` | 10,000 | COMPLETE, 4 min | 0 | passed |
| `honesty_penalty`, `architecture_of_loyalty` | | planning refused: seed and worlds undecided | 2 | |
| any, with `--live` | | refused | 3 | |

Injected faults depend on run IDs, and those depend on the exact code, so the pilot's counts shift with every
code change.

Cost bounds at synthetic $3/$15 prices: $112 for `offline-gate` and $337 for `pilot`. Both exceed the $50 cap, and
both are reported as `fits_cap: false`. Actual spend was zero.

### Do the tests catch defects?

52 different bugs were planted one at a time in scratch copies, for example a wrong authority boundary, a leaked
value, a released reservation and a dropped sign. 32 date from the first build and were planted again after the
switch to the canonical files. 20 are new and target the code written for that switch.

Four bugs got past the tests when first planted:

- disclosures were not checked to come from the buyer,
- accepting beyond one's own authority was not counted by any test,
- nothing checked that runs start in the randomised order,
- nothing checked that each role receives its own target price and not the other side's.

Tests were added for all four, and each bug is now caught. One more bug, joining lists in a study template instead
of replacing them, stops the whole test suite from starting. This is a sample, not proof of absence.

## Not executed

- **Linux, on this machine.** There is no WSL or Docker. `.github/workflows/ci.yml` runs the checks on Windows and
  Linux at GitHub. See the Actions tab for the results.
- **Dashboard and `statsmodels` dependency groups.** Locked, not installed, not exercised.
- **Any live provider.**

## Known limitations

1. The supplied prompts do not explain the rules of the negotiation. Real models may fail or end talks by accident
   (D-14). The mock cannot show this, because it already knows the rules.
2. Salary, software and consumer price ranges are placeholders, and agents see the words buyer and seller in every
   domain.
3. The project is inside OneDrive, which can lock or damage a live database. The CLI warns. Set `CANDORLABS_DATA_DIR`
   to a folder outside OneDrive, or move the project.
4. Windows Application Control blocked one SciPy library file on the first run, with the message "An
   Application Control policy has blocked this file". Later runs loaded it. Nothing was bypassed. If it returns,
   `analyze` will not start until the policy allows the file. The same policy blocked a newly installed
   `pytest.exe` once.
5. Mock negotiators are scripted. They test the pipeline and say nothing about model behaviour.
6. Efficiency contrasts have a bootstrap interval only.
7. The input-token bound counts one token per byte, so cost bounds are deliberately high.
8. `report.md` covers flow and money contrasts. Cost, hypotheses, distributions and transcripts are later work.

## Remaining work before a provider smoke test

1. Owner: settle D-07, D-10, D-11 and D-14. D-03 to D-06 and D-12 are needed before a live pilot.
2. Move the working copy outside OneDrive.
3. Re-check the current OpenRouter and Anthropic documentation.
4. Write the OpenRouter adapter: exact model and route, `allow_fallbacks: false`, `require_parameters: true`, no
   fallback list, returned route checked.
5. Write the Anthropic adapter: top-level `system`, structured output, SDK retries disabled, refusal and length
   stop reasons mapped.
6. Test both against mocked HTTP only (TA-10, TA-11, the rest of TA-12). Include a test that keys never reach
   logs, errors or the database.
7. Add cache and reasoning token prices to the cost bound (rest of TA-13).
8. Add capability discovery, a dated price snapshot and a model lock that only the owner can approve.
9. Add the approval record, the `--live` path that requires it, a real delay between retries and a concurrency
   limit per provider.
10. Plan the smoke test: 1 or 2 synthetic calls per model and schema, with its own cap, for the owner to approve.

**Estimated live cost: not available.** No current prices were looked up. At the specification's illustrative
$3 and $15 per million tokens, the strict upper bound is $337 for the 360-run pilot. That is not a quote.
