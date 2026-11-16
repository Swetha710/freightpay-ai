from concurrent.futures import ThreadPoolExecutor
from threading import Event as ThreadEvent

import pytest
from sqlalchemy import select, func

from app.models import Invoice, Run, Event, Allocation, Document
from app.seed import SAMPLES
from app.services import workflow
from app.database import now
from conftest import fixture_data, upload_data


def snapshot(factory, invoice_id):
    with factory() as session:
        return {
            "invoices": session.scalar(select(func.count()).select_from(Invoice)),
            "canonical": session.scalar(
                select(func.count())
                .select_from(Invoice)
                .where(Invoice.canonical_key.is_not(None))
            ),
            "runs": session.scalars(
                select(Run).where(Run.invoice_id == invoice_id).order_by(Run.started_at)
            ).all(),
        }


def test_failed_exact_upload_reuses_identity_and_keeps_failed_events(workspace):
    client, fake, factory = workspace
    content = client.get("/api/demo/sample-invoices/happy-path").content
    fake.error = RuntimeError("AI extraction failed: test timeout")
    first = upload_data(client, fake, content=content)
    failed = client.get("/api/runs/" + first["run_id"]).json()
    assert failed["status"] == "FAILED" and failed["decision"] is None
    detail = client.get("/api/invoices/" + first["invoice_id"]).json()
    assert detail["total_minor"] is None
    count = snapshot(factory, first["invoice_id"])["invoices"]
    fake.error = None
    retry = upload_data(client, fake, content=content)
    assert retry["invoice_id"] == first["invoice_id"]
    assert retry["run_id"] != first["run_id"]
    assert retry["disposition"] == "RETRY_EXISTING"
    run = client.get("/api/runs/" + retry["run_id"]).json()
    assert run["status"] == "COMPLETED" and run["decision"] == "READY_FOR_APPROVAL", run
    assert "EXACT_DOCUMENT_DUPLICATE" not in run["result"]["reason_codes"]
    assert snapshot(factory, first["invoice_id"])["invoices"] == count
    assert client.get("/api/runs/" + first["run_id"]).json() == failed
    assert len(snapshot(factory, first["invoice_id"])["runs"]) == 2


@pytest.mark.parametrize("status", ["PENDING", "RUNNING"])
def test_exact_upload_never_starts_second_active_execution(workspace, status):
    client, fake, factory = workspace
    content = client.get("/api/demo/sample-invoices/happy-path").content
    first = upload_data(client, fake, content=content)
    with factory() as session:
        run = session.get(Run, first["run_id"])
        run.status = status
        inv = session.get(Invoice, first["invoice_id"])
        inv.lifecycle = "PENDING"
        session.commit()
    calls = len(fake.calls)
    count = snapshot(factory, first["invoice_id"])["invoices"]
    response = client.post(
        "/api/invoices/upload", files={"file": ("copy.pdf", content, "application/pdf")}
    )
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["invoice_id"] == first["invoice_id"]
    assert response.json()["detail"]["run_id"] == first["run_id"]
    assert len(fake.calls) == calls
    assert snapshot(factory, first["invoice_id"])["invoices"] == count


@pytest.mark.parametrize("sample", [SAMPLES[0], SAMPLES[1]], ids=["ready", "review"])
def test_exact_completed_upload_links_without_new_run_or_obligation(workspace, sample):
    client, fake, factory = workspace
    content = client.get("/api/demo/sample-invoices/" + sample["id"]).content
    first = upload_data(client, fake, fixture_data(sample), content)
    before = snapshot(factory, first["invoice_id"])
    calls = len(fake.calls)
    linked = upload_data(client, fake, content=content)
    assert (
        linked["invoice_id"] == first["invoice_id"]
        and linked["run_id"] == first["run_id"]
    )
    assert linked["disposition"] == "LINKED_EXISTING"
    after = snapshot(factory, first["invoice_id"])
    assert after["invoices"] == before["invoices"] and len(after["runs"]) == len(
        before["runs"]
    )
    assert len(fake.calls) == calls
    detail = client.get("/api/invoices/" + first["invoice_id"]).json()
    assert detail["audit"][0]["action"] == "DOCUMENT_SUBMISSION_LINKED"


def test_approved_exact_submission_is_blocked_and_allocation_preserved(workspace):
    client, fake, factory = workspace
    content = client.get("/api/demo/sample-invoices/happy-path").content
    first = upload_data(client, fake, content=content)
    assert (
        client.post(
            "/api/invoices/" + first["invoice_id"] + "/approve",
            json={"reason": "Verified approval"},
        ).status_code
        == 200
    )
    copy = upload_data(client, fake, content=content)
    assert copy["invoice_id"] != first["invoice_id"]
    run = client.get("/api/runs/" + copy["run_id"]).json()
    assert run["decision"] == "BLOCKED", run
    assert "EXACT_DOCUMENT_DUPLICATE" in run["result"]["reason_codes"]
    detail = client.get("/api/invoices/" + copy["invoice_id"]).json()
    assert detail["original_invoice_id"] == first["invoice_id"]
    assert detail["canonical_key"] is None
    assert (
        client.post(
            "/api/invoices/" + copy["invoice_id"] + "/approve",
            json={"reason": "Must not bypass duplicate"},
        ).status_code
        == 409
    )
    assert client.get("/api/purchase-orders/PO-1001").json()["remaining_minor"] == 0
    with factory() as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(Allocation)
                .where(Allocation.po_id == "PO-1001")
            )
            == 1
        )


