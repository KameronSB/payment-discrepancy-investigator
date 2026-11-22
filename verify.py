"""Verify one invoice against one receipt and its supporting evidence."""
from decimal import Decimal


def explanation(doc, total, cash):
    kind = doc["kind"]

    if kind == "settlement":
        gross = Decimal(doc["gross"])
        fee = Decimal(doc["fee"])
        net = Decimal(doc["net"])
        if gross == total and net == cash and fee > 0 and gross - fee == net:
            return "processor_fee", f"Gross {gross} less fee {fee} equals net receipt {net}."

    if kind == "credit_note":
        credit = Decimal(doc["credit"])
        if credit > 0 and total - credit == cash:
            return "credit_note", f"Invoice {total} less applied credit {credit} equals receipt {cash}."

    if kind == "remittance":
        paid = Decimal(doc["paid"])
        due = Decimal(doc["outstanding"])
        if paid == cash and due > 0 and paid + due == total:
            return "partial_payment", f"The remittance confirms {paid} paid and {due} outstanding."

    return None


def verify(invoice_ref, ledger, docs, cited):
    sources = []
    result = {"invoice_ref": invoice_ref, "sources": sources}

    def finish(reason, status="unresolved"):
        return {**result, "status": status, "reason": reason}

    def cite(row):
        sources.append({"id": row["id"], "source": row["source"]})

    invoice = ledger.get(invoice_ref)
    if not invoice or invoice["kind"] != "invoice" or invoice_ref not in cited:
        return finish("The target invoice is missing or uncited.")
    cite(invoice)

    receipts = [
        row for row in ledger.values()
        if row["kind"] == "receipt" and row["invoice_ref"] == invoice_ref
    ]
    if len(receipts) != 1:
        for candidate in receipts:
            if candidate["id"] in cited:
                cite(candidate)
        return finish(f"Found {len(receipts)} linked receipts. This workflow requires exactly one.")

    receipt = receipts[0]
    if receipt["id"] not in cited:
        return finish("The linked receipt was not cited.")
    cite(receipt)

    if invoice["currency"] != receipt["currency"]:
        return finish("Invoice and receipt use different currencies.")

    total = Decimal(invoice["amount"])
    cash = Decimal(receipt["amount"])
    result.update(
        currency=invoice["currency"],
        invoice_total=str(total),
        cash_received=str(cash),
        invoice_minus_receipt=str(total - cash),
    )

    linked = [
        doc for doc in docs.values()
        if doc["invoice_ref"] == invoice_ref and doc["receipt_ref"] == receipt["id"]
    ]
    if not linked:
        if cash == total:
            return finish("The receipt references this invoice and matches its amount.", "matched")
        return finish("The cash difference has no linked supporting document.")

    if len(linked) > 1:
        for candidate in linked:
            if candidate["id"] in cited:
                cite(candidate)
        ids = ", ".join(doc["id"] for doc in linked)
        return finish(f"Multiple documents claim the same invoice and receipt. Review {ids}.")

    doc = linked[0]
    if doc["id"] not in cited:
        return finish(f"The linked document {doc['id']} was not cited.")
    cite(doc)

    if doc["currency"] != invoice["currency"]:
        return finish("The supporting document uses a different currency.")

    finding = explanation(doc, total, cash)
    if finding is None:
        return finish("The linked document does not reconcile with the invoice and receipt.")

    status, reason = finding
    return finish(reason, status)