# Payment Discrepancy Investigator

A Python CLI for investigating differences between invoice totals and bank
receipts. A ledger agent and an evidence agent inspect synthetic records.
Python checks the cited sources, currency and arithmetic before returning
an explanation or marking the case unresolved.

## Run the offline demo

```powershell
uv sync --locked
uv run python run.py --case case-01 --interactive --trace
```

At the analyst prompt, enter `/follow P-884` to introduce a settlement
statement. The initial £30 difference can then be traced to a processor fee.
Enter `/quit` to close the investigation.

## Evaluate

```powershell
uv run python evaluate.py --out results/rules-01.jsonl
uv run python evaluate.py --score results/rules-01.jsonl
```

The dataset contains 12 fictional cases and 13 scored stages. Evaluation
checks the final status and exact cited record IDs. It also counts false
resolutions on cases where the evidence is insufficient.

## Run with OpenAI

Copy `.env.example` to `.env`, set `OPENAI_API_KEY`, then run:

```powershell
uv run --env-file .env python run.py --backend openai --mode multi --case case-01 --trace
```

Use `--mode single` to give one agent both catalogues. Use `--interactive`
to add evidence during a case. The PDF parser supports the included
searchable one-page settlement template.