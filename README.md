# Payment Discrepancy Investigator

An invoice is for £1,200, but the bank received £1,170. Does the customer
still owe £30?

This Python CLI investigates payment discrepancies using invoices, bank
receipts, credit notes and settlement statements. It compares a single
OpenAI agent with two specialists working on the same case. The agents
choose which records to open and cite. Python checks the references,
currency and arithmetic behind the final assessment.

## Worked example

In case 01, the investigator finds invoice `INV-1042`, bank receipt `BANK-771`
and a £30 credit note. The amount looks right, but the credit note belongs
to a different invoice. The case stays `unresolved`.

At the analyst prompt, entering `/follow P-884` introduces a settlement PDF.
It links the invoice and receipt and shows £1,200 gross, a £30 processing fee
and £1,170 net. The assessment changes to `processor_fee` and cites
`P-884.pdf#page=1`. In multi-agent mode, only the evidence agent runs again.

## Single agent vs two specialists

I evaluated both configurations on 12 synthetic cases using `gpt-6-luna`,
the same verifier and the same total decision budget. There are 13 scored
stages because case 01 is assessed before and after the analyst supplies
the missing settlement.

| Configuration | Correct outcome and exact source IDs | Execution errors | Record opens | Finish actions | Model decisions |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Python rules baseline](evaluation/runs/rules-01.jsonl) | 13/13 | 0 | 38 | 21 | 0 |
| [Single agent](evaluation/runs/single-03.jsonl) | 13/13 | 0 | 38 | 13 | 51 |
| [Ledger and evidence agents](evaluation/runs/multi-02.jsonl) | 13/13 | 0 | 38 | 21 | 59 |

All three configurations opened 38 records. The two-agent run made eight 
more model calls than the single-agent run, all to finish. The entire eight-decision
difference came from `finish` actions. A specialist makes a model call
to finish even when it has no evidence to cite. In the first stage of
case 01, for example, the evidence agent opens the misleading credit note
and finishes with an empty citation list.

On these cases, the single agent reached the same score with fewer model
decisions. The deterministic rules baseline also scored 13/13 with zero
model calls. The figures above cover one saved run per configuration on
structured, synthetic data. Decision counts measure actions, not token cost.

## Run the offline demo

From the project root, run:

```powershell
uv sync --locked
uv run python run.py --case case-01 --interactive --trace
```

At the `analyst>` prompt, enter `/follow P-884` to add the settlement, then
`/quit` to exit. The offline demo uses the rules backend and requires no API key.

## Reproduce the evaluation

[Read the worked example and benchmark results on my blog](https://www.kameronbains.com/posts/does-it-take-two-ai-agents-to-explain-a-30-payment-discrepancy).

Rescore the two saved OpenAI runs locally:

```powershell
uv run python evaluate.py --score evaluation/runs/single-03.jsonl
uv run python evaluate.py --score evaluation/runs/multi-02.jsonl
```

To run the rules baseline and save its predictions:

```powershell
uv run python evaluate.py --out results/rules-local.jsonl
uv run python evaluate.py --score evaluation/runs/rules-01.jsonl
```

The evaluator checks the final status and exact source IDs against the
[scenario answer key](evaluation/scenarios.json). It also counts false
resolutions on stages where the evidence is insufficient. Use a fresh
output filename for each run.

## Run with OpenAI

Copy `.env.example` to `.env` and set `OPENAI_API_KEY`. To run the
two-agent investigation with analyst steering:

```powershell
uv run --env-file .env python run.py --backend openai --mode multi --case case-01 --interactive --trace
```

Use `--mode single` to give one agent both catalogues. The PDF parser
supports the included searchable, one-page settlement template.

## What changed during development

The first multi-agent run scored 10/13. One agent tried to open two records
in a single turn. Another tried to open a bank reference it had read inside
a credit note, outside its own catalogue. The first failure also prevented
the follow-up stage from starting.

I changed the action schema so each agent could open one of its currently
available records or finish with citations drawn from records it had already
opened. The subsequent multi-agent run completed all 13 stages with the
expected outcomes and source IDs.