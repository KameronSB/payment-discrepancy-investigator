"""A deterministic, conservative parser for common remittance formats."""
import re
from decimal import Decimal

from .periods import interpret
from .policy import eligible

REF = r"(?:INV|PO)-[0-9]+"
MONEY = r"£((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{2})?)"
TO = re.compile(rf"{MONEY}\s+TO\s+({REF})\b")
AFTER = re.compile(rf"\b({REF}):\s*{MONEY}")
RATIO = re.compile(rf"\b([0-9]+)%\s+TO\s+({REF})\b")
REST = re.compile(rf"\bREMAINDER TO ({REF})\b")
ALL = re.compile(
    r"^(?:ALL TO|(?:THE )?(?:ENTIRE|WHOLE) (?:PAYMENT|TRANSFER) (?:IS )?"
    rf"(?:FOR|IN RESPECT OF)(?: YOUR)?(?: PURCHASE ORDER)?) ({REF})\.(?:\s+FOOTER:.*)?$"
)


def parse(text, gross, aliases):
    """Infer target and non-target amounts. Never plug a gap using the invoice due."""
    text = text.strip().upper()
    unknown = (None, None)
    if gross is None:
        return unknown
    if match := ALL.fullmatch(text):
        return (gross, 0) if match[1] in aliases else (0, gross)

    pieces = []
    for amount, ref in TO.findall(text):
        pieces.append((ref, int(Decimal(amount.replace(",", "")) * 100)))
    for ref, amount in AFTER.findall(text):
        pieces.append((ref, int(Decimal(amount.replace(",", "")) * 100)))
    for ratio, ref in RATIO.findall(text):
        value, fraction = divmod(gross * int(ratio), 100)
        if fraction:
            return unknown
        pieces.append((ref, value))
    if not pieces:
        return unknown
    # if match := REST.search(text):
    #     pieces.append((match[1], gross - sum(v for _, v in pieces)))

    remainders = REST.findall(text)

    if len(remainders) > 1:
        return unknown

    if remainders:
        remaining = gross - sum(v for _, v in pieces)

        if remaining < 0:
            return unknown

        pieces.append((remainders[0], remaining))

    # If any unparsed instruction remains, abstain instead of guessing.
    residue = text
    for pattern in (TO, AFTER, RATIO, REST):
        residue = pattern.sub("", residue)
    if residue.strip(" ,.;\n\t"):
        return unknown
    here = sum(v for ref, v in pieces if ref in aliases)
    elsewhere = sum(v for ref, v in pieces if ref not in aliases)
    return here, elsewhere


def select(packet):
    invoice, rows, docs = eligible(packet)
    buyer = invoice["buyer"]
    ledger = [r["id"] for r in rows]
    reports = [r for r in docs if r["kind"] == "report"]
    shares = []
    for note in docs:
        if note["kind"] != "advice":
            continue
        if "periods" in packet.target:
            shares.append({"id": note["id"], "method": interpret(note["text"])})
            continue
        amounts = {line["gross"] for report in reports for line in report["lines"]
                   if line["tx"] == note["tx"] and line["buyer"] == buyer and line["gross"] > 0}
        # With conflicting reports the gross is ambiguous. The verifier will
        # route to review even when both reports are individually plausible.
        gross = next(iter(amounts)) if len(amounts) == 1 else None
        here, other = parse(note["text"], gross, {invoice["invoice"], invoice["po"]})
        shares.append({"id": note["id"], "here": here, "elsewhere": other})
    return {"ledger": ledger, "reports": [r["id"] for r in reports], "shares": shares}