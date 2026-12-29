# When the bank balances, who still owes £30?

At 16:00 a merchant has a £1,170 bank receipt. The processor collected £1,200
and kept £30. The buyer wants to clear April first and put the rest against May.
April opened at £330 and May at £900. A £30 credit on April is backdated to
3 June. Is May paid at the 5 June reporting cut-off?

| Case | Credit recorded on 5 June, UTC | Applied to April | Applied to May | May still due |
| --- | --- | ---: | ---: | ---: |
| 43 | 16:00:00 | £300 | £900 | £0 |
| 44 | 16:00:01 | £330 | £870 | £30 |

Under the policy in this benchmark, only postings known by the inclusive
cut-off can be used. The customer's instruction and every cash figure are
identical. A single second changes the answer.

## Reproduce the results

Run from the repository root with Python 3.12. The rules, paired examples,
omission experiment and rescoring use only the standard library.

```powershell
uv run --locked --offline python -m benchmark_v2 --score benchmark_v2/runs/full-01.jsonl
python -m benchmark_v2.cases --case 43
python -m benchmark_v2.cases --case 44
python -m benchmark_v2 --suite pairs
python -m benchmark_v2 --score benchmark_v2/runs/rules-01.jsonl
python -m benchmark_v2 --system rules --out results/v2-rules.jsonl
python -m benchmark_v2.audit_omissions
python -m benchmark_v2 --system rules --seeds 25
```

The original PDF replay and the test suite also need the project's dependencies.

```powershell
uv sync --locked
uv run python -m benchmark_v2.audit_v1
uv run python -m unittest discover -v
```

## Why repeat the experiment?

The [original study](../README.md) scored twelve scenarios at thirteen stages.
Each final run opened all 38 available records. Replaying the saved selections
through the original verifier gave the following results. The last row is a
new control that passes every available record to that same verifier.

| Approach | Exact IDs before verification | Correct status and final IDs | Model decisions |
| --- | ---: | ---: | ---: |
| Rules | 12/13 | 13/13 | 0 |
| One agent | 12/13 | 13/13 | 51 |
| Two agents | 12/13 | 13/13 | 59 |
| Cite everything | 7/13 | 13/13 | 0 |

