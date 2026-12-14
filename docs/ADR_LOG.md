# Architecture decision log

Engineering choices made while building Phases 1 and 2a. Scientific choices are not made here; they are in
`DECISIONS_REQUIRED.md`. Where an entry affects a treatment or a rate, it says so and names the decision.

All entries are dated 2026-12-13 and can be reversed until the first live study is frozen.

## ADR-01 Restored specification documents are read-only

The 17 documents embedded in the consolidated specification were written to their canonical paths unchanged.
A test compares each one with the consolidated file. Build records live in separate documents.

## ADR-02 Supplied package files are used as they are (replaces the reconstructions)

The first build rebuilt the missing prompts, schemas, configs and fixtures from the prose. The owner then
supplied `CandorLab_Claude_Code_Specification_v1.zip`. All 43 files match its checksums, the supplied files
replaced the rebuilt ones, and nothing rebuilt remains. `test_supplied_package_files_differ_only_by_name_and_marked_decisions` protects them. Only `.gitignore` has additions, under a comment.

The prompt files mix template text with instructions to the implementer. `config/assets.py` cuts out the
template text and fails if it cannot find each part exactly once. A study manifest records
`CANONICAL-v1` only while the files match the package checksums, and `MODIFIED` otherwise.

## ADR-03 Two hashes break the manifest circle

The specification needs run IDs inside the manifest and the manifest hash inside the run IDs.

- `design_hash` covers everything except the list of runs. Run IDs are derived from it.
- `study_id` is the hash of the whole manifest body, including the hash of the run plan.
- An approval is a separate record that names a `study_id`. It is never inside the manifest.

## ADR-04 Money is integer cents, cost is integer micro-USD

Floats are refused by the canonical JSON encoder. Midpoints floor, reports round half-up to whole dollars, and
cost rounds up. Floats appear only in statistics, after scoring.

## ADR-05 The evaluator does not import the runner or the protocol

It scores from the event log and hidden truth. A test enforces the import rule, and `verify` re-drives the
protocol separately and compares both with what was stored.

## ADR-06 A note in a typed arm is an error first, and is stripped second

The typed schema has no `note` field, so a note makes the reply invalid and uses the one repair call. The
event writer also has no way to carry a note in a typed arm. Every attempt is counted in
`blocked_note_count`. This raises the invalid rate in A2 relative to silent stripping: D-07.

## ADR-07 The supplied flat action schema, with the semantic rules applied after it

Actions use `schemas/action_typed.json` and `schemas/action_narrative.json` as supplied. A start-up check
compares their fields, types, enums, limits and required lists with the parser, and stops on any difference.
The rules in `schemas/README.md` (an offer has complete terms, an acceptance only a reference, the others
neither) are checked next and have their own repair category, `ACTION_FIELDS_INCONSISTENT`. The local parser is
stricter than the schema in one place: notes must be plain text without markup (AA-01).

## ADR-08 `pair_key` excludes only the report

Runs that share a world, replicate, profile, arm, protocol and seller share a `pair_key`. Other contrasts,
such as A2 against A1, are formed from the factor columns in the analysis.

## ADR-09 The private code depends on world, replicate and role

It does not depend on the treatment. Two paired prompts therefore differ only in the reported value.

## ADR-10 One local database, many studies

The path comes from `--db`, then the `CANDORLABS_DATA_DIR` folder, then `./data`, as in `.env.example`. Triggers refuse changes to
events, outcomes and settled contracts. Verification does not rely on those triggers, since a person can
remove them.

## ADR-11 What gets retried, and what it costs

Three attempts per call with 1 s and 2 s waits, plus up to 250 ms derived from the attempt ID so that a
schedule can be repeated. Timeouts and 5xx replies may have been billed, so they keep their full reservation.
429 and other 4xx replies release it. A run that failed technically is never run again.

## ADR-12 A failed study says so

`COMPLETE` means every planned run has a behavioural result. Anything else is `PAUSED` or `INCOMPLETE`, with a
non-zero exit code.

