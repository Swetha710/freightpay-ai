import csv
import hashlib
import io
import zipfile
from pathlib import Path
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    UploadFile,
    BackgroundTasks,
)
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from .. import database as db
from ..database import now
from ..config import settings
from ..models import (
    Invoice,
    ReviewDraft,
    NonPOReview,
    SupportingEvidence,
    Document,
    uid,
)
from ..schemas import (
    DraftUpdate,
    NonPOSubmission,
    ManagerAuthorization,
    Action,
    BulkDocuments,
)
from ..api_support import fetch, mutable, write_lock, audit
from ..services import workflow
from ..services.document_extraction import inspect_pdf
from ..services.controls import minor
from ..services.non_po import fingerprint

router = APIRouter()
EDITABLE = {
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


def role(request, required):
    selected = request.headers.get("X-Demo-Role", "ANALYST")
    if selected != required:
        raise HTTPException(
            403,
            f"Switch to the simulated {required.lower()} role for this action. Demo roles are not production authentication.",
        )
    return (
        "demo.manager@freightpay.local"
        if required == "MANAGER"
        else "demo.analyst@freightpay.local"
    )


def schedule(session, invoice, background):
    run = workflow.create_run(session, invoice)
    invoice.lifecycle, invoice.decision = "PENDING", None
    session.commit()
    background.add_task(workflow.execute, run.id)
    return {"invoice_id": invoice.id, "run_id": run.id}


@router.get("/invoices/{invoice_id}/draft")
def get_draft(invoice_id: str, session: Session = Depends(db.get_session)):
    fetch(session, Invoice, invoice_id)
    draft = session.get(ReviewDraft, invoice_id)
    return (
        {
            "values": draft.values,
            "note": draft.note,
            "revision": draft.revision,
            "updated_at": draft.updated_at,
        }
        if draft
        else {"values": {}, "note": "", "revision": 0, "updated_at": None}
    )


@router.put("/invoices/{invoice_id}/draft")
def save_draft(
    invoice_id: str, body: DraftUpdate, session: Session = Depends(db.get_session)
):
    write_lock(session)
    invoice = fetch(session, Invoice, invoice_id)
    mutable(session, invoice)
    if set(body.values) - EDITABLE:
        raise HTTPException(422, "Draft contains unsupported fields")
    draft = session.get(ReviewDraft, invoice_id)
    if body.revision != (draft.revision if draft else 0):
        raise HTTPException(
            409,
            "A newer review draft exists. Reload it before saving to avoid losing another reviewer's changes.",
        )
    if draft is None:
        draft = ReviewDraft(invoice_id=invoice_id)
        session.add(draft)
    draft.values, draft.note, draft.revision, draft.updated_at = (
        body.values,
        body.note,
        body.revision + 1,
        now(),
    )
    session.commit()
    return {
        "values": draft.values,
        "note": draft.note,
        "revision": draft.revision,
        "updated_at": draft.updated_at,
    }


@router.post("/invoices/{invoice_id}/evidence", status_code=201)
async def attach_evidence(
    invoice_id: str,
    file: UploadFile,
    request: Request,
    session: Session = Depends(db.get_session),
):
    actor = role(request, "ANALYST")
    content = await file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, "Supporting evidence must be at most 5 MB")
    inspect_pdf(content)
    write_lock(session)
    invoice = fetch(session, Invoice, invoice_id)
    mutable(session, invoice)
    ident = uid()
    directory = settings.storage_dir / "evidence"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (ident + ".pdf")
    path.write_bytes(content)
    record = SupportingEvidence(
        id=ident,
        invoice_id=invoice_id,
        filename=Path(file.filename or "evidence.pdf").name,
        path=str(path.resolve()),
        sha256=hashlib.sha256(content).hexdigest(),
        size=len(content),
    )
    session.add(record)
    audit(
        session,
        invoice_id,
        "EVIDENCE_ATTACHED",
        "Supporting PDF retained for expense review.",
        value={
            "evidence_id": ident,
            "filename": record.filename,
            "sha256": record.sha256,
        },
        actor=actor,
    )
    session.commit()
    return {
        "id": ident,
        "filename": record.filename,
        "sha256": record.sha256,
        "size": record.size,
        "created_at": record.created_at,
    }


