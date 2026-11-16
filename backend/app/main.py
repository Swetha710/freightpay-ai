import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import (
    FastAPI,
    APIRouter,
    Depends,
    HTTPException,
    UploadFile,
    BackgroundTasks,
    Query,
)
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, func, text, delete
from sqlalchemy.orm import Session
from .api_support import (
    row,
    require_access,
    fetch,
    latest_run,
    mutable,
    write_lock,
    audit,
)
from . import database as db
from .config import settings
from .database import now
from .models import (
    Vendor,
    PO,
    POLine,
    Document,
    Invoice,
    InvoiceLine,
    Allocation,
    Policy,
    Run,
    Event,
    Audit,
    ReviewDraft,
    SupportingEvidence,
    NonPOReview,
    ExpenseApproval,
)
from .schemas import (
    Correction,
    Action,
    ReviewAction,
    POConfirmation,
    PolicyUpdate,
    ResetRequest,
    Extraction,
    SubmissionResponse,
    HealthResponse,
    PolicyResponse,
    RunResponse,
    RunsResponse,
    EventResponse,
)
from pydantic import ValidationError
from .seed import seed, generate_samples, generate_work_order, SAMPLES
from .services.document_extraction import inspect_pdf
from .services.decision_engine import evaluate, balance
from .services.explanations import explain_result
from .services.reporting import filtered, serialize_invoice, analytics
from .services import workflow
from .services.duplicate_detection import (
    exact_invoice,
    logical_invoice,
    active_run,
    allocated,
)

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
)
ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = ROOT / "data" / "sample_invoices"


@asynccontextmanager
async def lifespan(app):
    db.Base.metadata.create_all(db.engine)
    from .services.schema_integrity import ensure_canonical_uniqueness

    ensure_canonical_uniqueness(db.engine)
    from .models import ENHANCEMENT_INDEXES

    for index in ENHANCEMENT_INDEXES:
        index.create(db.engine, checkfirst=True)
    with db.SessionLocal() as session:
        seed(session)
        # In-process jobs cannot survive restarts; mark interrupted attempts explicitly.
        for run in session.scalars(
            select(Run).where(Run.status.in_(["PENDING", "RUNNING"]))
        ):
            run.status, run.error, run.completed_at = (
                "FAILED",
                "Worker restarted. Retry this execution.",
                now(),
            )
            inv = session.get(Invoice, run.invoice_id)
            if inv.lifecycle not in ("APPROVED", "REJECTED"):
                inv.lifecycle, inv.decision = "FAILED", None
        session.commit()
    if not all((SAMPLE_DIR / (sample["id"] + ".pdf")).exists() for sample in SAMPLES):
        generate_samples(SAMPLE_DIR)
    generate_work_order(SAMPLE_DIR.parent / "sample_evidence")
    yield


app = FastAPI(title="FreightPay AI", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Authorization", "Content-Type", "X-Demo-Role"],
)
api = APIRouter(prefix="/api", dependencies=[Depends(require_access)])


@app.exception_handler(ValueError)
async def value_error_handler(request, error):
    return JSONResponse(status_code=422, content={"detail": str(error)})


@app.exception_handler(Exception)
async def server_error_handler(request, error):
    logging.getLogger("freightpay.api").error(
        "api_failed path=%s error_type=%s", request.url.path, type(error).__name__
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": "The request could not be completed. Please retry or inspect server logs."
        },
    )


@app.get("/api/health", response_model=HealthResponse)
def health():
    with db.SessionLocal() as session:
        session.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "ai_configured": bool(settings.gemini_api_key),
        "model": settings.gemini_model,
        "protected": bool(settings.access_token),
        "demo_reset_enabled": settings.demo_reset_enabled,
    }


@api.post("/invoices/upload", status_code=202, response_model=SubmissionResponse)
async def upload(
    file: UploadFile,
    background: BackgroundTasks,
    session: Session = Depends(db.get_session),
):
    submission = await ingest(file, session)
    if submission["disposition"] != "LINKED_EXISTING":
        background.add_task(workflow.execute, submission["run_id"])
    return submission


def process_batch(run_ids):
    # Each execute owns its sessions and passes through the shared capacity gate.
    with ThreadPoolExecutor(
        max_workers=settings.invoice_processing_concurrency
    ) as pool:
        list(pool.map(workflow.execute, run_ids))


