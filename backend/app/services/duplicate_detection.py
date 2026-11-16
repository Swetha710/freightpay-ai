"""Identity lookup shared by ingestion and financial controls.

Execution attempts are not payable obligations. Resolve submission links before
classifying a match, and never use a FAILED lifecycle alone to bypass allocations.
"""

from sqlalchemy import select, or_, and_, case
from sqlalchemy.orm import Session
from ..models import Invoice, Document, Run, Allocation, ExpenseApproval

ACTIVE_STATUSES = ("PENDING", "RUNNING")


def logical_invoice(session: Session, invoice: Invoice) -> Invoice:
    seen = set()
    while invoice.original_invoice_id:
        if invoice.id in seen:
            raise ValueError("Invoice identity links contain a cycle")
        seen.add(invoice.id)
        parent = session.get(Invoice, invoice.original_invoice_id)
        if parent is None:
            raise ValueError("Original invoice record was not found")
        # A changed amount is a proposed revision, not an alias whose source
        # document or review decision may be replaced by the original's data.
        if (
            invoice.lifecycle != "LINKED"
            and invoice.total_minor is not None
            and parent.total_minor is not None
            and invoice.total_minor != parent.total_minor
        ):
            break
        invoice = parent
    return invoice


def active_run(
    session: Session, invoice_id: str, exclude_run_id: str | None = None
) -> Run | None:
    query = select(Run).where(
        Run.invoice_id == invoice_id, Run.status.in_(ACTIVE_STATUSES)
    )
    if exclude_run_id:
        query = query.where(Run.id != exclude_run_id)
    return session.scalar(query.order_by(Run.started_at.desc()))


def allocated(session: Session, invoice: Invoice) -> bool:
    if session.get(ExpenseApproval, invoice.id) is not None:
        return True
    return (
        session.scalar(
            select(Allocation.id).where(
                Allocation.invoice_id == invoice.id, Allocation.status == "ACTIVE"
            )
        )
        is not None
    )


def exact_invoice(
    session: Session,
    sha256: str,
    entity: str = "US-LOGISTICS",
    exclude_invoice_id: str | None = None,
) -> Invoice | None:
    # Runs retain documents from retries and changed-layout business submissions.
    matches = (
        session.scalars(
            select(Invoice)
            .outerjoin(Run, Run.invoice_id == Invoice.id)
            .join(
                Document,
                or_(Document.id == Invoice.document_id, Document.id == Run.document_id),
            )
            .where(Document.sha256 == sha256, Invoice.entity == entity)
        )
        .unique()
        .all()
    )
    roots = {}
    for match in matches:
        root = logical_invoice(session, match)
        if root.id != exclude_invoice_id:
            roots[root.id] = root

    # Legacy rows can share a hash: an approved obligation always outranks failures.
    def priority(invoice):
        rank = (
            0
            if invoice.lifecycle == "APPROVED" or allocated(session, invoice)
            else 1
            if invoice.canonical_key and invoice.lifecycle != "FAILED"
            else 2
            if active_run(session, invoice.id)
            else 3
        )
        return rank, invoice.created_at, invoice.id

    return min(roots.values(), key=priority) if roots else None


def business_invoice(
    session: Session, key: str | None, exclude_invoice_id: str
) -> Invoice | None:
    if key is None:
        return None
    entity, vendor_id, number = key.split("|", 2)
    # Old rows may have populated normalized identity fields but no canonical
    # key. Nullable unique indexes cannot protect those records by themselves.
    return session.scalar(
        select(Invoice)
        .where(
            Invoice.id != exclude_invoice_id,
            or_(
                Invoice.canonical_key == key,
                and_(
                    Invoice.entity == entity,
                    Invoice.vendor_id == vendor_id,
                    Invoice.normalized_number == number,
                    Invoice.original_invoice_id.is_(None),
                    Invoice.lifecycle != "LINKED",
                ),
            ),
        )
        .order_by(
            case((Invoice.lifecycle == "APPROVED", 0), else_=1),
            Invoice.canonical_key.is_(None),
            Invoice.created_at,
            Invoice.id,
        )
    )


def approval_identity_conflict(session: Session, invoice: Invoice) -> Invoice | None:
    """Final safeguard, including legacy rows whose key was never backfilled."""
    if not invoice.vendor_id or not invoice.normalized_number:
        return None
    candidates = session.scalars(
        select(Invoice).where(
            Invoice.entity == invoice.entity,
            Invoice.vendor_id == invoice.vendor_id,
            Invoice.normalized_number == invoice.normalized_number,
            Invoice.id != invoice.id,
            Invoice.original_invoice_id.is_(None),
            Invoice.lifecycle != "LINKED",
        )
    ).all()
    for other in candidates:
        # An unallocated technical failure remains retry history, not a
        # confirmed payable. Other roots must resolve through the review path.
        if other.lifecycle != "FAILED" or allocated(session, other):
            return other
    return None
