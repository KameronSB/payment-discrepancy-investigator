"""Reconcile bank cash separately from the buyer’s signed balance."""
from collections import defaultdict

from .periods import split


def scope(row, target):
    # All timestamps in this dataset have the same canonical UTC representation.
    if "as_of" in target and row.get("recorded_at", "") > target["as_of"]:
        return False
    return (row["merchant"] == target["merchant"]
            and row.get("batch", target["batch"]) == target["batch"])


def eligible(packet):
    """Compute mandatory source IDs from metadata alone, with no answer key."""
    target = packet.target
    ledger = [row for row in packet.ledger if scope(row, target)]
    docs = [row for row in packet.documents if scope(row, target)]
    invoices = [row for row in ledger if row["kind"] == "invoice"]
    anchors = [row for row in invoices if row["invoice"] == target["invoice"]]
    if len(anchors) != 1:
        raise ValueError("Expected one target invoice")
    anchor = anchors[0]
    buyer = anchor["buyer"]
    refs = {target["invoice"]}
    if "periods" in target:
        refs.update(row["invoice"] for row in invoices
                    if row["buyer"] == buyer and row.get("period") in target["periods"])

    def required(row):
        match row["kind"]:
            case "invoice":
                return row["buyer"] == buyer and row["invoice"] in refs
            case "bank":
                return row["state"] == "posted"
            case "report":
                return row["state"] == "final"
            case "credit":
                return (row["state"] == "applied" and row["buyer"] == buyer
                        and row["invoice"] in refs)
            case "advice":
                return row["state"] == "approved" and row["buyer"] == buyer
            case _:
                return False

    return anchor, list(filter(required, ledger)), list(filter(required, docs))


def review(reason):
    return {"status": "review", "reason": reason, "due": None}


def reconcile(target, selected, shares):
    """Work only on the scoped records passed by the evidence check."""
    groups = defaultdict(list)
    for row in selected:
        groups[row["kind"]].append(row)
    invoices = groups["invoice"]
    targets = [row for row in invoices if row["invoice"] == target["invoice"]]
    if len(targets) != 1:
        return review("invoice_count")
    invoice = targets[0]
    buyer = invoice["buyer"]
    periods = target.get("periods")
    if periods:
        invoices.sort(key=lambda row: row["period"])
        if [row["period"] for row in invoices] != periods:
            return review("period_count")
    elif len(invoices) != 1:
        return review("invoice_count")
    if any(row["currency"] != "GBP" for row in selected):
        return review("currency")
    if len(groups["report"]) != 1:
        return review("report_count")
    report = groups["report"][0]
    wires = {}
    for row in groups["bank"]:
        if wires.setdefault(row["wire"], row["amount"]) != row["amount"]:
            return review("wire_conflict")
    if not wires:
        return review("no_bank")
    lines = report["lines"]
    net = sum(row["gross"] - row["fee"] for row in lines) - report["reserve_held"]
    if net != sum(wires.values()):
        return review("net_mismatch")

    if len({line["tx"] for line in lines}) != len(lines):
        return review("transaction_conflict")
    charges = {row["tx"]: row for row in lines if row["gross"] > 0}
    reversed_ids = set()
    for line in lines:
        if line["gross"] > 0:
            continue
        key = line.get("reverses")
        original = charges.get(key)
        if (not original or original["buyer"] != line["buyer"]
                or -line["gross"] != original["gross"] or key in reversed_ids):
            return review("reversal")
        reversed_ids.add(key)

    notes = defaultdict(list)
    for row in groups["advice"]:
        notes[row["tx"]].append(row)
    required = {key for key, row in charges.items() if row["buyer"] == buyer}
    if not required or set(notes) != required:
        return review("missing_link")
    if any(len(entries) != 1 for entries in notes.values()):
        return review("conflicting_advice")
    credits = defaultdict(int)
    for row in groups["credit"]:
        credits[row["invoice"]] += row["amount"]
    if periods and (len(required) != 1 or required & reversed_ids):
        return review("unsupported_period_payment")
    applied = 0
    for key in sorted(required):
        item = shares[notes[key][0]["id"]]
        gross = charges[key]["gross"]
        if periods:
            balances = [row["opening_due"] - credits[row["invoice"]] for row in invoices]
            amounts = split(item["method"], gross, balances)
            if isinstance(amounts, str):
                return review(amounts)
            here = amounts[invoices.index(invoice)]
            elsewhere = gross - here
        else:
            here, elsewhere = item["here"], item["elsewhere"]
        if here is None or elsewhere is None:
            return review("unclear_advice")
        if min(here, elsewhere) < 0 or here + elsewhere != gross:
            return review("allocation_mismatch")
        if key not in reversed_ids:
            applied += here

    target_credit = credits[target["invoice"]]
    due = invoice["opening_due"] - applied - target_credit
    status = "paid" if due == 0 else ("outstanding" if due > 0 else "overpaid")
    return {"status": status, "reason": "verified", "due": due, "allocated": applied,
            "credits": target_credit, "net_bank": net}