@api.post("/invoices/batch", status_code=202)
async def upload_batch(files: list[UploadFile], background: BackgroundTasks):
    if not 1 <= len(files) <= 10:
        raise HTTPException(422, "Select between 1 and 10 PDFs per batch.")
    items, run_ids = [], []
    for file in files:
        # A failed validation or transaction must not contaminate another file.
        with db.SessionLocal() as session:
            try:
                submission = await ingest(file, session)
                items.append({"filename": file.filename, "submission": submission})
                if submission["disposition"] != "LINKED_EXISTING":
                    run_ids.append(submission["run_id"])
            except HTTPException as error:
                session.rollback()
                detail = error.detail
                if (
                    error.status_code == 409
                    and isinstance(detail, dict)
                    and detail.get("run_id")
                ):
                    items.append(
                        {
                            "filename": file.filename,
                            "submission": {
                                "invoice_id": detail["invoice_id"],
                                "run_id": detail["run_id"],
                                "disposition": "ALREADY_PROCESSING",
                            },
                            "message": detail["message"],
                        }
                    )
                else:
                    items.append({"filename": file.filename, "error": detail})
            except Exception:
                session.rollback()
                logging.getLogger("freightpay.upload").exception(
                    "Batch item ingestion failed"
                )
                items.append(
                    {
                        "filename": file.filename,
                        "error": "Upload failed. Retry this file.",
                    }
                )
    background.add_task(process_batch, run_ids)
    return {"items": items}


async def ingest(file: UploadFile, session: Session):
    content = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    try:
        pages = inspect_pdf(content)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    # Serialize hash lookup + run creation, including simultaneous first uploads.
    write_lock(session)
    digest = hashlib.sha256(content).hexdigest()
    original = exact_invoice(session, digest)
    if original:
        current = active_run(session, original.id)
        if current:
            raise HTTPException(
                409,
                {
                    "message": "This invoice is already processing. Open its existing execution.",
                    "invoice_id": original.id,
                    "run_id": current.id,
                },
            )
    doc = Document(
        filename=Path(file.filename or "invoice.pdf").name,
        sha256=digest,
        size=len(content),
        pages=pages,
        path="",
    )
    session.add(doc)
    session.flush()
    directory = settings.storage_dir / "documents"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (doc.id + ".pdf")
    path.write_bytes(content)
    doc.path = str(path.resolve())
    if (
        original
        and original.lifecycle not in ("APPROVED", "REJECTED")
        and not allocated(session, original)
    ):
        previous = latest_run(session, original.id)
        if (
            previous
            and previous.status == "COMPLETED"
            and original.lifecycle != "FAILED"
        ):
            audit(
                session,
                original.id,
                "DOCUMENT_SUBMISSION_LINKED",
                "Identical document linked to the existing invoice; no new obligation or execution created.",
                value={"document_id": doc.id, "sha256": digest, "run_id": previous.id},
            )
            session.commit()
            return {
                "invoice_id": original.id,
                "run_id": previous.id,
                "document_id": doc.id,
                "disposition": "LINKED_EXISTING",
            }
        invoice = original
        audit(
            session,
            invoice.id,
            "FAILED_DOCUMENT_RETRY",
            "Identical document resubmitted after technical failure; original execution history retained.",
            value={
                "document_id": doc.id,
                "previous_run_id": previous.id if previous else None,
            },
        )
        invoice.decision, invoice.lifecycle = None, "PENDING"
        disposition = "RETRY_EXISTING"
    else:
        invoice = Invoice(document_id=doc.id)
        # An approved exact copy can use the preserved source extraction; its
        # financial duplicate controls still run and block the new submission.
        if original and (
            original.lifecycle == "APPROVED" or allocated(session, original)
        ):
            invoice.original_extraction = original.original_extraction
        session.add(invoice)
        session.flush()
        disposition = "NEW_SUBMISSION"
    run = workflow.create_run(session, invoice)
    run.document_id = doc.id
    session.add(
        Event(
            run_id=run.id,
            stage="Ingestion",
            status="COMPLETED",
            summary=f"Validated {pages}-page PDF and stored immutable upload.",
            evidence={"sha256": doc.sha256, "bytes": len(content)},
            completed_at=now(),
            duration_ms=0,
        )
    )
    session.commit()
    return {
        "invoice_id": invoice.id,
        "run_id": run.id,
        "document_id": doc.id,
        "disposition": disposition,
    }