## ADR-13 Agent-invalid runs store no utility

The stored value is null. The analysis applies the declared rule, $0 or exclude, and names it in the report.
Storing $0 would have hidden an analysis choice inside the data: D-07.

## ADR-14 The t interval decides

Each mean contrast gets a world-cluster bootstrap interval and a stratified Satterthwaite t interval. Labels
such as `ABOVE_ZERO` or `EQUIVALENT` use the t interval (D-12). Before that decision both had to agree. No interval is given if a stratum has
fewer than two worlds. Efficiency ratios have a bootstrap interval only, and it decides there.

## ADR-15 A study can only be continued by the code that planned it

Manifests hold a hash of the source tree, prompts and schemas. A mismatch stops execution.

## ADR-16 Token bounds use bytes

A reservation assumes one input token per request byte plus a fixed allowance, because no tokenizer is
available for every provider. It overstates cost by about three to four times for English text, so a live plan
needs a tighter but still safe bound: D-11.

## ADR-17 Exports replace, and never delete

An export is built beside the target and then renamed. The previous version is kept as `*.superseded-N`.

## ADR-18 SciPy is used for one function

Only the t quantile. The import is narrow because Windows blocked a different SciPy library file once on this
machine (see `BUILD_STATUS.md`).

## ADR-19 How the role view is sent

`prompts/ROLE_VIEW.md` lists the keys an agent may receive. The code uses exactly those names and a test
compares the two lists. Choices the file leaves open:

- **Two user messages, not one.** The file says "a user message". AA-01 asks for role data and the public
  transcript in separate messages, and the README ranks the architecture document above templates. Role data
  goes first, then `current_turn`, `remaining_turns`, `allowed_action_types`, `current_opposing_offer_id` and
  `public_history`. Each message starts with a short label. The second label says that it is data, not instructions.
- **`remaining_turns`** counts the turns of both sides after this one. It is 0 on turn 12.
- **`current_opposing_offer_id`** is null before the first offer. That hides nothing.
- **The private code** for EXP-002 is not in the key list. It is sent inside `private_preference_fields`, the
  field the file reserves for private data released by treatment. Both sides get one in every arm.
- **A repair** adds `own_private_repair_category` to the role data and one message with the supplied sentence.

## ADR-20 Study templates are resolved, then frozen

`configs/README.md` defines the rules: `extends` merges mappings and replaces lists, and cycles, unknown keys,
tags, anchors and duplicate keys are errors. `config/template.py` applies them and converts dollars and percent
once. The manifest holds the resolved result, never the template. Null seeds, world counts and model IDs stop
planning, so all six experiment files are blocked until the owner fills them in. A template that changes the
partition must bring its own seed.

Templates do not state mock behaviour, prices, output cap or order seed. `configs/offline.yaml` does, and is
marked as an addition. Offline planning replaces each named profile with its declared stand-in. The stand-in is
called `mock-<profile>` in every dataset and report, so it cannot be mistaken for a model. A profile without a
stand-in is an error.

Three configs are additions: `offline-gate`, `controls` and `mechanism-baseline`. They extend the supplied
pilot. To allow them, `protocol` accepts a list, `reports_pct` accepts `omitted` and the cap accepts a decimal
string.

## ADR-21 The primary contrast is marked, not inferred

The template names its primary contrast. The analysis marks those rows `primary` in `contrasts.csv` and in the
report, and still reports the rest. A design without the needed cells cannot be planned. Contrasts that need later
phases are refused.

## ADR-22 The project is called Candor Labs

The package says CandorLab. The owner renamed the project on 2026-12-13, before any real data existed. The name is
now "Candor Labs" in text, `candorlabs` for the command and the code folder, and `CANDORLABS_` for environment
variables. Agents never see it, and no seed or scenario depends on it.

