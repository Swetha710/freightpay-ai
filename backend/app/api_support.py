import secrets
from fastapi import Request, HTTPException
from sqlalchemy import select, text
from .models import Run, Audit
from .config import settings


def row(value):
    return (
        {column.name: getattr(value, column.name) for column in value.__table__.columns}
        if value
        else None
    )


def require_access(request: Request):
    if settings.access_token:
        supplied = request.headers.get("Authorization", "").removeprefix("Bearer ")
        if not secrets.compare_digest(supplied, settings.access_token):
            raise HTTPException(401, "Workspace access token required")


def fetch(session, model, ident):
    result = session.get(model, ident)
    if result is None:
        raise HTTPException(404, "Record not found")
    return result


def latest_run(session, invoice_id):
    return session.scalar(
        select(Run).where(Run.invoice_id == invoice_id).order_by(Run.started_at.desc())
    )


def mutable(session, invoice):
    if invoice.lifecycle in ("APPROVED", "REJECTED"):
        raise HTTPException(409, "Approved or rejected invoices cannot be changed")
    if session.scalar(
        select(Run.id).where(
            Run.invoice_id == invoice.id, Run.status.in_(["PENDING", "RUNNING"])
        )
    ):
        raise HTTPException(409, "Wait for the current execution to finish")


def write_lock(session):
    if session.bind.dialect.name == "sqlite":
        session.execute(text("BEGIN IMMEDIATE"))


def audit(
    session,
    invoice_id,
    action,
    reason,
    previous=None,
    value=None,
    actor="demo.analyst@freightpay.local",
):
    run = latest_run(session, invoice_id)
    session.add(
        Audit(
            invoice_id=invoice_id,
            run_id=run.id if run else None,
            action=action,
            actor=actor,
            reason=reason,
            previous=previous or {},
            value=value or {},
        )
    )
