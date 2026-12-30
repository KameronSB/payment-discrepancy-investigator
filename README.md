# Payment Discrepancy Investigator

An invoice is for £1,200, but the bank received £1,170. Does the customer still owe £30?

This Python CLI investigates payment discrepancies using invoices, bank receipts, credit notes and settlement statements. It compares three ways to choose which records to open and cite: Python rules, a single OpenAI agent, and two agents specialising in ledger records and supporting evidence. All three use the same Python verifier to check references, currency and arithmetic.

[Read the worked example and benchmark results on my blog](https://www.kameronbains.com/posts/does-it-take-two-ai-agents-to-explain-a-30-payment-discrepancy).

## V2 results on 60 synthetic cases

[The second benchmark](benchmark_v2/README.md) tests evidence selection and
allocation as well as the final balance. Ten pairs change one fact each.
In one saved run with `gpt-6-luna`, the single agent recovered eight rules
failures and lost eight other cases. Two agents recovered seven and lost eight.
Both designs reduced unnecessary reviews but each resolved a case that
required review. The single agent also returned one wrong balance.

| System | Strict accuracy | Correct resolutions /41 | Unnecessary reviews | False resolutions /19 | Wrong balances | Both correct /10 pairs | Median / p95 ms | API requests | Input / output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Rules | 51/60 (85%) | 32 | 9 | 0 | 0 | 7 | 0.081 / 0.125 | 0 | 0 / 0 |
| One agent | 51/60 (85%) | 35 | 4 | 1 | 1 | 6 | 2,337.648 / 3,338.436 | 60 | 111,810 / 21,034 |
| Two agents | 50/60 (83.33%) | 34 | 6 | 1 | 0 | 6 | 3,037.762 / 4,590.946 | 120 | 131,225 / 22,860 |
| Rules + one agent (simulation) | 58/60 (96.67%) | 40 | 1 | 0 | 0 | 8 | 0.088 / 2,537.842 | 13 | 24,216 / 4,260 |
| Rules + two agents (simulation) | 57/60 (95%) | 39 | 2 | 0 | 0 | 9 | 0.088 / 3,506.470 | 26 | 28,506 / 4,984 |

[Replay the results offline](benchmark_v2/README.md#reproduce-the-results).
The retrospective simulations reuse saved predictions only when the rules
return `unclear_advice`. Their requests and tokens represent projected usage,
and their per-case latencies are estimates. The first three rows were measured.
These examples were visible during development. See the
[failure analysis](benchmark_v2/FAILURE_ANALYSIS.md) for the financial errors.

## V1 worked example

In case 01, the investigator finds invoice `INV-1042`, bank receipt `BANK-771` and a £30 credit note. The amount looks right, but the credit note belongs to invoice `INV-1038`. The case stays `unresolved`.

At the analyst prompt, entering `/follow P-884` introduces a settlement PDF. It links the invoice and receipt and shows a gross payment of £1,200, a £30 processing fee and a net receipt of £1,170. The customer paid in full. The assessment changes to `processor_fee` and cites `P-884.pdf#page=1`. In multi-agent mode, only the evidence agent runs again.

## V1 Python rules vs one agent vs two specialists

I evaluated all three configurations on 12 synthetic cases. There are 13 scored stages because case 01 is assessed before and after the analyst supplies the settlement. Both OpenAI configurations used `gpt-6-luna` with the same total decision budget.

| Configuration | Correct outcome and exact source IDs | Execution errors | Record opens | Finish actions | Model decisions |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Python rules baseline](evaluation/runs/rules-01.jsonl) | 13/13 | 0 | 38 | 21 | 0 |
| [Single agent](evaluation/runs/single-03.jsonl) | 13/13 | 0 | 38 | 13 | 51 |
| [Ledger and evidence agents](evaluation/runs/multi-02.jsonl) | 13/13 | 0 | 38 | 21 | 59 |

All three configurations opened 38 records. The two-agent run made eight more model calls than the single-agent run, all for `finish` actions. In the first stage of case 01, for example, the ledger agent finishes with the invoice and receipt. The evidence agent makes a separate call to finish with an empty citation list after checking the misleading credit note.

The rules baseline chose its `open` and `finish` actions in Python, so it completed all 13 stages with zero model calls. For these structured records, I’d use the rules baseline. The table covers one saved run per configuration. Token usage and cost were not measured.

## Run the offline demo

From the project root:

```powershell
uv sync --locked
uv run python run.py --case case-01 --interactive --trace
```

At the `analyst>` prompt, enter `/follow P-884` to add the settlement, then `/quit` to exit. The offline demo uses the rules backend and requires no API key.

## Reproduce the evaluation

To check the three committed runs against the [scenario answer key](evaluation/scenarios.json), run:

```powershell
uv run python evaluate.py --score evaluation/runs/rules-01.jsonl
uv run python evaluate.py --score evaluation/runs/single-03.jsonl
uv run python evaluate.py --score evaluation/runs/multi-02.jsonl
```

Rescoring reads the saved predictions without making API calls. A stage passes when both the final status and the exact cited record IDs match the answer key. The evaluator also counts false resolutions on stages where the evidence is insufficient.

To run the Python baseline again and save fresh predictions:

```powershell
uv run python evaluate.py --backend rules --mode multi --out results/rules-local.jsonl
```

This command also prints the score. Use a fresh output filename for each run.

## Run with OpenAI

Copy `.env.example` to `.env` and set `OPENAI_API_KEY`. To run the two-agent investigation with analyst steering:

```powershell
uv run --env-file .env python run.py --backend openai --mode multi --case case-01 --interactive --trace
```

Use `--mode single` to give one agent access to both catalogues. The PDF parser supports the included searchable, one-page settlement template.

## What changed during development

The [first multi-agent run](evaluation/runs/multi-01.jsonl) scored 10/13. The ledger agent tried to open two records in one turn. The evidence agent tried to open a bank reference it had read inside a credit note, outside its own catalogue. The first failure also prevented the follow-up stage from starting.

I changed the action schema so each agent could open one unread record from its current catalogue or finish with citations drawn from records it had already opened. The next multi-agent run completed all 13 stages with the expected outcomes and source IDs.