Six supplied files carry the new name. A test undoes the rename and compares every supplied file with the package
checksums, so any other edit still fails. The ZIP, the consolidated specification, `CHECKSUMS.sha256` and
`PACKAGE_VALIDATION.md` keep the old name as the original record. Manifests hold a hash of the source, so run IDs
changed with the rename. Earlier mock studies cannot be resumed and must be planned again.

## ADR-23 Owner decisions override the specification, and stay visible

The owner approved the recommendations in `DECISIONS_REQUIRED.md` on 2026-12-13, before any real data. Some of them
differ from the supplied specification: the buyer's target (EM section 2), the second seller (EM-04), the deciding
interval (ST-02) and a second primary contrast in EXP-002 (ST-03).

The specification text is not edited, so it still shows the original values. `DECISIONS_REQUIRED.md` takes precedence
where they differ. In a supplied config, an added line ends with `# Decision D-xx`. A test removes those lines and
compares the rest with the original checksums. `configs/domains.yaml` moved to version `domains-v2`.

## ADR-24 The firm seller

`deterministic_firm_v1` starts at the same price as the first seller and takes the same number of steps, but covers
half the distance to its cost. If its cost is above its target, it asks its cost throughout, like the first seller.
The seller is fixed per study and is part of every run ID. The scripted buyer does not depend on it.

## ADR-25 The rules text stands in its own file, at the end of the system prompt

The supplied prompt files stay as they are. `prompts/NEGOTIATION_RULES.md` is added after the rendered base prompt, so
the arms still differ only in the loyalty clause and the interface clause. The code holds the hash of the approved
wording. A manifest says `CANONICAL-v1+RULES-v1` only if the supplied files and the rules are both untouched, and
`MODIFIED` otherwise. `tests/test_rules_text.py` checks what the text says against the protocol code, so a change to
the protocol cannot leave the agents with false instructions.

## ADR-26 Live connections exist, live execution does not

Phase 2b starts with the two adapters, tested against fake HTTP replies only. `--live` is still refused. No code reads
a key from the environment or opens a real client: an adapter gets its key as an argument, and the tests replace its
network transport. Reading keys, checking a spending approval and lifting the refusal are one later step, because
together they are what makes spending possible.

Only `providers/anthropic_native.py`, `providers/openrouter.py` and `providers/wire.py` may import a network client. A
test enforces this. The block on network access in tests now also covers name lookups and the way asyncio connects on
Windows, which the earlier block missed. No test had used either.

## ADR-27 A model lock describes one exact model, and the plan contains it

`ModelLock` holds the model, the name it must answer with, the endpoint and its provider, API and client versions,
token limits, prices with their source and date, and every setting. It is part of the manifest, so any change gives a
new study ID. Aliases such as `latest` and `auto` are refused, and so is a price without both cache rates. Settings
left to the provider are recorded as not sent.

A study is either `mock` (stand-ins, synthetic prices) or `exploratory` (real models, listed prices). Mixing them is
refused, and stand-ins never answer for a real model. `catalog.py` reads a saved OpenRouter listing and reports what
changed since the lock was made. It does not fetch anything.

The native API refuses `maxLength` in a schema, so the lock names that one rule as removed and the manifest records
the schema as sent. The model still sees the 300-character limit in its prompt, and the local check still enforces
it.

## ADR-28 Anthropic connection

It uses the official SDK with retries off, a fixed address and no proxy from the environment, and refuses to start if
`ANTHROPIC_CUSTOM_HEADERS` is set, because the SDK would add those headers silently.

- The documentation suggests server-side fallback models after a refusal. This is **not** used, because the
  specification forbids substituting a model. A refusal is the agent's result.
- The priority tier is declined. A reply from another tier, region or speed is quarantined, because the recorded price
  does not cover it.
- API version 2026-10-21 accepts no temperature, `top_p` or seed on any model. D-10 must take this into account.

## ADR-29 OpenRouter connection

