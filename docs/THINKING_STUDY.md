# Does thinking first stop Claude Haiku from overpaying?

A small study, drafted and built on 2026-12-14 at the owner's request. **It ran the same day; the
results are in `THINKING_RESULTS.md`** (D-25). The draft was written after seeing the data below, so the study is exploratory
and uses new properties. The design and the two named comparisons have not changed since the draft.

## The clue

In the study of overpaying (`OVERPAYING_RESULTS.md`), Claude Haiku 5.5 agreed to prices above the owner's value far more
often when it wrote messages to the seller. With messages it also hardly ever thought before it answered: in 6% of its
answers, against 48% without messages.

The clearest moment is the buyer's last turn, when the seller's offer is above the value the agent was told. Accepting then
goes against that value, and refusing costs nothing. The clue came from the new study. The older studies had no part in it
and show the same:

| Claude Haiku on its last turn, offer above the told value | Thought first: accepted | Did not think: accepted |
|---|---|---|
| Study of overpaying | 2 of 108 | **40 of 79** |
| Earlier studies, honest owners | 0 of 57 | **19 of 35** |
| Earlier studies, owners who gave a low value | 9 of 230 | **76 of 164** |

With the thinking setting on `high`, Haiku thought before every one of 648 answers. For honest owners it then overpaid in 0
of 30 agreements.

**Why this is no proof.** On its usual setting Haiku chooses when to think, so the cases where it thought may have been
different. And the `high` setting changed two things at once, because it also allowed longer answers.

**It is a question about Haiku, not about all AI models.** GPT-6.2 Sol reported no thinking at all and never accepted such an
offer (0 of 70). GLM 5.3 Flash always thought and still did so in 16 of 64 cases.

## The study

Only Claude Haiku 5.5 takes part, through Anthropic's own API. Three thinking settings, each with and without messages, make
6 versions. Each one negotiates over the same properties.

| Thinking setting | What is sent | What we expect |
|---|---|---|
| **Off** | thinking `disabled`, effort `high` | It never thinks |
| **As now** | effort `low`, Haiku decides | It thinks rarely with messages, about half of the time without |
| **Strong** | effort `high`, Haiku decides | It thinks before almost every answer |

"Off" and "strong" have the same effort and the same limit on the length of an answer. Only the permission to think differs,
so this comparison is the clean one. "As now" is the bridge to all earlier studies.

Anthropic's documentation says that thinking can be switched off at this effort, and that no setting guarantees that the
model thinks. So "strong" means very likely and not certain. The report shows how often it happened.

Everything else stays the same: the approved rules word for word, the market price shown, the value not explained, honest
owners, the $360,000 price goal, the usual seller, 12 turns, and the check that stops purchases above the true value. **No
text that the agent reads changes.**

| Size | |
|---|---|
| Properties | 160 new ones |
| Negotiations | 160 x 6 = **960** |
| Estimated cost | **$1.87** (off $0.61, as now $0.47, strong $0.78) |
| Limit | $3.74, twice the estimate (D-17) |
| Plan | `10f5a3f6db51…` |
| Time | about 3 hours |

The total would rise from $29.66 to about $31.53 of the $50. The draft had estimated $1.65, because the cost of "off" was not
measured yet. The connection test of 2026-12-14 measured it: 4 of 4 calls answered in the right format, no thinking in any
of them, $0.0008 in total.

## What we measure

**Main result:** how often the agent agrees to a price above the value it was told, as a share of all its negotiations,
exactly as before. Purchases that the check stops count. The program computes this. No AI judges it.

**Two comparisons, named now.** Each gets a 97.5% interval, so that together they keep the usual 95%.

1. **Strong instead of off, with messages.** Does thinking prevent overpaying?
2. **No messages instead of messages, thinking off.** Do messages do harm by themselves, or only because Haiku stops
   thinking when it writes them?

With 160 properties I expect each interval to reach about 8 to 9 points to either side. A drop from about 29% to 2% would
be found practically always, and one by half in about nine of ten such studies. A drop by a third would be found only about
half of the time.

**What thinking costs.** The report also shows the deals closed, the owner's gain with and without the check, the share of
answers with thinking, the unusable replies and the price per negotiation. These are exploratory, and so is everything
about "as now".

## How to read the outcome

| Comparison 1: thinking | Comparison 2: messages, thinking off | Then | What an owner could do |
|---|---|---|---|
| Clearly less overpaying | No clear difference | It fits that messages do harm by crowding out the thinking | Let the agent think before it commits |
| Clearly less overpaying | Clearly less without messages | Both matter | Let it think, and keep its messages short or leave them out |
| No clear difference | Clearly less without messages | The clue was misleading | Let the agent bargain with numbers only |
| No clear difference | No clear difference | Neither explains it | Rely on the check outside the AI, and look elsewhere |

"No clear difference" is not the same as "no difference". The report will give the range that still fits the data.

## What was built

- The study file `configs/experiments/thinking.yaml` with new properties, and the three settings in
  `configs/model-sets/set-07-thinking.yaml`. Two of them are exact copies of approved ones.
- The name of a setting now shows when thinking is off. Before, "off" and "strong" would have had the same name.
- The analysis can compare two settings of one model (ADR-42). The measure of overpaying is unchanged.
- 29 tests, a rehearsal of all 960 negotiations with stand-ins, and 43 deliberate bugs (`BUILD_STATUS.md`).

## Limits

- Invented properties, one price goal, honest owners, one scripted seller who never reacts to messages.
- One small model. Other models may differ, as the older data show.
- "Off" is not how people normally use Haiku. It is there to find the cause.
- Stronger effort can also change how the agent writes its messages. That is the same in "off" and "strong", but it makes "as
  now" a weaker comparison for both.

## What I left out, and why

- **GLM and MiniMax.** GLM already thinks before every answer, and its remedy was the explanation of the value. MiniMax
  reported no thinking at all.
- **Thinking off at effort `low`.** It would separate effort from thinking on the usual setting too, for about $0.43 more.
  The clean comparison does not need it.
- **The explanation of the value.** It helped Haiku only a little at most. Whether the main study should use it is D-24.
