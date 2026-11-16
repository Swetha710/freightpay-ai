"""Resolve only known missing-PO notes after explicit, persisted resolution.

No generic warning waiver: ambiguous totals, tax structures, currency and unknown
notes remain review exceptions. Original model warnings are never edited.
"""

import re
from ..models import NonPOReview
from .controls import check
from .non_po import fingerprint

MISSING_PO_NOTES = {
    "po number not found on the document",
    "po number not found in the document",
    "po number not found",
    "po reference is missing",
    "missing po reference",
    "missing po number",
    "no po number provided",
    "no po reference provided",
    "no purchase order number provided",
    "purchase order number is missing",
    "purchase order number not found",
    "purchase order reference is missing",
    "no purchase order reference found",
}


def is_missing_po_note(warning):
    normalized = re.sub(r"[^a-z0-9]+", " ", warning.casefold()).strip()
    if normalized in MISSING_PO_NOTES:
        return True
    noun = r"(?:po|purchase order)(?: (?:number|reference))?"
    location = r"(?: (?:in|on) (?:the )?(?:document|invoice))?"
    # Match only a complete missing-reference proposition, never a substring
    # inside a warning that also mentions uncertain money or tax.
    patterns = (
        rf"(?:the )?{noun}(?: (?:is|was))? (?:missing|not (?:found|present|provided|stated|specified)){location}",
        rf"no {noun}(?: (?:was|is))?(?: (?:found|provided|stated|specified|present))?{location}",
        rf"(?:the )?(?:invoice|document) does not (?:contain|state|specify|provide) (?:a |any )?{noun}",
    )
    return any(re.fullmatch(pattern, normalized) is not None for pattern in patterns)


def warning_check(session, invoice, data):
    warnings = data.get("warnings") or []
    if not warnings:
        return None
    confirmed_po = bool(
        invoice.po_id
        and data.get("po_number")
        and invoice.corrections.get("po_number") == data["po_number"]
    )
    request = session.get(NonPOReview, invoice.id)
    authorized_non_po = bool(
        request
        and request.status == "AUTHORIZED"
        and request.confirmed_no_po
        and request.fingerprint == fingerprint(data)
        and not data.get("po_number")
    )
    resolved = []
    informational = []
    unresolved = []
    for warning in warnings:
        if (
            warning.strip()
            == "Quantity and unit price were not provided for the line item."
            and data.get("lines")
            and all(
                line.get("quantity") is None
                and line.get("unit_price") is None
                and line.get("amount") is not None
                for line in data["lines"]
            )
        ):
            # Optional fields: amount/arithmetic/category controls still run.
            informational.append(warning)
        elif is_missing_po_note(warning) and (confirmed_po or authorized_non_po):
            resolved.append(warning)
        else:
            unresolved.append(warning)
    return check(
        "EXTRACTION_WARNING",
        not unresolved,
        "Remaining extraction ambiguity requires source verification."
        if unresolved
        else "No unresolved ambiguity remains; optional field notes and resolved missing-PO notes are retained as evidence.",
        expected="No unresolved extraction warnings",
        actual=unresolved,
        evidence={
            "warnings": warnings,
            "resolved_missing_po_notes": resolved,
            "informational_optional_field_notes": informational,
            "unresolved_warnings": unresolved,
            "resolution": "EXPLICIT_PO_CONFIRMATION"
            if confirmed_po
            else "AUTHORIZED_NON_PO_REVIEW"
            if authorized_non_po
            else None,
        },
    )