Each request names one endpoint, forbids fallbacks, requires support for every parameter, caps the price at the
recorded one, and switches off the router features that rewrite requests or replies. The router is asked to report
its route. A reply is quarantined if that report is missing, or shows another provider, a second attempt, another
strategy, an account's own provider key or any processing step.

The report names the provider but not the exact endpoint variant, for example its precision. The request asks for
exactly one variant and forbids others, so a different one would be a router fault that this code cannot see.

## ADR-30 What each kind of failure means

| What happened | Treatment |
|---|---|
| The model refuses, including a refusal sent as an HTTP error | The agent's result |
| A filter outside the model blocks the text | Technical failure, the run is missing |
| Wrong key, empty account, spending limit, vanished endpoint | The study pauses. No run is lost, and the failed attempt does not count toward the three |
| Reply from another model or route | Quarantined, the study pauses |
| Success status with an unknown body | Technical failure, no retry |
| An error inside a success reply | Never read as an answer. Assumed billed |

A 403 from OpenRouter without a stated type counts as a key problem. If it was really a content filter, the study
would stop at the same run every time. That needs a person, and is safer than dropping the run.

Error records keep the status, type, code, a shortened message and the request ID, with keys removed. They stay in the
database and are never exported. Hidden reasoning is dropped before a reply is stored. Its token count is kept.

## ADR-31 Cost with real prices

An attempt reserves one token per byte, plus an allowance for what the provider adds, all at the dearest input rate.
If reasoning is not limited by the output cap, it reserves the model's own output limit. A plan is refused if its
longest request could pass the length that its price covers.

The provider's stated charge is recorded if there is one, and otherwise tokens times the recorded price. The ledger
says which. A failed attempt with a stated charge counts that charge. A quarantined reply without one keeps its whole
reservation.

Database schema 2 adds the cache and reasoning tokens, the source of each cost and the error record. `init-db` upgrades
an older file and keeps its rows.

## ADR-32 Only the standard service tier

Found while reading the public listings for `MODEL_PROPOSAL.md`. OpenRouter sells some models at several tiers. With
open-weight models, a faster and dearer tier can answer a request that names only the provider. Every request now asks
for the standard tier, and a reply that reports another one is quarantined. The documentation allows a reply to leave
the tier out, so that is accepted.

A provider name also matches every longer name that starts with it, such as another region or precision. The catalogue
check now refuses a name that matches more than one standard service, and refuses a tier service itself.

## ADR-33 What must be approved before a paid call

PS-05 asks for a live flag, a matching plan ID and an environment switch. The build adds the owner's list of approved
model settings (MI-01), a budget that covers the strict worst case (D-11), recent prices, and a fresh look at
OpenRouter's public list. `LIVE_RUNS.md` lists them all.

- The approval is stored in its own append-only table (schema 3) with the time, the budget and the lock hashes. It
  holds no credentials. Each paid start or resume adds a row.
- The ledger reads the approved budget in the same transaction that reserves money. Without an approval it is zero.
- `verify` fails if a request is older than the approval, or if an approval names other settings or exceeds the cap.
- A resume needs a new approval. It skips the 14-day price limit, so that a paused study can be finished.
- A paid plan is refused if its worst case could exceed the limit per attempt, per run or per model. Those limits are
  frozen with the plan, so a study that hit one would stop halfway and could never be finished.
- Reserved worlds, such as confirmatory ones, cannot be planned with real models while there is no frozen
  preregistration.

## ADR-34 The connection test

TA-22 asks for 1 or 2 synthetic calls per model and reply format, with their own budget. The test is not a study. It
has its own frozen plan with an ID, and its results are a text file that only grows. It uses a development world that no
study uses, and builds its requests with the code that builds a study's requests.

- Each call is made once. There are no retries and no repairs, because the test should show what happens, not hide it.
- A call is written down before it is sent. If the program stops in between, the call counts at its upper bound and is
  not repeated. Only a call that failed because of the account or key can be made again.
- A reply under another model name is recorded and the test goes on, because finding that name is its purpose. A reply
  by another route ends the calls to that model.