All three investigators selected CN-130 in case 06. It references BANK-840,
while the receipt is BANK-849. The verifier removed that note. A correct final
answer can hide a selection error. The second benchmark scores both steps.
The original [snapshot](https://github.com/KameronSB/payment-discrepancy-investigator/tree/8fc17c5631dca1fbe1f202b133dc6206ae9654b5),
fixtures, CLI, saved predictions and verifier remain available.

## V2 full comparison

The [saved run](runs/full-01.jsonl) at `bf9fafd` contains one repetition of
seed 0 with `gpt-6-luna` and a 4,096-token output cap per model design per
case. The first replay command regenerates the [summary](runs/full-01.json)
with locked dependencies installed. Smoke tests are excluded.

| System | Strict accuracy | Correct resolutions /41 | Unnecessary reviews | False resolutions /19 | Wrong balances | Both correct /10 pairs | Median / p95 ms | API requests | Input / output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Rules | 51/60 (85%) | 32 | 9 | 0 | 0 | 7 | 0.081 / 0.125 | 0 | 0 / 0 |
| One agent | 51/60 (85%) | 35 | 4 | 1 | 1 | 6 | 2,337.648 / 3,338.436 | 60 | 111,810 / 21,034 |
| Two agents | 50/60 (83.33%) | 34 | 6 | 1 | 0 | 6 | 3,037.762 / 4,590.946 | 120 | 131,225 / 22,860 |
| Rules + one agent (simulation) | 58/60 (96.67%) | 40 | 1 | 0 | 0 | 8 | 0.088 / 2,537.842 | 13 | 24,216 / 4,260 |
| Rules + two agents (simulation) | 57/60 (95%) | 39 | 2 | 0 | 0 | 9 | 0.088 / 3,506.470 | 26 | 28,506 / 4,984 |

For the first three rows, measured latency covers selection and verification
per case. All 180 API requests reported usage and no prediction raised an
execution error. Exact citation
sets scored 60, 55 and 53 out of 60 respectively. Two required reviews per
agent design failed strict scoring despite remaining reviews.

Against the nine rules failures, one agent recovered eight and regressed on
eight other cases. Two agents recovered seven and regressed on eight. The
extra specialist did not improve paired accuracy in this run.

See the [case-by-case analysis](FAILURE_ANALYSIS.md) for omissions, incorrect
interpretations and the three financial errors.

## Retrospective simulations

With locked dependencies installed, run from the repository root. This reads
the full comparison and prints JSON without contacting a model.

```powershell
uv run --locked --offline python -m benchmark_v2.hybrid benchmark_v2/runs/full-01.jsonl
uv run --locked --offline python -m unittest discover -v
```

[The simulation](hybrid.py) replaces the whole plan only for a rules result
of `unclear_advice`, matching case, seed and repetition before grading.
All 47 other decisions stay intact, including 33 and 42. The scorer replays
the plans and checks the complete prediction grid. The 13 routed cases
include four correct rules reviews (16, 28, 39 and 54).

| Fallback | Recovered rules failures | Strict regressions | Still unnecessary reviews |
| --- | --- | --- | --- |
| One agent | 23, 25, 26, 36, 51, 52, 53, 57 | 54 | 58 |
| Two agents | 23, 25, 36, 51, 52, 57, 58 | 54 | 26, 53 |

Both still referred 54 but omitted an applied credit, changing the reason.
One agent passed more cases overall. Two agents passed more complete pairs
because 26 is unpaired and 53 belongs to the already failing 53–54 pair.

Projected requests and tokens sum only the routed call logs. Estimated
latency adds saved rules time to saved model time on routed cases and uses
rules time elsewhere before computing percentiles. Most cases skip the
model, hence the low median. No hybrid end-to-end timing was measured.
Routing was evaluated on the same examples that motivated it. Zero observed
financial errors here does not establish safety on unseen cases.

## Rules baseline

[Replayable predictions](runs/rules-01.jsonl) cover one pass at seed 0.
The breakdown below uses the same cases as the full comparison.

| Measure | First 40 cases | 20 paired cases | All cases |
| --- | ---: | ---: | ---: |
| Strict passes | 36/40 | 15/20 | 51/60 |
| Correct resolutions out of solvable cases | 22/26 | 10/15 | 32/41 |
| Unnecessary referrals | 4 | 5 | 9 |
| False resolutions out of required reviews | 0/14 | 0/5 | 0/19 |
| Wrong balances on resolved, solvable cases | 0 | 0 | 0 |
| Execution errors | 0 | 0 | 0 |

The rules got **both variants right in 7/10 pairs**. All nine misses were
referrals caused by indirect wording, fractions, negation or quoted instructions.
Across 25 shuffled layouts with renamed references, the same nine cases failed.
These are 60 authored examples with repeated trials. They share templates and
were visible during development. Treat this as a diagnostic benchmark.

## What changes in each pair?

[Input packets](cases.py) contain 16–23 records across the full suite. In
each pair exactly one field changes, including after shuffling and masking
IDs. The final column shows the expected May balance for each variant.

| Cases | Change | Expected in order |
| --- | --- | --- |
| 41–42 | April credit applied or only issued. The email says both invoices are covered but gives no priority. | Paid / review |
| 43–44 | Backdated credit recorded at the cut-off or a second later | Paid / £30 due |
| 45–46 | Which invoice takes priority on a £1,100 payment | £100 due / paid |
| 47–48 | The £30 credit names April or May | Paid / £30 overpaid |
| 49–50 | Competing advice is superseded or still approved | £30 due / review |
| 51–52 | Negation reverses the order on a £1,199.99 payment | 1p due / paid |
| 53–54 | The email accepts a quoted split or asks to hold it | £200 due / review |
| 55–56 | Equal deposits have distinct or identical wire references | Paid / review |
| 57–58 | A £300 instalment explicitly excludes May or April | £900 due / £600 due |
| 59–60 | A reserve differs by 1p in a batch with a reversal and a repeated import | Paid / review |

Cases 01–40 include competing settlement reports, unsupported currencies,
withdrawn advice, duplicate bank imports, split settlements, fees, reserves,
full and partial reversals, credit notes and distracting records from another
merchant. For example, case 31 reconciles a £4,775 payout across two wires
after £125 in fees and a £200 hold. Only £2,400 applies to the £2,500 target
invoice. An applied £100 credit clears the balance. In case 32 the credit has
only been issued and £100 remains due.

## What happens if an investigator omits a citation?

[The omission experiment](audit_omissions.py) starts from each correct labelled
plan and removes each required citation once. The underlying records stay
available. It compares checking only selected records with checking the
selection against all eligible metadata before doing the arithmetic.

| Result of a single omission | Selected records only | Completeness check |
| --- | ---: | ---: |
| Resolved despite a required review | 9 | 0 |
| Returned the wrong balance | 16 | 0 |
| Returned the right balance with incomplete support | 24 | 0 |
| Referred for review | 304 | 353 |

For example, dropping one of the two approved instructions in case 50 can
yield either paid or £30 outstanding. The complete file requires review.
The stricter policy also refers 24 incomplete selections that happen to give
the right amount, including missing duplicate imports. The 353 deliberate
omissions measure verifier behaviour. They do not estimate how often a model
omits evidence. The check cannot detect records missing from the input itself,
or a misread instruction that still adds up.

## How to read a prediction

- Every system gets the same underlying packet. Inputs contain synthetic data,
  with opaque row IDs and shuffled lists. Only the evaluator sees the
  [handwritten answer key](gold.json). Each model request is independent.
- [Rules](rules.py) select rows using the same metadata eligibility functions
  as the verifier. Their 60/60 raw citation score reflects that shared design.
  They parse explicit amounts, remainders and percentages, and recognise a
  limited set of two-month instructions. Unrecognised wording goes to review.
- [One model call](agents.py) can inspect the ledger and documents. The
  two-call design first selects a ledger, then passes just those rows with
  the documents to a second specialist. This differs from the original
  parallel search. The new design tests interpretation with full packets.
- For cases 01–40 a plan includes citations and each approved note's split
  between this invoice and other invoices in pence, or two nulls. For 41–60
  it identifies the instruction, even on an unfunded or contradictory note.
  [Python](periods.py) applies credits to their named invoice and calculates
  allocations. Priority clears the first balance up to its outstanding amount
  and sends the remainder to the other invoice. An exclusive instruction can
  overpay. A claim to cover both bills without priority needs an exact total.
- [Verification](policy.py) requires all scoped evidence, including conflicting
  approvals and repeated imports. Each distinct wire counts once. Two rows
  with the same wire and different amounts require review. Signed gross less
  fees and reserve must equal posted cash. The target balance is opening due
  less allocated payments and applied credits. Positive means due, negative
  means overpaid, and null means review. Monetary arithmetic uses integer pence.
- [Strict scoring](score.py) requires exact source IDs, allocations or
  instructions, status, reason and signed balance. Resolved month-end cases
  also require the expected allocation, credit and bank net. Each pair must
  pass both cases within one repetition and layout. Errors count as failures.
  The scorer replays saved plans and rejects missing or duplicate predictions.

These policies cover one synthetic GBP batch. The period exercise assumes
one active target-buyer payment and two open invoices. The initial exercise
allows multiple payments and full reversals. Unsupported FX, partial reversals
and inconsistent totals require review. This tool performs no financial postings.

## Can a model recover the nine missed cases?

The rules refer 13 cases because the advice is unclear. Nine have a recoverable answer and
four need review. The `unclear` subset uses the first layout's rules predictions
alone to choose cases. Run it offline first.

```powershell
python -m benchmark_v2 --suite unclear
```

To test the models, set `OPENAI_API_KEY` and `OPENAI_MODEL` in the ignored
local `.env`. These commands make billable requests. Choose a new filename
per run. With one seed and repetition the diagnostic subset uses up to 39
requests, the paired suite up to 60 and the full comparison up to 180.
The last command below replays saved outputs offline.

```powershell
uv run --env-file .env python -m benchmark_v2 --system all --suite unclear --out results/v2-unclear.jsonl
uv run --env-file .env python -m benchmark_v2 --system all --out results/v2-full.jsonl
uv run python -m benchmark_v2 --score results/v2-full.jsonl
```

Report the diagnostic subset separately. The primary comparison includes all
60 cases so it can also reveal regressions on cases the rules already solve.
The default total output cap is 4,096 tokens per packet for each model design,
shared evenly across the two specialists. Input usage can differ. The runner
logs requests, usage where available, model identity and elapsed time. It
disables automatic retries. Use `--repeat` for repeated trials and `--seeds`
for layout changes. Both options multiply the number of requests. Before
claiming generalisation, freeze the systems and test on unseen document
templates and transaction combinations with independently reviewed labels.
