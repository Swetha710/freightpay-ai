"""Shared SQL-backed filters and transparent operational metrics."""

import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from sqlalchemy import select, func, case, or_, cast, String
from sqlalchemy.orm import aliased
from ..models import Invoice, Vendor, Run, Document
from .controls import minor


def boundaries(date_from=None, date_to=None):
    try:
        start = date.fromisoformat(date_from).isoformat() if date_from else None
        end = (
            (date.fromisoformat(date_to) + timedelta(days=1)).isoformat()
            if date_to
            else None
        )
    except ValueError as error:
        raise ValueError("Date filters must use valid YYYY-MM-DD values") from error
    if start and end and start >= end:
        raise ValueError("Start date must not be after end date")
    return start, end


def filtered(
    q="",
    decision="",
    lifecycle="",
    exception="",
    date_from=None,
    date_to=None,
    min_amount=None,
    max_amount=None,
    sort="date",
    order="desc",
):
    latest_id = (
        select(Run.id)
        .where(Run.invoice_id == Invoice.id)
        .order_by(Run.started_at.desc(), Run.id.desc())
        .limit(1)
        .correlate(Invoice)
        .scalar_subquery()
    )
    latest = aliased(Run)
    query = (
        select(Invoice, Vendor.name.label("vendor_name"), latest)
        .outerjoin(Vendor, Invoice.vendor_id == Vendor.id)
        .outerjoin(latest, latest.id == latest_id)
    )
    if q:
        pattern = f"%{q.strip()}%"
        conditions = [
            Invoice.number.ilike(pattern),
            Invoice.vendor_id.ilike(pattern),
            Vendor.name.ilike(pattern),
            Invoice.po_id.ilike(pattern),
            Invoice.effective_data["vendor_name"].as_string().ilike(pattern),
            Invoice.effective_data["po_number"].as_string().ilike(pattern),
        ]
        number = q.strip().replace("$", "").replace(",", "")
        if re.fullmatch(r"\d+(?:\.\d{1,2})?", number):
            conditions.append(Invoice.total_minor == minor(number))
        query = query.where(or_(*conditions))
    if decision:
        query = query.where(Invoice.decision == decision)
    if lifecycle:
        query = query.where(Invoice.lifecycle == lifecycle)
    if exception:
        if not re.fullmatch(r"[A-Z0-9_]+", exception):
            raise ValueError("Invalid exception reason code")
        query = query.where(
            cast(latest.result["reason_codes"], String).contains('"' + exception + '"')
        )
    start, end = boundaries(date_from, date_to)
    if start:
        query = query.where(Invoice.created_at >= start)
    if end:
        query = query.where(Invoice.created_at < end)
    try:
        low = minor(min_amount) if min_amount not in (None, "") else None
        high = minor(max_amount) if max_amount not in (None, "") else None
    except (ValueError, InvalidOperation) as error:
        raise ValueError(
            "Amount filters must be finite decimal values with at most two decimal places"
        ) from error
    if low is not None and high is not None and low > high:
        raise ValueError("Minimum amount must not exceed maximum amount")
    if low is not None:
        query = query.where(Invoice.total_minor >= low)
    if high is not None:
        query = query.where(Invoice.total_minor <= high)
    columns = {
        "date": Invoice.created_at,
        "amount": Invoice.total_minor,
        "status": latest.status,
        "supplier": Vendor.name,
    }
    if sort not in columns or order not in ("asc", "desc"):
        raise ValueError("Unsupported sort column or order")
    column = columns[sort]
    return query.order_by(column.asc() if order == "asc" else column.desc(), Invoice.id)


def serialize_invoice(row):
    invoice, vendor, run = row
    result = {c.name: getattr(invoice, c.name) for c in Invoice.__table__.columns}
    result["vendor_name"] = vendor or (invoice.effective_data or {}).get("vendor_name")
    result["latest_run"] = (
        {c.name: getattr(run, c.name) for c in Run.__table__.columns} if run else None
    )
    return result