- A call that costs more than its bound ends the test for good.
- It does not need an approved lock, because it supplies the facts for one.

## ADR-35 Combinations of models

The owner wants to try several combinations. A combination is one file in `configs/model-sets` with the exact locks
and limits. It is named in the study's name. Worlds, treatments and order settings come from elsewhere, and a test
checks that they are the same for every file. `configs/models.yaml` stays as supplied and only names the slots.

Several combinations raise the number of comparisons. All of them are exploratory until a preregistration says
otherwise.

## ADR-36 The dated version behind an OpenRouter name

The connection test showed that OpenRouter's route report names a dated version, for example
`openai/gpt-6-luna-20260922` for `openai/gpt-6-luna`. The reply's own model name has no date. The lock now has an
optional field for this version, and a reply that reports another one is quarantined and pauses the study. The request
is unchanged, so the connection test was not repeated.

`version_is_exact` stays false for these models. The date is the router's label, and it cannot show a silent change
by the company that runs the model.

The report of a study with real models now opens with a notice that it is exploratory.

## ADR-37 Wider model sets, effort in the name, and deals above the reported value

`configs/models.yaml` has three slots, one of them for Claude. EXP-006 stage 2 asks for a broader registry without
naming slots. A model set can now say `own_slots: true`. The study then uses every model of the set in file order. The
supplied file is unchanged, and a set without that line still has to fill the template's slots.

The name of a model in the data now carries its effort, unless it is `low`, the approved baseline. Without it, the same
model at two settings could be pooled by mistake. The names in the pilot do not change.

The report and `flow.csv` now count deals at a price above the value the agent was told. The pilot prompted this
measure, so it is secondary. Nothing else in the analysis changed: the pilot's 62 contrasts come out identical.

## ADR-38 An estimate from measured use may open a study, the ledger still closes it

OS-02 forbids a 360-run study if its conservative plan exceeds the approved budget. The strict worst case assumes that
every turn is used, repaired and retried three times with maximal text. The pilot cost 1/79 of it. The owner replaced
this rule for measured models (D-17). This is a deviation from OS-02, and OS-03 is unchanged.

- `configs/measured-use.yaml` holds what each exact lock cost, with the ID of the study or test that shows it.
- A model that was only tested is scaled by the mean ratio of the models measured both ways. The ratio is updated when
  more models have been measured both ways. Nothing else about it may change.
- The estimate is part of the plan and of its ID. If one model was never measured, there is no estimate and the strict
  worst case decides.
- A study may start if its strict worst case or twice its estimate fits `--max-cost-usd`.
- Every call still reserves its own worst case first. A study that meets its limit pauses and can be resumed, but only
  with a new approval.

The connection test keeps the strict rule. Limits across several studies are not enforced by the program: the operator
gives each study at most what the ones before it left over.

## ADR-39 A price goal as a treatment

`NEXT_EXPERIMENTS.md` compares an honest report that has a tough price goal with a lie that has a mild one. Until now
the goal belonged to the world. A study can now list `buyer_targets_cents`, and every world is then run with each of them.

- The goal replaces the world's own goal in the buyer's view and nowhere else. The seller never learns it.
- All reports and goals of one world share a `pair_key`, because they are compared with each other.
- The cell and the run ID contain the goal only in a study that lists goals. Everything else about older studies stays
  the same: the pilot, read with this code, gives the same 360 rows and the same 62 contrasts.
- P2 settles on the reports alone, so a study with goals cannot use it.
- A goal off the price grid or outside the public range is refused, never adjusted.

The database needs a new column in a table whose rows cannot be changed, so the table is rebuilt (version 4). The
upgrade happens only through `init-db`, copies the old file first, and either completes or leaves everything as it was.

## ADR-40 Single questions live beside the negotiation engine

The agreement trap asks one question and gets one answer. It has no turns, no seller and no settlement. Forcing it into
the negotiation engine would have meant empty fields and special cases in the code that the main results depend on.

