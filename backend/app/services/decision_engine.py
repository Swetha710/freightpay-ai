from sqlalchemy import select, func
from ..models import Vendor, PO, POLine, InvoiceLine, Allocation, Document
from .controls import (
    minor,
    normalize_number,
    validate_invoice,
    match_vendor,
    check,
    policy_checks,
    rank_candidates,
    decision,
)
from .non_po import non_po_checks
from .extraction_warnings import warning_check
from .duplicate_detection import exact_invoice, business_invoice, allocated


def safe_minor(value):
    try:
        return minor(value)
    except (ValueError, ArithmeticError):
        return None


def balance(session, po):
    used = session.scalar(
        select(func.coalesce(func.sum(Allocation.amount_minor), 0)).where(
            Allocation.po_id == po.id, Allocation.status == "ACTIVE"
        )
    )
    return po.authorized_minor - used


def evaluate(session, invoice, data, policy, track=None):
    def start(name):
        if track:
            track("start", name, [])

    def end(name, results):
        if track:
            track("end", name, results)

    start("Invoice validation")
    checks = validate_invoice(data, policy.arithmetic_minor)
    end("Invoice validation", checks[:])
    offset = len(checks)
    start("Vendor validation")
    vendor, vendor_check = match_vendor(
        data.get("vendor_name"), session.scalars(select(Vendor)).all()
    )
    checks.append(vendor_check)
    invoice.vendor_id = vendor.id if vendor else None
    if vendor:
        checks.append(
            check(
                "VENDOR_STATUS",
                vendor.status == "APPROVED",
                "Only active approved suppliers may proceed.",
                actual=vendor.status,
                blocking=vendor.status in ("SUSPENDED", "INACTIVE"),
            )
        )
    end("Vendor validation", checks[offset:])
    offset = len(checks)
    start("Duplicate detection")
    number = normalize_number(data.get("invoice_number"))
    invoice.number, invoice.normalized_number = data.get("invoice_number"), number
    invoice.date, invoice.currency = data.get("invoice_date"), data.get("currency")
    invoice.total_minor, invoice.subtotal_minor, invoice.tax_minor = (
        safe_minor(data.get(key)) for key in ("total", "subtotal", "tax")
    )
    original = None
    if invoice.document_id:
        doc = session.get(Document, invoice.document_id)
        original = exact_invoice(
            session, doc.sha256, invoice.entity, exclude_invoice_id=invoice.id
        )
        if original:
            confirmed = (
                original.lifecycle == "APPROVED"
                or allocated(session, original)
                or (original.decision is not None and original.lifecycle != "FAILED")
            )
            checks.append(
                check(
                    "EXACT_DOCUMENT_DUPLICATE"
                    if confirmed
                    else "FAILED_DOCUMENT_HISTORY",
                    not confirmed,
                    "Identical document represents an existing obligation."
                    if confirmed
                    else "Retry the original invoice identity; a technical failure is not a confirmed financial duplicate.",
                    blocking=confirmed,
                    evidence={
                        "invoice_id": original.id,
                        "status": original.lifecycle,
                        "amount_minor": original.total_minor,
                        "created_at": original.created_at,
                    },
                )
            )
            if not confirmed:
                # Failed technical records are history, not financial obligations.
                original = None
    key = f"{invoice.entity}|{vendor.id}|{number}" if vendor and number else None
    business_original = business_invoice(session, key, invoice.id)
    if business_original:
        original = business_original
        revision = original.total_minor != invoice.total_minor
        failed_technical = original.lifecycle == "FAILED" and not allocated(
            session, original
        )
        rejected = original.lifecycle in ("REJECTED", "PENDING") or failed_technical
        code = (
            "EXISTING_INVOICE_RETRY"
            if failed_technical
            else "POSSIBLE_INVOICE_REVISION"
            if revision or rejected
            else "DUPLICATE_INVOICE"
        )
        checks.append(
            check(
                code,
                False,
                "Existing business invoice identity; inspect original before proceeding.",
                blocking=not revision and not rejected,
                evidence={
                    "invoice_id": original.id,
                    "status": original.lifecycle,
                    "amount_minor": original.total_minor,
                    "created_at": original.created_at,
                },
            )
        )
    elif not original:
        checks.append(
            check(
                "DUPLICATE_INVOICE",
                True,
                "No existing business or document duplicate found.",
            )
        )
    invoice.original_invoice_id = original.id if original else None
    # Duplicates are separate submission records, never independent obligations.
    invoice.canonical_key = key if not original else None
    end("Duplicate detection", checks[offset:])
    offset = len(checks)
    start("PO matching")
    non_po = non_po_checks(session, invoice, data)
    po_number = data.get("po_number")
    po = (
        session.get(PO, po_number.strip().upper())
        if po_number and non_po is None
        else None
    )
    candidates = []
    invoice.po_id = po.id if po else None
    if non_po is not None:
        checks.append(
            check(
                "NON_PO_REVIEW_PATH",
                True,
                "Expense follows explicit Non-PO review; no purchase order is invented.",
            )
        )
        remaining = None
        end("PO matching", checks[offset:])
        offset = len(checks)
        start("Financial policy")
        checks.extend(non_po)
    elif po is None:
        checks.append(
            check(
                "PO_NOT_FOUND" if po_number else "PO_REFERENCE_MISSING",
                False,
                "Confirm a purchase order before approval.",
                actual=po_number,
            )
        )
        if vendor:
            pos = session.scalars(select(PO).where(PO.vendor_id == vendor.id)).all()
            lines_by_po = {
                p.id: session.scalars(select(POLine).where(POLine.po_id == p.id)).all()
                for p in pos
            }
            candidates = (
                rank_candidates(
                    data, pos, {p.id: balance(session, p) for p in pos}, lines_by_po
                )
                if invoice.total_minor is not None
                else []
            )
        remaining = None
        end("PO matching", checks[offset:])
        offset = len(checks)
        start("Financial policy")
        checks.append(
            check(
                "FINANCIAL_PREREQUISITE",
                True,
                "PO financial controls skipped until a PO is confirmed.",
                skipped=True,
            )
        )
    else:
        checks.append(
            check("PO_MATCH", True, "Exact PO reference found.", actual=po.id)
        )
        end("PO matching", checks[offset:])
        offset = len(checks)
        start("Financial policy")
        remaining = balance(session, po)
        lines = session.scalars(select(POLine).where(POLine.po_id == po.id)).all()
        allocations = session.scalars(
            select(Allocation).where(
                Allocation.po_id == po.id,
                Allocation.status == "ACTIVE",
                Allocation.invoice_id != invoice.id,
            )
        ).all()
        used, quantities = {}, {}
        from decimal import Decimal

        for allocation in allocations:
            for line in session.scalars(
                select(InvoiceLine).where(
                    InvoiceLine.invoice_id == allocation.invoice_id
                )
            ):
                used[line.category] = used.get(line.category, 0) + (
                    line.amount_minor or 0
                )
                quantities[line.category] = str(
                    Decimal(quantities.get(line.category, "0"))
                    + Decimal(line.quantity or "0")
                )
        effective = dict(data, matched_vendor_id=vendor.id if vendor else None)
        try:
            checks.extend(
                policy_checks(effective, po, lines, remaining, policy, used, quantities)
            )
        except (ValueError, ArithmeticError):
            checks.append(
                check(
                    "FINANCIAL_PRECISION",
                    False,
                    "Amounts must be valid decimal cent values before PO validation.",
                )
            )
    for control in checks[offset:]:
        if control["code"] == "PO_BALANCE_EXCEEDED":
            control["evidence"]["approved_allocations"] = [
                {
                    "invoice_id": a.invoice_id,
                    "amount_minor": a.amount_minor,
                    "created_at": a.created_at,
                }
                for a in allocations
            ]
        if control["code"] == "UNAUTHORIZED_CHARGE":
            control["evidence"]["unauthorized_lines"] = [
                line for line in data["lines"] if line["category"] in control["actual"]
            ]
    invoice.po_id = po.id if po else None
    extraction_note = warning_check(session, invoice, data)
    if extraction_note is not None:
        checks.append(extraction_note)
    end("Financial policy", checks[offset:])
    return {
        "checks": checks,
        "decision": decision(checks),
        "vendor": {"id": vendor.id, "name": vendor.name, "status": vendor.status}
        if vendor
        else None,
        "po_id": po.id if po else None,
        "authorization_type": "NON_PO" if non_po is not None else "PO",
        "remaining_minor": remaining,
        "requested_minor": invoice.total_minor,
        "candidates": candidates,
        "reason_codes": [c["code"] for c in checks if c["status"] == "FAIL"],
        "next_action": "Inspect exceptions and correct source-backed fields or seek supplier/procurement clarification."
        if decision(checks) != "READY_FOR_APPROVAL"
        else "Eligible for human approval. No payment will be executed.",
    }