@router.get("/evidence/{evidence_id}")
def evidence_document(evidence_id: str, session: Session = Depends(db.get_session)):
    evidence = fetch(session, SupportingEvidence, evidence_id)
    return FileResponse(
        evidence.path, media_type="application/pdf", filename=evidence.filename
    )


@router.post("/invoices/{invoice_id}/non-po/submit", status_code=202)
def submit_non_po(
    invoice_id: str,
    body: NonPOSubmission,
    request: Request,
    background: BackgroundTasks,
    session: Session = Depends(db.get_session),
):
    actor = role(request, "ANALYST")
    write_lock(session)
    invoice = fetch(session, Invoice, invoice_id)
    mutable(session, invoice)
    data = invoice.effective_data
    if not data:
        raise HTTPException(
            409, "Complete extraction before reviewing a Non-PO expense"
        )
    if data.get("po_number"):
        raise HTTPException(
            409,
            "The source has a PO reference. Resolve that PO before using Non-PO review; it cannot be bypassed.",
        )
    ids = list(dict.fromkeys(body.evidence_ids))
    records = session.scalars(
        select(SupportingEvidence).where(
            SupportingEvidence.id.in_(ids), SupportingEvidence.invoice_id == invoice_id
        )
    ).all()
    if len(records) != len(ids):
        raise HTTPException(
            422, "Every evidence attachment must belong to this invoice"
        )
    review = session.get(NonPOReview, invoice_id)
    previous = (
        {
            "status": review.status,
            "fingerprint": review.fingerprint,
            "authorized_by": review.authorized_by,
            "authorized_minor": review.authorized_minor,
        }
        if review
        else {}
    )
    if review is None:
        review = NonPOReview(invoice_id=invoice_id)
        session.add(review)
    review.status = "SUBMITTED"
    review.category = body.category
    review.justification = body.justification.strip()
    review.reference = body.reference.strip()
    review.evidence_ids = ids
    review.confirmed_no_po = True
    review.fingerprint = fingerprint(data)
    review.requested_by = actor
    review.requested_at = now()
    review.authorized_by = None
    review.authorized_at = None
    review.authorized_minor = None
    review.manager_note = None
    audit(
        session,
        invoice_id,
        "NON_PO_SUBMITTED",
        review.justification,
        previous=previous,
        value={
            "category": review.category,
            "reference": review.reference,
            "evidence_ids": ids,
            "fingerprint": review.fingerprint,
        },
        actor=actor,
    )
    return schedule(session, invoice, background)


@router.post("/invoices/{invoice_id}/non-po/authorize", status_code=202)
def authorize_non_po(
    invoice_id: str,
    body: ManagerAuthorization,
    request: Request,
    background: BackgroundTasks,
    session: Session = Depends(db.get_session),
):
    actor = role(request, "MANAGER")
    write_lock(session)
    invoice = fetch(session, Invoice, invoice_id)
    mutable(session, invoice)
    review = fetch(session, NonPOReview, invoice_id)
    if review.status != "SUBMITTED":
        raise HTTPException(
            409,
            "The analyst must submit a current Non-PO request before manager authorization",
        )
    if review.fingerprint != fingerprint(invoice.effective_data):
        raise HTTPException(
            409,
            "Invoice fields changed. Ask the analyst to resubmit the expense with current evidence.",
        )
    amount = minor(body.authorized_amount)
    if (
        amount is None
        or invoice.total_minor is None
        or amount != invoice.total_minor
        or amount <= 0
    ):
        raise HTTPException(
            422,
            "Manager authorization must equal the current positive invoice total, in USD",
        )
    review.status = "AUTHORIZED"
    review.authorized_by = actor
    review.authorized_at = now()
    review.authorized_minor = amount
    review.manager_note = body.reason
    audit(
        session,
        invoice_id,
        "NON_PO_AUTHORIZED",
        body.reason,
        value={
            "fingerprint": review.fingerprint,
            "authorized_minor": amount,
            "category": review.category,
            "evidence_ids": review.evidence_ids,
        },
        actor=actor,
    )
    return schedule(session, invoice, background)