def test_approved_business_duplicate_changed_layout_stays_blocked(workspace):
    client, fake, _ = workspace
    first = upload_data(client, fake)
    assert (
        client.post(
            "/api/invoices/" + first["invoice_id"] + "/approve",
            json={"reason": "Verified approval"},
        ).status_code
        == 200
    )
    second = upload_data(
        client, fake
    )  # Generated PDF bytes differ; business fields match.
    run = client.get("/api/runs/" + second["run_id"]).json()
    assert run["decision"] == "BLOCKED"
    assert "DUPLICATE_INVOICE" in run["result"]["reason_codes"]


@pytest.mark.parametrize("sample", [SAMPLES[0], SAMPLES[1]], ids=["ready", "review"])
def test_business_match_links_existing_invoice_without_new_obligation(
    workspace, sample
):
    client, fake, factory = workspace
    data = fixture_data(sample)
    first = upload_data(client, fake, data)
    before = snapshot(factory, first["invoice_id"])
    second = upload_data(client, fake, data)
    run = client.get("/api/runs/" + second["run_id"]).json()
    assert run["invoice_id"] == first["invoice_id"]
    assert run["decision"] == sample["expected"]
    linked = client.get("/api/invoices/" + second["invoice_id"]).json()
    assert linked["original_invoice_id"] == first["invoice_id"]
    assert linked["canonical_key"] is None and linked["lifecycle"] == "LINKED"
    assert snapshot(factory, first["invoice_id"])["canonical"] == before["canonical"]


def test_business_identity_after_late_technical_failure_is_resumed(
    workspace, monkeypatch
):
    client, fake, factory = workspace
    real_finish = workflow.finish_event
    raised = {"done": False}

    def fail_after_identity(token, *args, **kwargs):
        real_finish(token, *args, **kwargs)
        with factory() as session:
            event = session.get(Event, token[0])
            if event.stage == "Duplicate detection" and not raised["done"]:
                raised["done"] = True
                raise RuntimeError(
                    "Simulated worker failure after identity was persisted"
                )

    monkeypatch.setattr(workflow, "finish_event", fail_after_identity)
    first = upload_data(client, fake)
    first_run = client.get("/api/runs/" + first["run_id"]).json()
    assert first_run["status"] == "FAILED"
    old = client.get("/api/invoices/" + first["invoice_id"]).json()
    assert old["canonical_key"] and old["lifecycle"] == "FAILED"
    monkeypatch.setattr(workflow, "finish_event", real_finish)
    second = upload_data(client, fake)  # New hash, same entity/vendor/invoice number.
    run = client.get("/api/runs/" + second["run_id"]).json()
    assert run["invoice_id"] == first["invoice_id"]
    assert run["decision"] == "READY_FOR_APPROVAL", run
    assert "DUPLICATE_INVOICE" not in run["result"]["reason_codes"]
    assert client.get("/api/runs/" + first["run_id"]).json() == first_run
    assert (
        client.get("/api/invoices/" + second["invoice_id"]).json()["canonical_key"]
        is None
    )
    # A re-upload of that second document must now resolve through its run to root.
    with factory() as session:
        document = session.get(Document, second["document_id"])
        content = __import__("pathlib").Path(document.path).read_bytes()
    linked = upload_data(client, fake, content=content)
    assert linked["invoice_id"] == first["invoice_id"]
    again = client.post("/api/invoices/" + first["invoice_id"] + "/reprocess")
    assert again.status_code == 202, again.text
    assert (
        client.get("/api/runs/" + again.json()["run_id"]).json()["decision"]
        == "READY_FOR_APPROVAL"
    )


def test_legacy_independent_failed_hashes_are_not_financial_duplicates(workspace):
    client, fake, factory = workspace
    content = client.get("/api/demo/sample-invoices/happy-path").content
    fake.error = RuntimeError("AI extraction failed: unavailable")
    first = upload_data(client, fake, content=content)
    with factory() as session:
        original = session.get(Invoice, first["invoice_id"])
        extra = Invoice(document_id=original.document_id, lifecycle="FAILED")
        session.add(extra)
        session.flush()
        session.add(
            Run(
                invoice_id=extra.id,
                document_id=extra.document_id,
                status="FAILED",
                policy_version=1,
                error="Legacy technical failure",
                completed_at=now(),
            )
        )
        session.commit()
    fake.error = None
    retry = upload_data(client, fake, content=content)
    run = client.get("/api/runs/" + retry["run_id"]).json()
    assert run["decision"] == "READY_FOR_APPROVAL", run
    assert "EXACT_DOCUMENT_DUPLICATE" not in run["result"]["reason_codes"]