@api.get("/invoices")
def invoices(
    q: str = "",
    decision: str = "",
    lifecycle: str = "",
    exception: str = "",
    date_from: str | None = None,
    date_to: str | None = None,
    min_amount: str | None = None,
    max_amount: str | None = None,
    sort: str = "date",
    order: str = "desc",
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    session: Session = Depends(db.get_session),
):
    query = filtered(
        q,
        decision,
        lifecycle,
        exception,
        date_from,
        date_to,
        min_amount,
        max_amount,
        sort,
        order,
    )
    count = session.scalar(
        select(func.count()).select_from(query.order_by(None).subquery())
    )
    rows = session.execute(query.offset(offset).limit(limit)).all()
    return {
        "items": [serialize_invoice(r) for r in rows],
        "total": count,
        "offset": offset,
        "limit": limit,
    }


@api.get("/invoices/{invoice_id}")
def invoice_detail(invoice_id: str, session: Session = Depends(db.get_session)):
    inv = fetch(session, Invoice, invoice_id)
    return {
        **row(inv),
        "document": row(session.get(Document, inv.document_id))
        if inv.document_id
        else None,
        "runs": [
            {**row(r), "result": explain_result(r.result)}
            for r in session.scalars(
                select(Run)
                .where(Run.invoice_id == inv.id)
                .order_by(Run.started_at.desc())
            )
        ],
        "audit": [
            row(a)
            for a in session.scalars(
                select(Audit)
                .where(Audit.invoice_id == inv.id)
                .order_by(Audit.created_at.desc())
            )
        ],
        "draft": row(session.get(ReviewDraft, inv.id)),
        "non_po": row(session.get(NonPOReview, inv.id)),
        "evidence_files": [
            {k: v for k, v in row(e).items() if k != "path"}
            for e in session.scalars(
                select(SupportingEvidence).where(
                    SupportingEvidence.invoice_id == inv.id
                )
            )
        ],
        "expense_approval": row(session.get(ExpenseApproval, inv.id)),
        "lines": [
            row(l)
            for l in session.scalars(
                select(InvoiceLine).where(InvoiceLine.invoice_id == inv.id)
            )
        ],
    }


@api.get("/invoices/{invoice_id}/document")
def invoice_document(invoice_id: str, session: Session = Depends(db.get_session)):
    inv = fetch(session, Invoice, invoice_id)
    if not inv.document_id:
        raise HTTPException(404, "Seeded historical record has no uploaded PDF")
    doc = fetch(session, Document, inv.document_id)
    return FileResponse(
        doc.path,
        media_type="application/pdf",
        headers={"Content-Disposition": "inline; filename=invoice.pdf"},
    )


@api.post("/invoices/{invoice_id}/reprocess", status_code=202)
def reprocess(
    invoice_id: str,
    background: BackgroundTasks,
    session: Session = Depends(db.get_session),
):
    write_lock(session)
    inv = logical_invoice(session, fetch(session, Invoice, invoice_id))
    mutable(session, inv)
    if not inv.document_id:
        raise HTTPException(409, "Historical seed invoice cannot be processed")
    run = workflow.create_run(session, inv)
    inv.decision = None
    inv.lifecycle = "PENDING"
    audit(
        session,
        inv.id,
        "REPROCESS",
        "Analyst requested a new execution",
        value={"run_id": run.id},
    )
    session.commit()
    background.add_task(workflow.execute, run.id)
    return {"invoice_id": inv.id, "run_id": run.id}


