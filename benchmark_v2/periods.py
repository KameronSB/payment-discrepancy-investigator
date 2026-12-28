"""Allocation policy for two invoices and one buyer payment, in integer pence."""
import re

METHODS = ("both_in_full", "older_first", "newer_first", "older_only", "newer_only", "unclear")


def interpret(text):
    """Conservative rules for explicit priorities and full-balance instructions.

    Refuse to infer priority from the order of mentions. This parser deliberately
    requires a complete instruction. Quoted and negated prose can need a reviewer.
    """
    text = " ".join(text.lower().split()).rstrip(".")
    first = r"(?:clear|pay|settle) (april|may|the (?:older|newer) invoice) first"
    rest = r"[.,] (?:put|apply) the (?:rest|remainder) (?:against|to) (april|may|the (?:older|newer) one)"
    if match := re.fullmatch(first + rest, text):
        older = match[1] in {"april", "the older invoice"}
        if older != (match[2] in {"april", "the older one"}):
            return "older_first" if older else "newer_first"
    if match := re.fullmatch(r"(?:all to|pay only) (april|may)", text):
        return "older_only" if match[1] == "april" else "newer_only"
    if re.fullmatch(r"(?:this covers|pay|settle) (?:the )?(?:may|april) invoice and "
                    r"what (?:was|is) left of (?:april|may) after the credit", text):
        if text.count("april") == text.count("may") == 1:
            return "both_in_full"
    return "unclear"


def split(method, gross, balances):
    """Return amounts for the older and newer invoices, or a review reason."""
    older, newer = balances
    if min(balances) < 0:
        return "credit_exceeds_opening"
    match method:
        case "both_in_full":
            if gross != older + newer:
                return "total_mismatch"
            return older, newer
        case "older_first":
            amount = min(gross, older)
            return amount, gross - amount
        case "newer_first":
            amount = min(gross, newer)
            return gross - amount, amount
        case "older_only":
            return gross, 0
        case "newer_only":
            return 0, gross
        case "unclear":
            return "unclear_advice"
        case _:
            raise ValueError("Unknown allocation method")