@router.post("/invoices/{invoice_id}/non-po/decline", status_code=202)
def decline_non_po(
    invoice_id: str,
    body: Action,
    request: Request,
    background: BackgroundTasks,
    session: Session = Depends(db.get_session),
):
    actor = role(request, "MANAGER")
    write_lock(session)
    invoice = fetch(session, Invoice, invoice_id)
    mutable(session, invoice)
    review = fetch(session, NonPOReview, invoice_id)
    if review.status != "SUBMITTED":
        raise HTTPException(409, "Only a submitted request may be declined")
    review.status = "DECLINED"
    review.manager_note = body.reason
    audit(session, invoice_id, "NON_PO_DECLINED", body.reason, actor=actor)
    return schedule(session, invoice, background)


@router.post("/documents/zip")
def bulk_documents(body: BulkDocuments, session: Session = Depends(db.get_session)):
    invoices = session.scalars(
        select(Invoice).where(Invoice.id.in_(body.invoice_ids))
    ).all()
    if len(invoices) != len(set(body.invoice_ids)):
        raise HTTPException(404, "One or more selected invoices do not exist")
    docs = [
        (inv, session.get(Document, inv.document_id))
        for inv in invoices
        if inv.document_id
    ]
    if sum(doc.size for _, doc in docs) > 50 * 1024 * 1024:
        raise HTTPException(
            413, "Selected PDFs exceed 50 MB; download a smaller selection"
        )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for invoice, doc in docs:
            safe = doc.filename.replace("\\", "/").split("/")[-1]
            archive.write(doc.path, arcname=invoice.id + "-" + safe)
        archive.writestr(
            "README.txt",
            "Original uploaded PDFs. Historical seed invoices without documents are omitted. No payments are executed.",
        )
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=freightpay-invoices.zip"},
    )


def safe_csv(value):
    text = str(value) if value is not None else ""
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def csv_response(columns, rows, filename):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([safe_csv(cell) for cell in row])
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/reports/invoices.csv")
def export_invoices(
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
    session: Session = Depends(db.get_session),
):
    from ..services.reporting import filtered

    rows = session.execute(
        filtered(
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
        ).limit(10001)
    ).all()
    if len(rows) > 10000:
        raise HTTPException(
            413, "Export exceeds 10,000 records. Narrow the filters and try again."
        )
    from decimal import Decimal

    return csv_response(
        [
            "invoice_id",
            "invoice_number",
            "supplier",
            "po_number",
            "total_usd",
            "decision",
            "lifecycle",
            "created_at",
        ],
        [
            (
                i.id,
                i.number,
                name or (i.effective_data or {}).get("vendor_name"),
                i.po_id,
                str(Decimal(i.total_minor) / 100) if i.total_minor is not None else "",
                i.decision,
                i.lifecycle,
                i.created_at,
            )
            for i, name, _ in rows
        ],
        "freightpay-invoices.csv",
    )


@router.get("/reports/vendors.csv")
def export_vendors(
    date_from: str | None = None,
    date_to: str | None = None,
    session: Session = Depends(db.get_session),
):
    from ..services.reporting import analytics
    from decimal import Decimal

    vendors = analytics(session, date_from, date_to)["vendors"]
    return csv_response(
        [
            "supplier",
            "invoices",
            "approved_usd",
            "pending_usd",
            "exceptions",
            "duplicates",
        ],
        [
            (
                v["vendor_name"],
                v["total_invoices"],
                str(Decimal(v["approved_minor"]) / 100),
                str(Decimal(v["pending_minor"]) / 100),
                v["exceptions"],
                v["duplicates"],
            )
            for v in vendors
        ],
        "freightpay-vendors.csv",
    )


@router.get("/demo/supporting-evidence/repair-work-order")
def demo_work_order():
    from ..seed import generate_work_order

    directory = Path(__file__).resolve().parents[3] / "data" / "sample_evidence"
    generate_work_order(directory)
    return FileResponse(
        directory / "repair-work-order.pdf",
        media_type="application/pdf",
        filename="repair-work-order.pdf",
    )