@api.post("/invoices/{invoice_id}/correct", status_code=202)
def correct(
    invoice_id: str,
    body: Correction,
    background: BackgroundTasks,
    session: Session = Depends(db.get_session),
):
    write_lock(session)
    inv = fetch(session, Invoice, invoice_id)
    mutable(session, inv)
    if not inv.original_extraction:
        raise HTTPException(
            409, "Extract the document successfully before correcting fields"
        )
    allowed = {
        "vendor_name",
        "invoice_number",
        "invoice_date",
        "po_number",
        "currency",
        "subtotal",
        "tax",
        "total",
        "invoice_type",
        "lines",
    }
    if not body.values or set(body.values) - allowed:
        raise HTTPException(
            422, "Only supported invoice header fields may be corrected"
        )
    merged = {**inv.original_extraction, **inv.corrections, **body.values}
    try:
        Extraction.model_validate(merged)
    except ValidationError as error:
        raise HTTPException(
            422,
            "Correction does not match the invoice schema. Check decimal values and invoice type.",
        ) from error
    previous = {key: (inv.effective_data or {}).get(key) for key in body.values}
    audit(session, inv.id, "CORRECTION", body.reason, previous, body.values)
    inv.corrections = {**inv.corrections, **body.values}
    authorization = session.get(NonPOReview, inv.id)
    if (
        authorization
        and authorization.status == "AUTHORIZED"
        and any(previous[k] != v for k, v in body.values.items())
    ):
        audit(
            session,
            inv.id,
            "NON_PO_AUTHORIZATION_INVALIDATED",
            body.reason,
            previous=row(authorization),
            value={"status": "STALE"},
        )
        authorization.status = "STALE"
    draft = session.get(ReviewDraft, inv.id)
    if draft:
        draft.values, draft.note, draft.revision, draft.updated_at = (
            {},
            "",
            draft.revision + 1,
            now(),
        )
    run = workflow.create_run(session, inv)
    inv.decision = None
    inv.lifecycle = "PENDING"
    session.commit()
    background.add_task(workflow.execute, run.id)
    return {"invoice_id": inv.id, "run_id": run.id}


@api.post("/invoices/{invoice_id}/confirm-po", status_code=202)
def confirm_po(
    invoice_id: str,
    body: POConfirmation,
    background: BackgroundTasks,
    session: Session = Depends(db.get_session),
):
    fetch(session, PO, body.po_id)
    session.rollback()
    return correct(
        invoice_id,
        Correction(values={"po_number": body.po_id}, reason=body.reason),
        background,
        session,
    )


@api.post("/invoices/{invoice_id}/approve")
def approve(invoice_id: str, body: Action, session: Session = Depends(db.get_session)):
    write_lock(session)
    inv = fetch(session, Invoice, invoice_id)
    if inv.lifecycle == "APPROVED":
        return {"status": "APPROVED", "idempotent": True}
    mutable(session, inv)
    last = latest_run(session, inv.id)
    if (
        not last
        or last.status != "COMPLETED"
        or last.decision != "READY_FOR_APPROVAL"
        or not inv.effective_data
        or inv.decision != "READY_FOR_APPROVAL"
    ):
        raise HTTPException(
            409, "Only invoices that passed all controls can be approved"
        )
    policy = session.scalar(select(Policy).order_by(Policy.version.desc()))
    if session.bind.dialect.name != "sqlite" and inv.po_id:
        session.execute(select(PO).where(PO.id == inv.po_id).with_for_update())
    result = evaluate(session, inv, inv.effective_data, policy)
    from .services.duplicate_detection import approval_identity_conflict
    from .services.controls import check

    conflict = approval_identity_conflict(session, inv)
    if conflict and result["decision"] == "READY_FOR_APPROVAL":
        result["checks"].append(
            check(
                "APPROVAL_BUSINESS_DUPLICATE",
                False,
                "Another financial obligation has the same entity, supplier and invoice number.",
                blocking=True,
                evidence={"invoice_id": conflict.id},
            )
        )
        result["decision"] = "BLOCKED"
        result["reason_codes"].append("APPROVAL_BUSINESS_DUPLICATE")
    if result["decision"] != "READY_FOR_APPROVAL" or not inv.canonical_key:
        requested, available = (
            result.get("requested_minor"),
            result.get("remaining_minor"),
        )
        insufficient = any(
            c["code"] == "PO_BALANCE_EXCEEDED" and c["status"] == "FAIL"
            for c in result["checks"]
        )
        message = (
            f"Approval rejected: requested ${requested // 100:,}.{requested % 100:02d}; "
            f"available PO balance ${available // 100:,}.{available % 100:02d}. Revalidate current controls before approval."
            if insufficient and requested is not None and available is not None
            else "Current controls no longer permit approval. Revalidate current controls before approval."
        )
        # Revoke stale approval eligibility, retaining the original run snapshot.
        # Validation, rejection audit, and any successful allocation all occur
        # under the same write lock; no allocation is written on this branch.
        inv.decision = result["decision"]
        inv.updated_at = now()
        audit(
            session,
            inv.id,
            "APPROVAL_REJECTED",
            body.reason,
            value={
                "requested_minor": requested,
                "available_minor": available,
                "reason_codes": result["reason_codes"],
                "result": result,
            },
        )
        session.commit()
        raise HTTPException(
            409,
            {
                "message": message,
                "result": result,
                "requested_minor": requested,
                "available_minor": available,
                "revalidation_required": True,
            },
        )
    if result.get("authorization_type") == "NON_PO":
        authorization = session.get(NonPOReview, inv.id)
        session.add(
            ExpenseApproval(
                invoice_id=inv.id,
                amount_minor=inv.total_minor,
                authorization_fingerprint=authorization.fingerprint,
            )
        )
    else:
        session.add(
            Allocation(invoice_id=inv.id, po_id=inv.po_id, amount_minor=inv.total_minor)
        )
    inv.lifecycle = "APPROVED"
    inv.updated_at = now()
    audit(
        session,
        inv.id,
        "APPROVED",
        body.reason,
        value={
            "allocated_minor": inv.total_minor,
            "po_id": inv.po_id,
            "policy_version": policy.version,
        },
    )
    session.commit()
    return {
        "status": "APPROVED",
        "allocated_minor": inv.total_minor,
        "idempotent": False,
    }


