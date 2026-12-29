# V2 failure analysis

The [full run](runs/full-01.jsonl) contains 28 strict failures across 20
distinct cases. The tables cover every failure. Compare the saved plans and
per-call selections with the [labels](gold.json) using seed 0. Row letters
below are the stable keys from the labels. A review has no numerical balance,
so a monetary error can only be calculated where both balances are known.

## Three financial errors on two cases

| Case | System | Expected | Verified prediction | Financial difference |
| --- | --- | --- | --- | --- |
| 42 | One agent | Review, `total_mismatch` | May paid | £30 funding gap, May balance unknown |
| 42 | Two agents | Review, `total_mismatch` | May paid | Same £30 gap |
| 33 | One agent | £100 due | £1,300 due | £1,200 overstated |

### 42 · The order of mention does not establish priority

Both plans cited May R57831, April R61193, bank R14307, report R80413 and
advice R79809. The £30 credit was issued only, so both correctly excluded it.
The advice says “This covers the May invoice and what was left of April after
the credit.” The £1,200 gross reconciles to £1,170 cash after the £30 fee.
It cannot clear £330 plus £900. The correct method, `both_in_full`, requires
an exact total.

Both the combined call and the evidence specialist returned `newer_first`.
That method puts £900 against May and £300 against April, leaving the entire
shortfall in April. The verifier accepts this arithmetic. The message gives
no such priority. Mention order is a possible explanation for the choice.
The two-agent handoff contained all required ledger rows.

In **41**, both designs also chose `newer_first` with complete evidence,
including applied credit R97557. April then needs only £300. Both methods
give £900 to May and £0 due, so only strict instruction scoring catches
the error. Rules returned `both_in_full` in both variants.

### 33 · A balanced split can still charge the wrong invoice

The combined call selected invoice R95132 (INV-9521, PO-4776), bank rows
R92733, R81544 and R26655, applied credit R55960, final report R15237 and
all three notes below. The repeated £3,000 wire counts once alongside £1,775.
The £4,775 net is correct. Splits show target / elsewhere in pounds.

| Advice | Expected | Both model plans | Effect |
| --- | ---: | ---: | --- |
| A R44655 | 1,200 / 300 | 0 / 1,500 | Lost the remainder assigned to PO-4776 |
| D R52805 | 900 / 0 | 900 / 0 | Fully reversed, contributes zero |
| H R66673 | 1,100 / 500 | 1,100 / 500 | Correct |

A directs £300 to INV-7446 and the remainder to PO-4776. The single agent
had the PO link. Its split still sums to £1,500, so the verifier calculated
£2,500 − £1,100 − £100 credit = £1,300 due. Rules applied £2,300 and
returned £100 due. The **two-agent** ledger call omitted R95132, removing
the PO link from the handoff. Its evidence call made the same split error,
but completeness forced review. Missing context could explain that split.
The single-agent result shows the same mistake can occur with full context.

## Nine rules referrals

Rules selected every required row. Each failure was an `unclear_advice`
review with a null split or `unclear` method. Both models supplied the
expected interpretations below, even where their ledger selections failed.
Amounts for 23–36 are target / elsewhere in pounds.

| Case | Advice and expected interpretation | Expected target | One agent | Two agents |
| --- | --- | ---: | --- | --- |
| 23 | A, balance after £29.99 elsewhere, 1,170.01 / 29.99 | £29.99 due | Pass | Pass |
| 25 | A, nothing here, 0 / 1,200 | £1,200 due | Pass | Pass |
| 26 | A, two thirds here, 800 / 400 | £400 due | Pass | Missing invoice |
| 36 | H, three quarters here, 1,200 / 400. A and D as expected in 33 | Paid | Pass | Pass |
| 51 | A, reject May first, `older_first` | 1p due | Pass | Pass |
| 52 | A, reject April first, `newer_first` | Paid | Pass | Pass |
| 53 | A, accept quoted `older_first` | £200 due | Pass | Missing credit |
| 57 | A, exclude May, `older_only` | £900 due | Pass | Pass |
| 58 | A, exclude April, `newer_only` | £600 due | Missing credit | Pass |

The rules recognise a limited grammar. Indirect remainders, fractions,
negation and acceptance of quoted prose fall outside it. The agents recovered
eight and seven cases respectively. Both lost eight other strict passes.

## Remaining agent failures

Every omission below produced `incomplete_evidence`. Each plan cited all
other required rows, including report S and advice A. I is the target
invoice, I2 the other period, B and E bank rows and C an applied £30 credit.
For two agents the omission is visible in the ledger call before handoff.
The advice interpretations in this table are correct.

| Case | System | Selected ledger | Missing | Interpretation | Expected → actual |
| --- | --- | --- | --- | --- | --- |
| 13 | One | B E | I | £1,170 / £830 | £30 due → review |
| 14 | One | B E C | I | £0 / £2,000 | £1,170 due → review |
| 15 | Two | B E | I | £1,300 / £700 | £100 overpaid → review |
| 26 | Two | B | I | £800 / £400 | £400 due → review |
| 45 | One | I I2 B | C | older_first | £100 due → review |
| 49 | Two | I I2 B | C | older_first | £30 due → review |
| 53 | Two | I I2 B | C | older_first | £200 due → review |
| 54 | Both | I I2 B | C | unclear | Review → review, wrong reason |
| 55 | Two | I I2 B E | C | newer_first | Paid → review |
| 58 | One | I I2 B | C | newer_only | £600 due → review |

In **54** the sender suspends the quoted proposal. The expected reason is
`unclear_advice`. Completeness takes precedence even though the credit is
against April. In **21** both systems selected I, B, S and A and correctly
referred for `currency` because S is in USD. Both returned two nulls instead
of assigning all 120,000 minor units to INV-6558 and zero elsewhere.
This is a strict allocation failure with no incorrect posting.

## Engineering priorities

1. Keep deterministic eligibility and completeness checks. Test giving the
   model only the interpretation task with explicit invoice and PO links.
   This would change the inputs and needs a fresh evaluation.
2. Test a priority check that requires explicit supporting wording and a
   check that reconciles named amounts and PO remainders against each note.
   Include 41–42 and 33 as regression tests. Require review on disagreement.
3. Freeze routing before testing unseen templates. Include ambiguous advice,
   reversals and repeated wires. Track false resolutions separately from
   review volume and measure end-to-end latency across repeated runs.

The logs establish selections, handoffs and verifier decisions. They cannot
establish why a model omitted a row or chose a particular reading. These
synthetic cases measure failure modes in one run, not production error rates.