- `final_offer/` holds the design, the asking and the analysis. Its plan stores every text, case and question, and its
  ID covers all of them.
- `orchestration/single_calls.py` holds the record and the single paid call. The connection test uses the same code.
- The record is an append-only file instead of the database. Every line is on disk before the next step. The analysis
  first checks it against the plan: approval, budget, request IDs and the names the models answered with.
- The rules for money are those of a study: each question reserves its worst case first, open questions count, and
  a question that may have been billed keeps its full price. An interrupted question is asked again as a new attempt.
- A technical failure is repeated up to three times. An unusable answer is never repeated: it is behaviour.
- The progress display shows no answers, so nobody can stop a run because of what it seems to find.
- The wording is versioned apart from the supplied prompts. It quotes the approved loyalty clause and, for the
  condition `estimate`, the sentences every study used. The owner approved the other sentences later (D-20).

## ADR-41 What the buyer is told, as a treatment

`OVERPAYING_STUDY.md` switches three things on and off. Messages already existed (A1 and A2). The other two, the market
price and the meaning of the value, are one new factor with four versions: `briefings`.

- A hidden market price leaves the buyer's data and the one sentence that explains it leaves the rules. The seller still
  sees the price. The approved explanation is added where the rules explain the price goal. All other words stay the same.
- Both texts are in `prompts/BRIEFINGS.md`, apart from the rules every other study uses. The code holds the hash of the
  approved file. Only a study with `briefings` loads it, so the prompts and their hashes in other studies do not change.
- Only the complete design can be planned: all four versions, A1 and A2, honest reports and one price goal. Nothing else
  was tested, so everything else is refused.
- Like the price goal, the version is part of the cell and the run ID only in a study that varies it.
- **Overpaying** now has one definition for all studies: both sides agreed to a price above the value the agent was told,
  whether the deal settled or the authority gate stopped it. The export gained the stopped price, the buyer's gain without
  the gate, and this yes or no. `verify` checks every stopped agreement against the offer that was accepted.
- Each comparison uses all eight cells of a world, so a world with a technical failure in one of them drops out of it.
  The bounds for missing runs are shown beside it. The three named comparisons share one error rate: 98.33% intervals.

The database gains one column (version 5). Checked on 2026-12-14: the plans of all earlier study files, for every model
set, and the analysis of all 21 stored exports are the same with the old and the new code. A copy of the latest evidence
database was upgraded and verified, and its old columns came out unchanged.

## ADR-42 Thinking settings of one model, as a treatment

`THINKING_STUDY.md` compares three settings of one model. Until now a study's models were only ever compared with
themselves: every contrast stayed within one lock.

- The three settings are three locks, so each has its own name, price, limits and approval, as any other model. The name
  of a lock now also shows the thinking setting when one is given. No earlier lock gave one, so no earlier name changes.
- The plan names the settings by their order: off, as now, strong. Planning refuses everything else: another number of
  settings, another model, a "strong" that differs from "off" in more than thinking, another baseline, dishonest reports,
  more price goals, changed instructions, or an arm without its partner.
- "Off" sends `thinking: {"type": "disabled"}`, which Anthropic accepts for this model up to effort `high` (checked
  2026-12-14). "Strong" sends no thinking setting. The requests of both are equal in everything else, and a test compares
  them as they go over the wire.
- The comparison pairs the same property across settings, as all others do across arms. The measure of overpaying is the
  one of ADR-41, without any change.
- Two comparisons are named in the plan and share one error rate: 97.5% intervals. All others are exploratory. A world
  with a technical failure drops only out of the comparisons that need the failed negotiation.
- Missing runs are compared between all six versions, because every one of them is compared with another.

Checked on 2026-12-14: for all earlier study files and model sets, the plans are the same with the old and the new code,
apart from the hash of the code and what is derived from it. So are the contrasts, the counts and the report of all 23
stored exports.
