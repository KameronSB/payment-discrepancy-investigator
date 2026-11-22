"""Read one case and its source records."""
import csv
import json
import re
from decimal import Decimal
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

BASE = {"id", "kind", "invoice_ref", "currency"}
FIELDS = {
    "invoice": {"amount"},
    "receipt": {"amount"},
    "settlement": {"receipt_ref", "gross", "fee", "net"},
    "credit_note": {"receipt_ref", "credit"},
    "remittance": {"receipt_ref", "paid", "outstanding"},
}
MONEY = {"amount", "gross", "fee", "net", "credit", "paid", "outstanding"}
IDENTIFIER = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+)*")


def record(fields, source):
    kind = fields.get("kind")
    if kind not in FIELDS or set(fields) != BASE | FIELDS[kind]:
        raise ValueError(f"{source}: missing or unsupported fields for {kind!r}")

    for key in ("id", "invoice_ref", "receipt_ref"):
        if key in fields and not IDENTIFIER.fullmatch(fields[key]):
            raise ValueError(f"{source}: invalid {key}")

    if not re.fullmatch(r"[A-Z]{3}", fields["currency"]):
        raise ValueError(f"{source}: expected a three-letter currency")

    for key in MONEY & fields.keys():
        if not re.fullmatch(r"(0|[1-9][0-9]{0,11})[.][0-9]{2}", fields[key]):
            raise ValueError(f"{source}: {key} must be an amount such as 12.50")

    if kind == "invoice" and fields["id"] != fields["invoice_ref"]:
        raise ValueError(f"{source}: an invoice must reference itself")

    if kind in {"invoice", "receipt"} and Decimal(fields["amount"]) <= 0:
        raise ValueError(f"{source}: expected a positive {kind} amount")

    return {**fields, "source": source}


def add_record(records, item):
    key = item["id"]
    if key in records:
        raise ValueError(f"Duplicate source ID {key}")
    records[key] = item


def load_case(case_id):
    cases = json.loads((DATA / "cases.json").read_text(encoding="utf-8"))
    if case_id not in cases:
        raise ValueError(f"Unknown case {case_id!r}. Choose from {', '.join(cases)}.")

    ledger = {}
    with (DATA / "ledger.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if row.pop("case_id") == case_id:
                source = f"data/ledger.csv#{row['id']}"
                add_record(ledger, record(row, source))

    documents = {}
    rows = json.loads((DATA / "documents.json").read_text(encoding="utf-8"))
    for row in rows:
        if row.pop("case_id") == case_id:
            source = f"data/documents.json#{row['id']}"
            add_record(documents, record(row, source))

    if ledger.keys() & documents.keys():
        raise ValueError("A document ID collides with a ledger ID")

    return cases[case_id], ledger, documents


def read_pdf(path):
    path = Path(path)
    if path.suffix.lower() != ".pdf":
        raise ValueError("Choose a PDF settlement statement.")

    try:
        reader = PdfReader(path)
        if reader.is_encrypted or len(reader.pages) != 1:
            raise ValueError("Expected one unencrypted page.")
        text = (reader.pages[0].extract_text() or "").strip()
    except (PyPdfError, OSError) as exc:
        raise ValueError(f"Could not open PDF: {exc}") from exc

    if not text:
        raise ValueError("No readable text. Supply a text PDF or use OCR first.")

    fields = {}
    for line in text.splitlines():
        if ":" in line:
            label, value = line.split(":", 1)
            key = label.strip().lower().replace(" ", "_")
            if key in fields:
                raise ValueError(f"Duplicate PDF field: {key}")
            fields[key] = value.strip()

    if fields.get("kind") != "settlement":
        raise ValueError("Expected the labelled settlement template.")

    return record(fields, f"{path.name}#page=1")