@api.post("/invoices/{invoice_id}/reject")
def reject(invoice_id: str, body: Action, session: Session = Depends(db.get_session)):
    write_lock(session)
    inv = fetch(session, Invoice, invoice_id)
    mutable(session, inv)
    inv.lifecycle = "REJECTED"
    audit(session, inv.id, "REJECTED", body.reason)
    session.commit()
    return {"status": inv.lifecycle}


@api.post("/invoices/{invoice_id}/review-action")
def review_action(
    invoice_id: str, body: ReviewAction, session: Session = Depends(db.get_session)
):
    write_lock(session)
    inv = fetch(session, Invoice, invoice_id)
    mutable(session, inv)
    inv.lifecycle = body.status
    audit(session, inv.id, "REVIEW_ACTION", body.reason, value={"status": body.status})
    session.commit()
    return {"status": inv.lifecycle}


@api.get("/runs", response_model=RunsResponse)
def runs(
    status: str = "",
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    session: Session = Depends(db.get_session),
):
    query = select(Run)
    if status:
        query = query.where(Run.status == status)
    return {
        "items": [
            row(r)
            for r in session.scalars(
                query.order_by(Run.started_at.desc()).offset(offset).limit(limit)
            )
        ],
        "total": session.scalar(select(func.count()).select_from(query.subquery())),
    }


@api.get("/runs/{run_id}", response_model=RunResponse)
def run_detail(run_id: str, session: Session = Depends(db.get_session)):
    run = fetch(session, Run, run_id)
    return {
        **row(run),
        "result": explain_result(run.result),
        "events": [
            row(e)
            for e in session.scalars(
                select(Event).where(Event.run_id == run_id).order_by(Event.started_at)
            )
        ],
    }


@api.get("/runs/{run_id}/events", response_model=list[EventResponse])
def run_events(run_id: str, session: Session = Depends(db.get_session)):
    return run_detail(run_id, session)["events"]


@api.post("/runs/{run_id}/retry", status_code=202)
def retry(
    run_id: str, background: BackgroundTasks, session: Session = Depends(db.get_session)
):
    run = fetch(session, Run, run_id)
    if run.status != "FAILED":
        raise HTTPException(409, "Only failed executions may be retried")
    ident = run.invoice_id
    session.rollback()
    return reprocess(ident, background, session)


@api.get("/vendors")
def vendors(session: Session = Depends(db.get_session)):
    return [row(v) for v in session.scalars(select(Vendor))]