def test_concurrent_identical_first_uploads_create_one_execution(
    workspace, monkeypatch
):
    client, fake, factory = workspace
    content = client.get("/api/demo/sample-invoices/happy-path").content
    entered, release = ThreadEvent(), ThreadEvent()
    real_extract = fake.extract

    def pause(text, images):
        entered.set()
        assert release.wait(10)
        return real_extract(text, images)

    monkeypatch.setattr(fake, "extract", pause)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(
            client.post,
            "/api/invoices/upload",
            files={"file": ("one.pdf", content, "application/pdf")},
        )
        assert entered.wait(10)
        try:
            second = client.post(
                "/api/invoices/upload",
                files={"file": ("two.pdf", content, "application/pdf")},
            )
            assert second.status_code == 409, second.text
        finally:
            release.set()
        assert first.result(timeout=15).status_code == 202
    assert len(fake.calls) == 1


def test_changed_layout_cannot_run_financial_controls_concurrently(
    workspace, monkeypatch
):
    client, fake, factory = workspace
    entered, release = ThreadEvent(), ThreadEvent()
    real_begin = workflow.begin_event
    paused = {"done": False}

    def pause_first(run_id, stage):
        token = real_begin(run_id, stage)
        if stage == "Invoice validation" and not paused["done"]:
            paused["done"] = True
            entered.set()
            assert release.wait(10)
        return token

    monkeypatch.setattr(workflow, "begin_event", pause_first)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(upload_data, client, fake)
        assert entered.wait(10)
        try:
            second = upload_data(client, fake)
            run = client.get("/api/runs/" + second["run_id"]).json()
            assert run["status"] == "FAILED" and run["decision"] is None
            assert "already processing" in run["error"]
            assert not any(e["stage"] == "Financial policy" for e in run["events"])
            alias = client.get("/api/invoices/" + second["invoice_id"]).json()
            assert alias["canonical_key"] is None
            root = client.get("/api/invoices/" + alias["original_invoice_id"]).json()
            assert root["lifecycle"] == "PENDING"
        finally:
            release.set()
        original = first.result(timeout=15)
    result = client.get("/api/runs/" + original["run_id"]).json()
    assert result["decision"] == "READY_FOR_APPROVAL"
    with factory() as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(Invoice)
                .where(Invoice.canonical_key == "US-LOGISTICS|V-001|INV-2026-001")
            )
            == 1
        )


def test_different_amount_business_revision_is_not_silently_linked(workspace):
    client, fake, _ = workspace
    first = upload_data(client, fake)
    data = fixture_data()
    data["total"] = "4900"
    data["subtotal"] = "4900"
    data["lines"][0]["amount"] = "3900"
    revision = upload_data(client, fake, data)
    run = client.get("/api/runs/" + revision["run_id"]).json()
    assert run["invoice_id"] != first["invoice_id"]
    assert run["decision"] == "NEEDS_REVIEW"
    assert "POSSIBLE_INVOICE_REVISION" in run["result"]["reason_codes"]


def test_failed_lifecycle_cannot_bypass_existing_approved_allocation(workspace):
    client, fake, factory = workspace
    content = client.get("/api/demo/sample-invoices/happy-path").content
    first = upload_data(client, fake, content=content)
    assert (
        client.post(
            "/api/invoices/" + first["invoice_id"] + "/approve",
            json={"reason": "Verified approval"},
        ).status_code
        == 200
    )
    with factory() as session:
        inv = session.get(Invoice, first["invoice_id"])
        inv.lifecycle = "FAILED"
        inv.decision = None
        session.commit()
    duplicate = upload_data(client, fake, content=content)
    assert duplicate["invoice_id"] != first["invoice_id"]
    assert (
        client.get("/api/runs/" + duplicate["run_id"]).json()["decision"] == "BLOCKED"
    )
    assert client.get("/api/purchase-orders/PO-1001").json()["remaining_minor"] == 0


def test_reupload_of_changed_amount_revision_preserves_its_review_and_amount(workspace):
    client, fake, factory = workspace
    first = upload_data(client, fake)
    assert (
        client.post(
            "/api/invoices/" + first["invoice_id"] + "/approve",
            json={"reason": "Verified original"},
        ).status_code
        == 200
    )
    data = fixture_data()
    data["total"] = "4900"
    data["subtotal"] = "4900"
    data["lines"][0]["amount"] = "3900"
    revision = upload_data(client, fake, data)
    assert (
        client.get("/api/runs/" + revision["run_id"]).json()["decision"]
        == "NEEDS_REVIEW"
    )
    with factory() as session:
        doc = session.get(Document, revision["document_id"])
        content = __import__("pathlib").Path(doc.path).read_bytes()
    same = upload_data(client, fake, content=content)
    assert same["invoice_id"] == revision["invoice_id"]
    detail = client.get("/api/invoices/" + same["invoice_id"]).json()
    assert detail["total_minor"] == 490000 and detail["decision"] == "NEEDS_REVIEW"
