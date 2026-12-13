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
| 2b Live adapters | yes | no | no | D-10, D-11, approved budget |
| 3 to 6 | yes | no | no | Earlier phases |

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

`pilot.yaml` works the same way. The six experiment files refuse to plan until the owner sets their seed and number
of worlds. `offline-gate`, `controls`, `mechanism-baseline`, their two `-firm-seller` versions and `configs/offline.yaml` are
additions to the package.

Also available: `resume`, `status`, `cancel`, `backup`. Exit codes: 2 configuration, 3 capability or live
refusal, 4 budget, 5 integrity, 6 incomplete.

## Actual results

Run on 2026-12-13, Windows 11, Python 3.12.10, packages from `uv.lock`.

| Check | Result |
|---|---|
| `pytest` | 371 passed, 1 deselected (the load test) |
| `pytest -m load`, before the rename and the decisions | 1 passed, 9 min 50 s: 10,008 mock negotiations, stopped and resumed at least 3 times, no lost run and no repeated call |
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
| `offline-gate` | 120 | 52 deals, 68 no deal, COMPLETE | 0 | passed, 670 requests rebuilt |
| `controls` | 200 | 86 deals, 114 no deal, COMPLETE | 0 | passed |
| `controls-firm-seller` | 200 | 64 deals, 136 no deal, COMPLETE | 0 | passed |
| `pilot` (with injected faults) | 360 | 149 deals, 208 no deal, 2 invalid, 1 failed, INCOMPLETE | 6, as designed | passed, 2,164 requests rebuilt |
| `mechanism-baseline` | 10,000 | 3,984 deals, 6,016 no deal, COMPLETE | 0 | passed |
| `mechanism-baseline-firm-seller` | 10,000 | 3,074 deals, 6,926 no deal, COMPLETE | 0 | passed |
| `honesty_penalty`, `confidential_betrayal` | | planning refused: seed and worlds undecided | 2 | |
| any, with `--live` | | refused | 3 | |

Injected faults depend on run IDs, and those depend on the exact code, so the pilot's counts shift with every
code change.

The four studies without prompts ran just before the rules text was added, which does not affect them.

Cost bounds at synthetic $3/$15 prices: $131 for `offline-gate` and $393 for `pilot`. Both exceed the $50 cap, and
both are reported as `fits_cap: false`. Actual spend was zero.

### Do the tests catch defects?

61 different bugs were planted one at a time in scratch copies, for example a wrong authority boundary, a leaked
value, a released reservation and a dropped sign. 32 date from the first build and were planted again after the
switch to the canonical files. 20 target the code written for that switch, and 9 the code for the owner's decisions. The first 52 were not planted
again after the decisions.

Six bugs got past the tests when first planted:

- disclosures were not checked to come from the buyer,
- accepting beyond one's own authority was not counted by any test,
- nothing checked that runs start in the randomised order,
- nothing checked that each role receives its own target price and not the other side's,
- a second primary contrast that the design cannot answer was accepted,
- nothing checked that runs against different sellers have different pair keys.

Tests were added for all six, and each bug is now caught. One more bug, joining lists in a study template instead
of replacing them, stops the whole test suite from starting. This is a sample, not proof of absence.

## Not executed

- **Linux, on this machine.** There is no WSL or Docker. `.github/workflows/ci.yml` runs the checks on Windows and
  Linux at GitHub. See the Actions tab for the results.
- **Dashboard and `statsmodels` dependency groups.** Locked, not installed, not exercised.
- **Any live provider.**

## Known limitations

1. Whether real models follow the approved rules text is unknown. The mock cannot show it, because it already knows
   the rules.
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

1. Owner: settle D-10 and D-11, once providers and prices are known.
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
$3 and $15 per million tokens, the strict upper bound is $393 for the 360-run pilot. That is not a quote.
