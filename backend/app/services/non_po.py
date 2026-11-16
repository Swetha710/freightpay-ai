"""Fictional demo policy: independently authorized emergency logistics expenses."""

import hashlib
import json
from sqlalchemy import select
from ..models import NonPOReview, SupportingEvidence
from .controls import check

ALLOWED_CHARGES = {
    "EMERGENCY_REPAIR": {"MAINTENANCE"},
    "ROADSIDE_MAINTENANCE": {"MAINTENANCE"},
    "TOWING": {"MAINTENANCE", "OTHER"},
}


def fingerprint(data: dict) -> str:
    # Bind authorization to all effective extracted values, including lines,
    # identifiers and currency. Even a header correction requires resubmission.
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def non_po_checks(session, invoice, data):
    request = session.get(NonPOReview, invoice.id)
    if request is None:
        return None
    valid_evidence = session.scalars(
        select(SupportingEvidence.id).where(
            SupportingEvidence.invoice_id == invoice.id,
            SupportingEvidence.id.in_(request.evidence_ids),
        )
    ).all()
    categories = {line["category"] for line in data.get("lines", [])}
    checks = [
        check(
            "NON_PO_REFERENCE",
            not data.get("po_number") and request.confirmed_no_po,
            "Analyst must confirm no existing PO applies; a stated PO cannot be bypassed.",
        ),
        check(
            "NON_PO_JUSTIFICATION",
            len(request.justification.strip()) >= 20
            and len(request.reference.strip()) >= 3,
            "A business justification and shipment, vehicle or work-order reference are required.",
            actual=request.reference,
        ),
        check(
            "NON_PO_EVIDENCE",
            bool(request.evidence_ids)
            and len(valid_evidence) == len(set(request.evidence_ids)),
            "Supporting evidence must belong to this invoice.",
            expected=len(request.evidence_ids),
            actual=len(valid_evidence),
        ),
        check(
            "NON_PO_CHARGES",
            bool(categories)
            and categories <= ALLOWED_CHARGES.get(request.category, set()),
            "Emergency Non-PO categories cannot bypass freight PO authorization.",
            expected=sorted(ALLOWED_CHARGES.get(request.category, set())),
            actual=sorted(categories),
        ),
        check(
            "NON_PO_FINAL_ONLY",
            data.get("invoice_type") == "FINAL",
            "Non-PO demo policy supports final expense invoices only.",
        ),
        check(
            "NON_PO_MANAGER_AUTHORIZATION",
            request.status == "AUTHORIZED"
            and request.authorized_by == "demo.manager@freightpay.local"
            and request.authorized_by != request.requested_by,
            "A separate simulated manager must authorize this expense.",
            expected="AUTHORIZED by demo manager",
            actual=request.status,
        ),
        check(
            "NON_PO_AUTHORIZATION_CURRENT",
            request.fingerprint == fingerprint(data),
            "Authorization must match the current invoice fields; changed values require resubmission.",
        ),
        check(
            "NON_PO_AUTHORIZED_AMOUNT",
            request.authorized_minor is not None
            and invoice.total_minor is not None
            and 0 < invoice.total_minor <= request.authorized_minor,
            "Expense cannot exceed the separately authorized amount.",
            expected=request.authorized_minor,
            actual=invoice.total_minor,
        ),
    ]
    return checks