@api.get("/purchase-orders")
def purchase_orders(session: Session = Depends(db.get_session)):
    return [
        {
            **row(po),
            "vendor_name": session.get(Vendor, po.vendor_id).name,
            "remaining_minor": balance(session, po),
            "allocated_minor": po.authorized_minor - balance(session, po),
        }
        for po in session.scalars(select(PO).order_by(PO.id))
    ]


@api.get("/purchase-orders/{po_id}")
def po_detail(po_id: str, session: Session = Depends(db.get_session)):
    po = fetch(session, PO, po_id)
    return {
        **row(po),
        "remaining_minor": balance(session, po),
        "lines": [
            row(l) for l in session.scalars(select(POLine).where(POLine.po_id == po_id))
        ],
        "allocations": [
            row(a)
            for a in session.scalars(
                select(Allocation).where(Allocation.po_id == po_id)
            )
        ],
        "invoices": [
            row(i)
            for i in session.scalars(select(Invoice).where(Invoice.po_id == po_id))
        ],
    }


@api.get("/dashboard/summary")
def summary(
    date_from: str | None = None,
    date_to: str | None = None,
    session: Session = Depends(db.get_session),
):
    return {
        **analytics(session, date_from, date_to),
        "policy_version": session.scalar(select(func.max(Policy.version))),
    }


@api.get("/dashboard/exceptions")
def exceptions(session: Session = Depends(db.get_session)):
    return invoices(decision="NEEDS_REVIEW", offset=0, limit=10, session=session)


@api.get("/policies", response_model=list[PolicyResponse])
def policies(session: Session = Depends(db.get_session)):
    return [
        row(p) for p in session.scalars(select(Policy).order_by(Policy.version.desc()))
    ]


@api.put("/policies", response_model=PolicyResponse)
def update_policy(body: PolicyUpdate, session: Session = Depends(db.get_session)):
    write_lock(session)
    version = session.scalar(select(func.max(Policy.version))) + 1
    policy = Policy(
        version=version,
        percentage=str(body.percentage),
        absolute_minor=body.absolute_minor,
        arithmetic_minor=body.arithmetic_minor,
    )
    session.add(policy)
    session.commit()
    return row(policy)


@api.get("/demo/sample-invoices")
def samples():
    return [
        {key: sample[key] for key in ("id", "name", "description", "expected")}
        for sample in SAMPLES
    ]


@api.get("/demo/sample-invoices/{sample_id}")
def sample_pdf(sample_id: str):
    if sample_id not in {sample["id"] for sample in SAMPLES}:
        raise HTTPException(404, "Sample not found")
    return FileResponse(
        SAMPLE_DIR / (sample_id + ".pdf"),
        media_type="application/pdf",
        filename=sample_id + ".pdf",
    )


@api.post("/demo/reset")
def reset(body: ResetRequest, session: Session = Depends(db.get_session)):
    if not settings.demo_reset_enabled:
        raise HTTPException(
            403, "Demo reset is disabled. Enable only on a local synthetic workspace."
        )
    write_lock(session)
    if session.scalar(select(Run.id).where(Run.status.in_(["PENDING", "RUNNING"]))):
        raise HTTPException(409, "Wait for active workflows before resetting")
    # Delete rows in foreign-key order. Uploaded files stay on disk for explicit operator cleanup.
    for model in (
        ExpenseApproval,
        NonPOReview,
        SupportingEvidence,
        ReviewDraft,
        Audit,
        Event,
        Run,
        Allocation,
        InvoiceLine,
    ):
        session.execute(delete(model))
    session.query(Invoice).update({Invoice.original_invoice_id: None})
    for model in (Invoice, Document, POLine, PO, Vendor, Policy):
        session.execute(delete(model))
    session.commit()
    seed(session)
    return {
        "status": "reset",
        "note": "Synthetic database restored. Orphaned documents retained on disk.",
    }


from .api.enterprise import router as enterprise_router

api.include_router(enterprise_router)
app.include_router(api)
# API unknown routes remain JSON 404s; SPA fallback never catches /api.
from fastapi.staticfiles import StaticFiles

DIST = ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        if path.startswith("api/") or path == "api":
            raise HTTPException(404, "API route not found")
        return FileResponse(DIST / "index.html")
