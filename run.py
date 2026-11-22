"""Run a payment investigation and accept analyst steering."""
import argparse
import asyncio
import os
import re
import sys
from pathlib import Path

from openai import AsyncOpenAI, OpenAIError

from agents import AgentError, investigate
from ingest import DATA, load_case, read_pdf
from verify import verify


class Investigation:
    def __init__(self, case_id, mode, client, model):
        self.invoice, self.ledger, self.docs = load_case(case_id)
        self.case_id = case_id
        self.mode = mode
        self.client = client
        self.model = model
        self.selections = {}

    async def step(self, extra=None):
        docs = self.docs.copy()
        if extra:
            if extra["id"] in self.ledger or extra["id"] in docs:
                raise ValueError(f"Document ID {extra['id']} is already in this case.")
            docs[extra["id"]] = extra

        if self.mode == "single":
            jobs = [("combined", self.ledger | docs, 6 if extra else 12)]
        elif extra:
            jobs = [("evidence", docs, 6)]
        else:
            jobs = [("ledger", self.ledger, 6), ("evidence", docs, 6)]

        tasks = [
            investigate(
                role, self.invoice, records, self.client, self.model,
                budget, self.selections.get(role),
            )
            for role, records, budget in jobs
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        for result in results:
            if isinstance(result, BaseException):
                raise result

        # Keep the previous case state if any requested agent failed.
        self.docs = docs
        for (role, _, _), selection in zip(jobs, results):
            self.selections[role] = selection

        cited = {
            key
            for selection in self.selections.values()
            for key in selection.cited
        }
        assessment = verify(self.invoice, self.ledger, docs, cited)
        assessment["trace"] = [
            event for selection in results for event in selection.trace
        ]
        return assessment

    def supplement(self, reference):
        if not re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", reference):
            raise ValueError("Use a record reference such as P-884.")

        path = DATA / "supplements" / self.case_id / f"{reference}.pdf"
        if not path.is_file():
            raise ValueError(f"No supplement {reference} in {self.case_id}.")
        return read_pdf(path)


def show(result, trace):
    if trace:
        for event in result["trace"]:
            ids = ", ".join(event["ids"])
            print(f"  {event['role']:9} {event['action']:7} {ids}")

    if "invoice_total" in result:
        print(
            f"{result['currency']} | Invoice {result['invoice_total']} | "
            f"Receipt {result['cash_received']} | "
            f"Difference {result['invoice_minus_receipt']}"
        )

    print(f"{result['status']} | {result['reason']}")
    sources = ", ".join(item["source"] for item in result["sources"])
    print("Sources |", sources or "(none)")


def backend_options(parser):
    parser.add_argument("--mode", choices=["single", "multi"], default="multi")
    parser.add_argument("--backend", choices=["rules", "openai"], default="rules")
    parser.add_argument("--model", default=os.getenv("OPENAI_MODEL", "gpt-6-luna"))


def make_client(backend):
    if backend == "rules":
        return None
    if not os.getenv("OPENAI_API_KEY"):
        raise ValueError("Set OPENAI_API_KEY or pass --env-file .env to uv run.")
    return AsyncOpenAI(timeout=60, max_retries=1)


async def main(args):
    client = make_client(args.backend)
    try:
        case = Investigation(args.case, args.mode, client, args.model)
        show(await case.step(), args.trace)

        if args.follow or args.pdf:
            doc = case.supplement(args.follow) if args.follow else read_pdf(args.pdf)
            show(await case.step(doc), args.trace)

        if args.interactive:
            print("Commands: /follow P-884, /attach <path to PDF>, /quit")
            while True:
                try:
                    command = input("analyst> ").strip()
                except EOFError:
                    break

                if command == "/quit":
                    break

                op, _, value = command.partition(" ")
                value = value.strip().strip('"')
                try:
                    if op == "/follow":
                        doc = case.supplement(value)
                    elif op == "/attach":
                        doc = read_pdf(Path(value))
                    else:
                        print("Choose /follow, /attach or /quit.")
                        continue

                    show(await case.step(doc), args.trace)
                except (ValueError, AgentError, OpenAIError) as exc:
                    print(f"Lead not applied: {exc}", file=sys.stderr)
    finally:
        if client:
            await client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="case-01")
    backend_options(parser)

    lead = parser.add_mutually_exclusive_group()
    lead.add_argument("--pdf", type=Path)
    lead.add_argument("--follow")

    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--trace", action="store_true")

    try:
        asyncio.run(main(parser.parse_args()))
    except (ValueError, AgentError, OpenAIError) as exc:
        parser.exit(1, f"Run failed: {exc}\n")