def analytics(session, date_from=None, date_to=None):
    base = filtered(date_from=date_from, date_to=date_to).order_by(None)
    rows = session.execute(base).all()
    records = [row for row in rows if row[0].lifecycle != "LINKED"]
    actionable = [
        r[0] for r in records if r[0].lifecycle not in ("APPROVED", "REJECTED")
    ]
    decisions = {
        key: sum(i.decision == key for i in actionable)
        for key in ("READY_FOR_APPROVAL", "NEEDS_REVIEW", "BLOCKED")
    }
    approved = [r[0] for r in records if r[0].lifecycle == "APPROVED"]
    completed = [i for i in actionable if i.decision]
    rate = (
        (
            Decimal(sum(i.decision in ("NEEDS_REVIEW", "BLOCKED") for i in completed))
            * 100
            / len(completed)
        ).quantize(Decimal("0.1"))
        if completed
        else Decimal(0)
    )
    reasons = {}
    suppliers = {}
    for invoice, name, run in records:
        key = (
            invoice.vendor_id
            or (invoice.effective_data or {}).get("vendor_name")
            or "Unidentified supplier"
        )
        item = suppliers.setdefault(
            key,
            {
                "vendor_id": invoice.vendor_id,
                "vendor_name": name
                or (invoice.effective_data or {}).get("vendor_name")
                or "Unidentified supplier",
                "total_invoices": 0,
                "approved_minor": 0,
                "pending_minor": 0,
                "exceptions": 0,
                "duplicates": 0,
            },
        )
        item["total_invoices"] += 1
        if invoice.lifecycle == "APPROVED":
            item["approved_minor"] += invoice.total_minor or 0
        elif invoice.lifecycle != "REJECTED" and invoice.canonical_key:
            item["pending_minor"] += invoice.total_minor or 0
        if invoice.decision in (
            "NEEDS_REVIEW",
            "BLOCKED",
        ) and invoice.lifecycle not in ("REJECTED", "APPROVED"):
            item["exceptions"] += 1
            for code in set((run.result or {}).get("reason_codes", []) if run else []):
                reasons[code] = reasons.get(code, 0) + 1
        if invoice.original_invoice_id and invoice.decision == "BLOCKED":
            item["duplicates"] += 1
    start, end = boundaries(date_from, date_to)
    document_query = select(func.count()).select_from(Document)
    run_query = select(
        func.count(),
        func.avg(Run.duration_ms),
        func.sum(case((Run.status == "FAILED", 1), else_=0)),
    )
    if start:
        document_query = document_query.where(Document.created_at >= start)
        run_query = run_query.where(Run.started_at >= start)
    if end:
        document_query = document_query.where(Document.created_at < end)
        run_query = run_query.where(Run.started_at < end)
    _, average, failed = session.execute(run_query).one()
    return {
        "submissions": session.scalar(document_query),
        "unique_invoices": sum(bool(r[0].canonical_key) for r in records),
        "decisions": decisions,
        "approved": len(approved),
        "approved_minor": sum(i.total_minor or 0 for i in approved),
        "duplicate_submission_minor": sum(
            r[0].total_minor or 0
            for r in records
            if r[0].decision == "BLOCKED" and r[0].original_invoice_id
        ),
        "average_duration_ms": int(average or 0),
        "exception_rate": str(rate),
        "failed_runs": failed or 0,
        "exception_breakdown": [
            {"reason": k, "count": v}
            for k, v in sorted(reasons.items(), key=lambda item: (-item[1], item[0]))
        ],
        "vendors": sorted(suppliers.values(), key=lambda x: x["vendor_name"]),
        "metric_definitions": {
            "submissions": "Validated PDF uploads in the upload date range, including retries and linked copies.",
            "invoice_metrics": "Non-linked invoice records created in the date range; approved values include opening synthetic records. Pending value includes canonical unpaid obligations only.",
            "exception_rate": "Active review/blocked records divided by active records with a financial decision; technical failures and terminal records are excluded.",
            "reason_counts": "Each active invoice is counted once per failed reason; one invoice can have multiple reasons.",
            "processing_time": "Mean duration across actual execution attempts started in the range; not model latency alone.",
            "duplicates": "Amounts on blocked duplicate submission records; not realized savings or payments.",
        },
    }
