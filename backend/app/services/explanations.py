"""Deterministic analyst guidance from recorded control inputs, never LLM reasoning."""

import json
from decimal import Decimal


def usd(value):
    if value is None:
        return "not available"
    return "$" + format(Decimal(str(value)) / 100, ",.2f")


def display(value):
    if value is None:
        return "Not available"
    if isinstance(value, list):
        return ", ".join(str(v).replace("_", " ").title() for v in value) or "None"
    if isinstance(value, dict):
        return json.dumps(value, sort_keys=True)
    return str(value)


def explain(control, po_id=None):
    code = control["code"]
    expected = control.get("expected")
    actual = control.get("actual")
    title = code.replace("_", " ").capitalize()
    what = control["explanation"]
    why = "This control protects financial accuracy and keeps unsupported invoices out of approval."
    action = "Compare the extracted values with the original document, correct any supported errors with a reason, and revalidate."
    money = code in (
        "PO_BALANCE_EXCEEDED",
        "AMOUNT_TOLERANCE",
        "TOTAL_ARITHMETIC",
        "LINE_TOTAL",
        "NON_PO_AUTHORIZED_AMOUNT",
    ) or code.startswith("CATEGORY_LIMIT_")
    if code == "PO_BALANCE_EXCEEDED":
        title = "Insufficient purchase order balance"
        what = f"The invoice requests {usd(actual)}, but only {usd(expected)} remains available on {po_id or 'the purchase order'}."
        if actual is not None and expected is not None and actual > expected:
            what += f" Approval would exceed authorization by {usd(actual - expected)}."
        why = "Only approved allocations consume the PO; the original authorized total is not the current available balance."
        action = "Request additional procurement authorization or ask the supplier for a corrected invoice. A PO amendment must be recorded before approval."
    elif code == "UNAUTHORIZED_CHARGE":
        title = "Charge outside PO authorization"
        what = f"The invoice includes {display(actual)}; the PO authorizes {display(expected)}."
        why = (
            "Passing total amount tolerance does not authorize extra charge categories."
        )
        action = "Ask procurement to confirm authorization or ask the supplier to correct the specific line. Do not approve until independent charge controls pass."
    elif (
        code.startswith("CATEGORY_LIMIT_")
        or code.startswith("PO_QUANTITY_")
        or code.startswith("PO_UNIT_PRICE_")
    ):
        title = "Line exceeds its authorization"
        why = "Line quantities, prices and cumulative category amounts must remain authorized independently of the total."
        action = "Inspect prior allocations and the highlighted charge. Obtain a PO amendment or a supplier correction."
    elif "DUPLICATE" in code:
        title = "Existing invoice obligation detected"
        what = (
            "The exact PDF hash matches an existing obligation."
            if code == "EXACT_DOCUMENT_DUPLICATE"
            else "Buying entity, matched supplier and normalized invoice number match an existing obligation."
        )
        why = "A document layout change cannot create another payable for the same business invoice. A failed technical attempt alone is not a confirmed duplicate."
        action = "Open the original invoice and inspect its status, amount and history. Retry the original if it failed technically; do not approve a confirmed duplicate."
    elif "REVISION" in code:
        title = "Possible corrected invoice or revision"
        action = "Compare the original and new amounts with the supplier. Resolve the revision explicitly; do not create a second payable obligation."
    elif code in ("PO_REFERENCE_MISSING", "PO_NOT_FOUND"):
        title = "Purchase order needs confirmation"
        what = "No applicable purchase order reference has been confirmed."
        why = "Missing a reference differs from a genuine expense that was never covered by a PO."
        action = "Inspect ranked candidates and confirm the correct PO with a review reason. If none applies, submit a supported emergency Non-PO expense for separate manager authorization."
    elif code.startswith("VENDOR"):
        title = "Supplier requires attention"
        why = "Only an approved, unambiguous supplier identity may proceed; suspended and inactive suppliers remain blocked."
        action = "Verify the legal supplier name and approved master record. Seek supplier-management clarification; a fuzzy suggestion is not approval."
    elif code == "AMOUNT_TOLERANCE":
        title = "Final amount differs from remaining authorization"
        why = "Both the percentage and absolute variance conditions must pass; a passing tolerance still cannot increase PO authorization."
        action = "Reconcile the final amount with the supplier or request procurement authorization. Confirm whether this is legitimately a partial invoice."
    elif (
        code.startswith("REQUIRED_")
        or code.startswith("SOURCE_")
        or code == "EXTRACTION_WARNING"
    ):
        title = "Extracted information needs verification"
        why = "Schema-valid AI output can still omit or misread facts. No confidence score substitutes for source evidence."
        action = "Inspect the original PDF beside the editable fields. Correct only source-supported values and record why; request supplier clarification if information is absent."
    elif code.startswith("NON_PO"):
        title = {
            "NON_PO_MANAGER_AUTHORIZATION": "Manager authorization required",
            "NON_PO_AUTHORIZATION_CURRENT": "Authorization no longer matches the invoice",
            "NON_PO_EVIDENCE": "Supporting evidence required",
            "NON_PO_AUTHORIZED_AMOUNT": "Expense exceeds manager authorization",
        }.get(code, "Non-PO expense requires review")
        why = "A Non-PO expense must have a documented business purpose, evidence and independent authorization tied to its exact contents."
        action = "Complete the Non-PO panel, attach a work order or service record, and submit it. Switch to the clearly simulated manager role to authorize; changed fields require resubmission."
    elif code in ("CURRENCY_MISMATCH", "SUPPORTED_CURRENCY"):
        action = "Obtain a USD invoice matching the authorization. Currency conversion is outside this MVP."
    elif (
        "ARITHMETIC" in code
        or code.startswith("LINE_")
        or code in ("TAX_CONVENTION", "POSITIVE_AMOUNT")
    ):
        why = "Line amounts, quantities, subtotal and tax must reconcile exactly within the recorded rounding tolerance."
        action = "Check the amounts against the source. Correct extraction errors with a reason or request a corrected supplier invoice."
    expected_display = usd(expected) if money else display(expected)
    actual_display = usd(actual) if money else display(actual)
    if expected is None:
        expected_display = {
            "VENDOR_STATUS": "APPROVED",
            "VENDOR_MATCH": "One exact legal-name or known-alias match",
            "VENDOR_NOT_FOUND": "One approved supplier master match",
            "VENDOR_AMBIGUOUS": "One unambiguous supplier identity",
            "PO_REFERENCE_MISSING": "A confirmed applicable PO, or authorized Non-PO review",
            "PO_NOT_FOUND": "An existing applicable purchase order",
            "PO_ENTITY": "US-LOGISTICS",
            "PO_OPEN": "OPEN",
            "PARTIAL_ALLOWED": "PO permission for partial invoicing",
            "INVOICE_DATE": "A valid calendar date in YYYY-MM-DD format",
            "POSITIVE_AMOUNT": "Positive total, exactly representable in cents",
            "TAX_CONVENTION": "Subtotal plus separately stated nonnegative tax",
            "NON_PO_REFERENCE": "Explicit confirmation that no existing PO applies",
            "NON_PO_JUSTIFICATION": "20+ character justification and 3+ character asset/shipment/work-order reference",
            "NON_PO_FINAL_ONLY": "FINAL invoice",
            "NON_PO_AUTHORIZATION_CURRENT": "Authorization for the current invoice contents",
        }.get(code, "The recorded policy requirements described above")
        if code.startswith("REQUIRED_"):
            expected_display = "A readable source-supported value"
        if code.startswith("SOURCE_"):
            expected_display = "Extracted value present in the source document"
    return {
        **control,
        "title": title,
        "what_went_wrong": what,
        "why_it_matters": why,
        "recommended_action": action,
        "expected_display": expected_display,
        "actual_display": actual_display,
    }


def explain_result(result):
    if not result:
        return result
    return {
        **result,
        "checks": [explain(c, result.get("po_id")) for c in result["checks"]],
    }
