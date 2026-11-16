import uuid
from sqlalchemy import ForeignKey, JSON, UniqueConstraint, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base, now


def uid():
    return uuid.uuid4().hex


class Vendor(Base):
    __tablename__ = "vendors"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(default="APPROVED")
    currency: Mapped[str] = mapped_column(default="USD")
    category: Mapped[str] = mapped_column(default="CARRIER")
    created_at: Mapped[str] = mapped_column(default=now)


class PO(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (CheckConstraint("authorized_minor >= 0"),)
    id: Mapped[str] = mapped_column(primary_key=True)
    vendor_id: Mapped[str] = mapped_column(ForeignKey("vendors.id"))
    entity: Mapped[str] = mapped_column(default="US-LOGISTICS")
    currency: Mapped[str] = mapped_column(default="USD")
    status: Mapped[str] = mapped_column(default="OPEN")
    authorized_minor: Mapped[int]
    partial: Mapped[bool] = mapped_column(default=False)
    issue_date: Mapped[str] = mapped_column(default="2026-11-01")
    created_at: Mapped[str] = mapped_column(default=now)


class POLine(Base):
    __tablename__ = "po_lines"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    po_id: Mapped[str] = mapped_column(ForeignKey("purchase_orders.id"), index=True)
    description: Mapped[str]
    category: Mapped[str]
    amount_minor: Mapped[int]
    quantity: Mapped[str | None]
    unit_price: Mapped[str | None]


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    filename: Mapped[str]
    path: Mapped[str]
    sha256: Mapped[str] = mapped_column(index=True)
    size: Mapped[int]
    pages: Mapped[int]
    created_at: Mapped[str] = mapped_column(default=now)


class Invoice(Base):
    __tablename__ = "invoices"
    # A canonical key is null on duplicate submissions and unique on logical obligations.
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id"))
    canonical_key: Mapped[str | None] = mapped_column(unique=True)
    original_invoice_id: Mapped[str | None] = mapped_column(ForeignKey("invoices.id"))
    entity: Mapped[str] = mapped_column(default="US-LOGISTICS")
    vendor_id: Mapped[str | None] = mapped_column(ForeignKey("vendors.id"))
    number: Mapped[str | None]
    normalized_number: Mapped[str | None] = mapped_column(index=True)
    date: Mapped[str | None]
    po_id: Mapped[str | None] = mapped_column(ForeignKey("purchase_orders.id"))
    currency: Mapped[str | None]
    subtotal_minor: Mapped[int | None]
    tax_minor: Mapped[int | None]
    total_minor: Mapped[int | None]
    original_extraction: Mapped[dict | None] = mapped_column(JSON)
    effective_data: Mapped[dict | None] = mapped_column(JSON)
    corrections: Mapped[dict] = mapped_column(JSON, default=dict)
    decision: Mapped[str | None]
    lifecycle: Mapped[str] = mapped_column(default="PENDING")
    created_at: Mapped[str] = mapped_column(default=now)
    updated_at: Mapped[str] = mapped_column(default=now)


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    description: Mapped[str]
    category: Mapped[str]
    amount_minor: Mapped[int | None]
    quantity: Mapped[str | None]
    unit_price: Mapped[str | None]


class Allocation(Base):
    __tablename__ = "allocations"
    __table_args__ = (
        UniqueConstraint("invoice_id"),
        CheckConstraint("amount_minor > 0"),
    )
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"))
    po_id: Mapped[str] = mapped_column(ForeignKey("purchase_orders.id"), index=True)
    amount_minor: Mapped[int]
    status: Mapped[str] = mapped_column(default="ACTIVE")
    created_at: Mapped[str] = mapped_column(default=now)


class Policy(Base):
    __tablename__ = "policies"
    version: Mapped[int] = mapped_column(primary_key=True)
    percentage: Mapped[str] = mapped_column(default="2")
    absolute_minor: Mapped[int] = mapped_column(default=5000)
    arithmetic_minor: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[str] = mapped_column(default=now)


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id"))
    status: Mapped[str] = mapped_column(default="PENDING")
    stage: Mapped[str] = mapped_column(default="Ingestion")
    decision: Mapped[str | None]
    error: Mapped[str | None]
    policy_version: Mapped[int] = mapped_column(ForeignKey("policies.version"))
    result: Mapped[dict | None] = mapped_column(JSON)
    extraction_metadata: Mapped[dict | None] = mapped_column(JSON)
    started_at: Mapped[str] = mapped_column(default=now)
    completed_at: Mapped[str | None]
    duration_ms: Mapped[int | None]


class Event(Base):
    __tablename__ = "events"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    stage: Mapped[str]
    status: Mapped[str]
    summary: Mapped[str]
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[str] = mapped_column(default=now)
    completed_at: Mapped[str | None]
    duration_ms: Mapped[int | None]


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id"))
    actor: Mapped[str] = mapped_column(default="demo.analyst@freightpay.local")
    action: Mapped[str]
    previous: Mapped[dict] = mapped_column(JSON, default=dict)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    reason: Mapped[str]
    created_at: Mapped[str] = mapped_column(default=now)


class ReviewDraft(Base):
    __tablename__ = "review_drafts"
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), primary_key=True)
    values: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str] = mapped_column(default="")
    revision: Mapped[int] = mapped_column(default=1)
    updated_at: Mapped[str] = mapped_column(default=now)


class SupportingEvidence(Base):
    __tablename__ = "supporting_evidence"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    filename: Mapped[str]
    path: Mapped[str]
    sha256: Mapped[str]
    size: Mapped[int]
    created_at: Mapped[str] = mapped_column(default=now)


class NonPOReview(Base):
    __tablename__ = "non_po_reviews"
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), primary_key=True)
    status: Mapped[str] = mapped_column(default="SUBMITTED")
    category: Mapped[str]
    justification: Mapped[str]
    reference: Mapped[str]
    evidence_ids: Mapped[list] = mapped_column(JSON)
    confirmed_no_po: Mapped[bool]
    fingerprint: Mapped[str]
    requested_by: Mapped[str]
    requested_at: Mapped[str] = mapped_column(default=now)
    authorized_by: Mapped[str | None]
    authorized_at: Mapped[str | None]
    authorized_minor: Mapped[int | None]
    manager_note: Mapped[str | None]


class ExpenseApproval(Base):
    __tablename__ = "expense_approvals"
    __table_args__ = (CheckConstraint("amount_minor > 0"),)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), primary_key=True)
    amount_minor: Mapped[int]
    authorization_fingerprint: Mapped[str]
    created_at: Mapped[str] = mapped_column(default=now)


from sqlalchemy import Index

ENHANCEMENT_INDEXES = (
    Index("ix_invoices_created_amount", Invoice.created_at, Invoice.total_minor),
    Index("ix_invoices_amount", Invoice.total_minor),
    Index("ix_invoices_decision_lifecycle", Invoice.decision, Invoice.lifecycle),
    Index("ix_runs_invoice_started", Run.invoice_id, Run.started_at),
)
