"""Handwritten, synthetic GBP settlement windows. All numeric money is in pence."""
import random
import re
from dataclasses import dataclass


@dataclass
class Packet:
    target: dict
    ledger: list[dict]
    documents: list[dict]


def charge(tx, gross, fee=0, buyer="C17", *, against=None):
    row = dict(tx=tx, buyer=buyer, gross=gross, fee=fee)
    if against:
        row["reverses"] = against
    return row


def advice(key, tx, text, **fields):
    return {"kind": "advice", "id": key, "state": "approved", "buyer": "C17",
            "tx": tx, "text": text, **fields}


def bank(key, amount, wire="FT-116", **fields):
    return {"kind": "bank", "id": key, "wire": wire, "amount": amount,
            "state": "posted", **fields}


def credit(key, amount, **fields):
    return {"kind": "credit", "id": key, "invoice": "INV-1042", "state": "applied",
            "amount": amount, "buyer": "C17", **fields}


def report(key, lines, hold=0, **fields):
    return {"kind": "report", "id": key, "state": "final", "lines": lines,
            "reserve_held": hold, **fields}


def packet(total, deposits, reports, notes, credits=(), *, periods=False):
    # Row keys are for authoring only. Render fresh opaque IDs before inference.
    target = dict(merchant="M4", batch="P884", invoice="INV-1042")
    ledger = [
        dict(kind="invoice", id="I", invoice="INV-1042", po="PO-819", buyer="C17",
             opening_due=total),
        *deposits, *credits,
        # Similar rows from another legal entity, another invoice and an earlier batch.
        dict(kind="invoice", id="d1", invoice="INV-1042", po="PO-812", buyer="C17",
             opening_due=total, merchant="M8"),
        dict(kind="invoice", id="d2", invoice="INV-1047", po="PO-817", buyer="C17",
             opening_due=total),
        bank("d3", deposits[0]["amount"], "FT-117", batch="P883"),
        bank("d4", deposits[0]["amount"], "FT-118", state="pending"),
        bank("d5", deposits[0]["amount"], "FT-119", merchant="M8"),
        credit("d6", 3000, state="void"),
        credit("d7", 3000, invoice="INV-1047"),
    ]
    if periods:
        # Keep the second invoice and its credits in scope for the account exercise.
        target.update(periods=["2026-04", "2026-05"], as_of="2026-06-05T16:00:00Z")
        ledger[0]["period"] = "2026-05"
        ledger = [r for r in ledger if r["id"] not in {"d2", "d7"}]
        ledger.extend([
            dict(kind="invoice", id="I2", invoice="INV-1047", po="PO-817", buyer="C17",
                 period="2026-04", opening_due=33000),
            dict(kind="invoice", id="d2", invoice="INV-1039", po="PO-813", buyer="C17",
                 period="2026-03", opening_due=33000),
            credit("d7", 3000, invoice="INV-1039"),
            dict(kind="invoice", id="d14", invoice="INV-1049", po="PO-818", buyer="C71",
                 period="2026-04", opening_due=33000),
        ])
    tx = reports[0]["lines"][0]["tx"]
    docs = [
        *reports, *notes,
        report("d8", [charge(tx, total)], state="draft"),
        report("d9", [charge(tx, total)], batch="P883"),
        advice("d10", tx, "All to INV-1042.", state="superseded"),
        advice("d11", tx, "All to INV-1042.", merchant="M8"),
        advice("d12", tx, "All to INV-1042.", batch="P883"),
        advice("d13", tx, "All to INV-1042.", buyer="C71"),
    ]

    def enrich(row):
        defaults = {"merchant": target["merchant"], "currency": "GBP"}
        if row["kind"] in {"credit", "bank", "report", "advice"}:
            defaults["batch"] = target["batch"]
        return {**defaults, **row}

    return Packet(target, list(map(enrich, ledger)), list(map(enrich, docs)))