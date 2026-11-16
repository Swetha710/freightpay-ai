from copy import deepcopy
import logging
import re
from decimal import Decimal
import time
from threading import Condition
from sqlalchemy import select, delete, text
from .. import database as db
from ..database import now
from ..models import Invoice, InvoiceLine, Run, Event, Policy, Document, Vendor, Audit
from ..schemas import Extraction
from ..config import settings
from .document_extraction import read_document
from .ai_extraction import GeminiProvider
from .decision_engine import evaluate, safe_minor
from .explanations import explain_result
from .controls import check, decision, match_vendor, normalize_number
from .duplicate_detection import business_invoice, active_run, allocated

logger = logging.getLogger("freightpay.workflow")
STAGES = [
    "Document understanding",
    "Structured extraction",
    "Identity resolution",
    "Invoice validation",
    "Vendor validation",
    "Duplicate detection",
    "PO matching",
    "Financial policy",
    "Source evidence",
    "Decision",
]


def create_run(session, invoice):
    existing = session.scalar(
        select(Run).where(
            Run.invoice_id == invoice.id, Run.status.in_(["PENDING", "RUNNING"])
        )
    )
    if existing:
        raise ValueError("An execution is already active for this invoice")
    version = session.scalar(select(Policy.version).order_by(Policy.version.desc()))
    run = Run(
        invoice_id=invoice.id, document_id=invoice.document_id, policy_version=version
    )
    session.add(run)
    session.flush()
    return run


def begin_event(run_id, stage):
    with db.SessionLocal() as session:
        run = session.get(Run, run_id)
        run.status, run.stage = "RUNNING", stage
        event = Event(
            run_id=run_id,
            stage=stage,
            status="RUNNING",
            summary="Processing " + stage.lower(),
        )
        session.add(event)
        session.commit()
        return event.id, time.perf_counter()


def finish_event(token, summary, evidence=None, status="COMPLETED"):
    event_id, started = token
    with db.SessionLocal() as session:
        event = session.get(Event, event_id)
        event.status, event.summary, event.evidence = status, summary, evidence or {}
        event.completed_at, event.duration_ms = (
            now(),
            int((time.perf_counter() - started) * 1000),
        )
        session.commit()


def reconcile_business_identity(session, invoice, run, data, metadata, started):
    """Adopt a failed canonical identity or link a completed existing invoice.

    Caller holds the write transaction. A provisional submission retains its own
    extraction, PDF and link; old runs are never rewritten or deleted.
    """
    vendor, _ = match_vendor(
        data.get("vendor_name"), session.scalars(select(Vendor)).all()
    )
    number = normalize_number(data.get("invoice_number"))
    key = f"{invoice.entity}|{vendor.id}|{number}" if vendor and number else None
    original = business_invoice(session, key, invoice.id)
    if original is None:
        # Claim the business identity while holding the same transaction used for
        # lookup, before another worker can begin its financial controls.
        invoice.canonical_key = key
        return invoice, "CONTINUE"
    if original.lifecycle == "APPROVED" or allocated(session, original):
        return invoice, "CONTINUE"
    pending = active_run(session, original.id, exclude_run_id=run.id)
    same_amount = original.total_minor is None or original.total_minor == safe_minor(
        data.get("total")
    )
    if not pending and not same_amount:
        # Revised totals stay a distinct, non-payable review submission.
        return invoice, "CONTINUE"
    previous = session.scalar(
        select(Run)
        .where(Run.invoice_id == original.id, Run.status == "COMPLETED")
        .order_by(Run.started_at.desc())
    )
    can_link = (
        original.lifecycle not in ("FAILED", "PENDING", "REJECTED")
        and previous
        and original.decision is not None
    )
    if not pending and not can_link and original.lifecycle != "FAILED":
        return invoice, "CONTINUE"
    invoice.original_invoice_id, invoice.canonical_key = original.id, None
    invoice.lifecycle, invoice.decision = "LINKED", None
    invoice.vendor_id, invoice.number, invoice.normalized_number = (
        vendor.id,
        data.get("invoice_number"),
        number,
    )
    invoice.total_minor = safe_minor(data.get("total"))
    session.add(
        Audit(
            invoice_id=original.id,
            run_id=run.id,
            action="BUSINESS_SUBMISSION_LINKED",
            reason="Matched the existing entity, vendor and normalized invoice number; no new payable obligation created.",
            value={
                "submission_invoice_id": invoice.id,
                "document_id": run.document_id,
                "previous_status": original.lifecycle,
            },
        )
    )
    if pending:
        # Extraction may be needed to discover a changed-layout identity, but no
        # second financial pipeline is allowed to run under the same identity.
        run.status, run.decision, run.error = (
            "FAILED",
            None,
            "This business invoice is already processing. Open its existing execution.",
        )
        run.completed_at, run.duration_ms = (
            now(),
            int((time.perf_counter() - started) * 1000),
        )
        run.extraction_metadata = metadata
        return invoice, "ACTIVE_CONFLICT"
    run.invoice_id = original.id
    if can_link:
        run.status, run.decision = "COMPLETED", original.decision
        run.result = deepcopy(previous.result)
        run.policy_version = previous.policy_version
        run.completed_at, run.duration_ms = (
            now(),
            int((time.perf_counter() - started) * 1000),
        )
        run.extraction_metadata = {**metadata, "linked_existing_invoice": original.id}
        return original, "LINKED_EXISTING"
    original.lifecycle, original.decision = "PENDING", None
    session.add(
        Audit(
            invoice_id=original.id,
            run_id=run.id,
            action="FAILED_BUSINESS_RETRY",
            reason="New document resumes the technically failed logical invoice identity.",
            value={"submission_invoice_id": invoice.id, "document_id": run.document_id},
        )
    )
    return original, "RETRY_EXISTING"


# Shared by single uploads, batches, corrections and retries. Never hold a
# database session while queued. Production runs one application worker (SQLite).
_capacity = Condition()
_active_executions = 0


def execute(run_id, provider=None):
    global _active_executions
    with _capacity:
        _capacity.wait_for(
            lambda: _active_executions < settings.invoice_processing_concurrency
        )
        _active_executions += 1
    try:
        return _execute(run_id, provider)
    finally:
        with _capacity:
            _active_executions -= 1
            _capacity.notify_all()


def _execute(run_id, provider=None):
    started, active = time.perf_counter(), None
    try:
        with db.SessionLocal() as session:
            run = session.get(Run, run_id)
            invoice = session.get(Invoice, run.invoice_id)
            path = session.get(Document, run.document_id or invoice.document_id).path
            saved, corrections = invoice.original_extraction, invoice.corrections
            previous = session.scalar(
                select(Run)
                .where(
                    Run.invoice_id == invoice.id,
                    Run.id != run_id,
                    Run.extraction_metadata.is_not(None),
                )
                .order_by(Run.started_at.desc())
            )
            previous_metadata = dict(previous.extraction_metadata) if previous else {}
        active = begin_event(run_id, STAGES[0])
        source, images, method = read_document(path)
        finish_event(
            active,
            f"Read invoice using {method} extraction.",
            {"method": method, "image_pages": [p for p, _ in images]},
        )
        active = begin_event(run_id, STAGES[1])
        if saved:
            extraction, metadata = (
                Extraction.model_validate(saved),
                {**previous_metadata, "reused_original": True},
            )
        else:
            extraction, metadata = (provider or GeminiProvider()).extract(
                source, images
            )
        data = extraction.model_dump()
        data.update(corrections)
        data = Extraction.model_validate(data).model_dump()
        metadata["method"] = method
        finish_event(
            active,
            "Validated structured invoice fields. Financial decisions are evaluated separately.",
            metadata,
        )
        active = begin_event(run_id, "Identity resolution")
        with db.SessionLocal() as session:
            if session.bind.dialect.name == "sqlite":
                session.execute(text("BEGIN IMMEDIATE"))
            run = session.get(Run, run_id)
            invoice = session.get(Invoice, run.invoice_id)
            invoice.original_extraction = (
                invoice.original_extraction or extraction.model_dump()
            )
            invoice.effective_data = data
            invoice, disposition = reconcile_business_identity(
                session, invoice, run, data, metadata, started
            )
            if disposition in ("LINKED_EXISTING", "ACTIVE_CONFLICT"):
                evidence = {
                    "invoice_id": invoice.id,
                    "original_invoice_id": invoice.original_invoice_id,
                    "disposition": disposition,
                }
                session.commit()
                finish_event(
                    active,
                    "Linked to an existing invoice."
                    if disposition == "LINKED_EXISTING"
                    else "A matching business invoice is already processing.",
                    evidence,
                    "COMPLETED" if disposition == "LINKED_EXISTING" else "FAILED",
                )
                return
            if disposition == "RETRY_EXISTING":
                corrections = invoice.corrections
                data = Extraction.model_validate(
                    {**extraction.model_dump(), **corrections}
                ).model_dump()
            session.commit()
            finish_event(
                active,
                "Existing identity resumed after technical failure."
                if disposition == "RETRY_EXISTING"
                else "Logical identity resolved without a conflicting active run.",
                {"invoice_id": invoice.id, "disposition": disposition},
            )
            if invoice.original_extraction is None:
                invoice.original_extraction = extraction.model_dump()
            invoice.effective_data = data
            session.execute(
                delete(InvoiceLine).where(InvoiceLine.invoice_id == invoice.id)
            )
            for line in data["lines"]:
                session.add(
                    InvoiceLine(
                        invoice_id=invoice.id,
                        description=line["description"],
                        category=line["category"],
                        amount_minor=safe_minor(line["amount"]),
                        quantity=line["quantity"],
                        unit_price=line["unit_price"],
                    )
                )
            policy = session.get(Policy, run.policy_version)

            def track(action, stage, controls):
                nonlocal active
                if action == "start":
                    session.commit()
                    active = begin_event(run_id, stage)
                    if (
                        stage == "Duplicate detection"
                        and session.bind.dialect.name == "sqlite"
                    ):
                        session.execute(text("BEGIN IMMEDIATE"))
                else:
                    session.commit()
                    failures = [c for c in controls if c["status"] == "FAIL"]
                    finish_event(
                        active,
                        f"{len(controls)} controls evaluated; {len(failures)} exceptions.",
                        {"checks": controls},
                        "WARNING" if failures else "COMPLETED",
                    )

            result = evaluate(session, invoice, data, policy, track)
            active = begin_event(run_id, "Source evidence")
            evidence_checks = []
            if method == "text":
                normalized_source = re.sub(r"\s+", " ", source.casefold()).replace(
                    ",", ""
                )
                for field in ("vendor_name", "invoice_number", "po_number", "total"):
                    value = data.get(field)
                    if value is not None and field not in corrections:
                        if field == "total":
                            tokens = re.findall(
                                r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])", normalized_source
                            )
                            found = any(
                                Decimal(token) == Decimal(str(value))
                                for token in tokens
                            )
                        else:
                            needle = re.sub(r"\s+", " ", str(value).casefold())
                            found = (
                                re.search(
                                    r"(?<!\w)" + re.escape(needle) + r"(?!\w)",
                                    normalized_source,
                                )
                                is not None
                            )
                        evidence_checks.append(
                            check(
                                "SOURCE_" + field.upper(),
                                found,
                                "Critical extracted value must be present in source text.",
                                actual=value,
                                evidence={"source": data["evidence"].get(field)},
                            )
                        )
            else:
                evidence_checks.append(
                    check(
                        "IMAGE_EVIDENCE",
                        True,
                        "Image-based extraction; verify against the original PDF. Model confidence is not a calibrated probability.",
                    )
                )
            result["checks"].extend(evidence_checks)
            result["decision"] = decision(result["checks"])
            result["reason_codes"] = [
                c["code"] for c in result["checks"] if c["status"] == "FAIL"
            ]
            result["next_action"] = (
                "Eligible for human approval. No payment will be executed."
                if result["decision"] == "READY_FOR_APPROVAL"
                else "Inspect exceptions, verify source evidence and resolve discrepancies before approval."
            )
            result = explain_result(result)
            invoice.decision, invoice.lifecycle = result["decision"], "PROCESSED"
            invoice.updated_at = now()
            run.extraction_metadata = metadata
            session.commit()
            finish_event(
                active,
                "Source identifiers checked against document evidence.",
                {"checks": evidence_checks},
                "WARNING"
                if any(c["status"] == "FAIL" for c in evidence_checks)
                else "COMPLETED",
            )
        active = begin_event(run_id, STAGES[-1])
        finish_event(
            active,
            result["decision"].replace("_", " "),
            {
                "reason_codes": result["reason_codes"],
                "next_action": result["next_action"],
            },
        )
        with db.SessionLocal() as session:
            run = session.get(Run, run_id)
            run.status, run.decision, run.result = (
                "COMPLETED",
                result["decision"],
                result,
            )
            run.completed_at, run.duration_ms = (
                now(),
                int((time.perf_counter() - started) * 1000),
            )
            session.commit()
    except Exception as error:
        logger.error(
            "workflow_failed run_id=%s error_type=%s", run_id, type(error).__name__
        )
        # Model/server errors may contain provider internals. Only expose our own safe errors.
        message = (
            str(error)
            if isinstance(error, RuntimeError)
            and str(error).startswith(("Configure GEMINI", "AI extraction failed"))
            else "Processing failed. Check model configuration and retry; see server logs for the error type."
        )
        if active:
            finish_event(
                active,
                message,
                {
                    "error_type": type(error).__name__,
                    "provider_code": getattr(error, "code", None),
                    "retryable": getattr(error, "retryable", None),
                },
                "FAILED",
            )
        with db.SessionLocal() as session:
            run = session.get(Run, run_id)
            run.status, run.error, run.decision, run.result = (
                "FAILED",
                message,
                None,
                None,
            )
            run.completed_at, run.duration_ms = (
                now(),
                int((time.perf_counter() - started) * 1000),
            )
            invoice = session.get(Invoice, run.invoice_id)
            invoice.decision, invoice.lifecycle = None, "FAILED"
            existing_stages = set(
                session.scalars(select(Event.stage).where(Event.run_id == run.id)).all()
            )
            for stage in STAGES:
                if stage not in existing_stages:
                    session.add(
                        Event(
                            run_id=run.id,
                            stage=stage,
                            status="SKIPPED",
                            summary="Skipped because a prerequisite failed.",
                            completed_at=now(),
                            duration_ms=0,
                        )
                    )
            session.commit()
