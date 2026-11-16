from concurrent.futures import ThreadPoolExecutor
import pymupdf as fitz
import pytest
from sqlalchemy import select, func
from app.models import Allocation
from app.seed import SAMPLES
from app.services.ai_extraction import GeminiProvider
from app.services import workflow
from app.config import settings
from conftest import fixture_data, upload_data


@pytest.mark.parametrize("sample", SAMPLES, ids=[s["id"] for s in SAMPLES])
def test_all_demo_scenarios(workspace, sample):
    client, fake, factory = workspace
    data = fixture_data(sample)
    content = client.get("/api/demo/sample-invoices/" + sample["id"]).content
    submission = upload_data(client, fake, data, content)
    run = client.get("/api/runs/" + submission["run_id"]).json()
    assert run["status"] == "COMPLETED", run
    assert run["decision"] == sample["expected"], run["result"]
    assert len(run["events"]) >= 9
    assert all(e["status"] != "RUNNING" for e in run["events"])
    if sample["id"] == "scanned-missing-po":
        assert fake.calls[0]["image_pages"] == [1]
        assert len(run["result"]["candidates"]) == 2
        corrected = client.post(
            "/api/invoices/" + submission["invoice_id"] + "/confirm-po",
            json={
                "po_id": "PO-2001",
                "reason": "Procurement confirms shipment authorization",
            },
        )
        assert corrected.status_code == 202, corrected.text
        rerun = client.get("/api/runs/" + corrected.json()["run_id"]).json()
        assert rerun["decision"] == "READY_FOR_APPROVAL", rerun
        detail = client.get("/api/invoices/" + submission["invoice_id"]).json()
        assert detail["original_extraction"]["po_number"] is None
        assert detail["effective_data"]["po_number"] == "PO-2001"
        assert detail["audit"] and len(detail["runs"]) == 2
    if sample["id"] == "business-duplicate":
        inv = client.get("/api/invoices/" + submission["invoice_id"]).json()
        assert inv["original_invoice_id"] == "seed-approved-014"
        assert (
            client.post(
                "/api/invoices/" + inv["id"] + "/approve",
                json={"reason": "Attempt generic override"},
            ).status_code
            == 409
        )
    if sample["id"] == "unauthorized-charge":
        checks = {c["code"]: c["status"] for c in run["result"]["checks"]}
        assert checks["AMOUNT_TOLERANCE"] == "PASS"
        assert checks["UNAUTHORIZED_CHARGE"] == "FAIL"
        assert checks["PO_BALANCE_EXCEEDED"] == "FAIL"


def test_approval_allocates_once_and_reprocess_excludes_self(workspace):
    client, fake, factory = workspace
    uploaded = upload_data(client, fake)
    ident = uploaded["invoice_id"]
    retry = client.post("/api/invoices/" + ident + "/reprocess")
    assert retry.status_code == 202
    assert (
        client.get("/api/runs/" + retry.json()["run_id"]).json()["decision"]
        == "READY_FOR_APPROVAL"
    )
    assert (
        client.get("/api/purchase-orders/PO-1001").json()["remaining_minor"] == 500000
    )
    for _ in range(2):
        response = client.post(
            "/api/invoices/" + ident + "/approve",
            json={"reason": "Verified source and all controls"},
        )
        assert response.status_code == 200, response.text
    assert response.json()["idempotent"] is True
    assert client.get("/api/purchase-orders/PO-1001").json()["remaining_minor"] == 0
    with factory() as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(Allocation)
                .where(Allocation.invoice_id == ident)
            )
            == 1
        )


def test_exact_completed_submission_links_existing_invoice(workspace):
    client, fake, _ = workspace
    content = client.get("/api/demo/sample-invoices/happy-path").content
    first = upload_data(client, fake, content=content)
    calls = len(fake.calls)
    second = upload_data(client, fake, content=content)
    assert second["invoice_id"] == first["invoice_id"]
    assert second["run_id"] == first["run_id"]
    assert second["disposition"] == "LINKED_EXISTING"
    assert len(fake.calls) == calls
    assert (
        client.get("/api/runs/" + second["run_id"]).json()["decision"]
        == "READY_FOR_APPROVAL"
    )


def test_revision_different_hash_requires_review(workspace):
    client, fake, _ = workspace
    data = fixture_data(SAMPLES[2])
    data["total"] = "2100"
    data["subtotal"] = "2100"
    data["lines"][0]["amount"] = "2100"
    uploaded = upload_data(client, fake, data)
    run = client.get("/api/runs/" + uploaded["run_id"]).json()
    assert run["decision"] == "NEEDS_REVIEW"
    assert "POSSIBLE_INVOICE_REVISION" in run["result"]["reason_codes"]


@pytest.mark.parametrize(
    "change,expected",
    [
        ({"invoice_number": None}, "NEEDS_REVIEW"),
        ({"currency": "EUR"}, "NEEDS_REVIEW"),
        ({"tax": "20"}, "NEEDS_REVIEW"),
        ({"vendor_name": "No Such Carrier"}, "NEEDS_REVIEW"),
        ({"vendor_name": "IronGate Fleet Services"}, "BLOCKED"),
    ],
)
def test_exception_controls(workspace, change, expected):
    client, fake, _ = workspace
    data = fixture_data()
    data.update(change)
    uploaded = upload_data(client, fake, data)
    run = client.get("/api/runs/" + uploaded["run_id"]).json()
    assert run["decision"] == expected, run


def test_valid_partial_and_current_balance_recheck(workspace):
    client, fake, _ = workspace
    data = fixture_data(SAMPLES[3])
    data.update(total="3000", subtotal="3000")
    data["lines"][0]["amount"] = "3000"
    first = upload_data(client, fake, data)
    data["invoice_number"] = "OTHER-PARTIAL-003"
    second = upload_data(client, fake, data)
    assert (
        client.get("/api/runs/" + first["run_id"]).json()["decision"]
        == "READY_FOR_APPROVAL"
    )
    assert (
        client.get("/api/runs/" + second["run_id"]).json()["decision"]
        == "READY_FOR_APPROVAL"
    )

    def approve(ident):
        return client.post(
            "/api/invoices/" + ident + "/approve",
            json={"reason": "Review complete; approve freight"},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(approve, [first["invoice_id"], second["invoice_id"]]))
    assert sorted(statuses) == [200, 409]
    assert (
        client.get("/api/purchase-orders/PO-1002").json()["remaining_minor"] == 100000
    )


def test_same_number_different_vendor_is_not_business_duplicate(workspace):
    client, fake, _ = workspace
    upload_data(client, fake)
    data = fixture_data(SAMPLES[1])
    data["invoice_number"] = SAMPLES[0]["number"]
    data["po_number"] = "PO-2001"
    uploaded = upload_data(client, fake, data)
    assert (
        client.get("/api/runs/" + uploaded["run_id"]).json()["decision"]
        == "READY_FOR_APPROVAL"
    )


def test_model_failure_retry_keeps_logical_identity(workspace):
    client, fake, _ = workspace
    fake.error = RuntimeError(
        "AI extraction failed after three attempts: APITimeoutError. Retry."
    )
    uploaded = upload_data(client, fake)
    run = client.get("/api/runs/" + uploaded["run_id"]).json()
    assert run["status"] == "FAILED" and run["decision"] is None
    assert any(e["status"] == "SKIPPED" for e in run["events"])
    fake.error = None
    retry = client.post("/api/runs/" + run["id"] + "/retry")
    assert retry.status_code == 202
    assert retry.json()["invoice_id"] == uploaded["invoice_id"]
    assert (
        client.get("/api/runs/" + retry.json()["run_id"]).json()["decision"]
        == "READY_FOR_APPROVAL"
    )


def test_missing_real_key_is_explicit(workspace, monkeypatch):
    client, fake, _ = workspace
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(workflow, "GeminiProvider", GeminiProvider)
    uploaded = upload_data(client, fake)
    run = client.get("/api/runs/" + uploaded["run_id"]).json()
    assert run["status"] == "FAILED"
    assert "GEMINI_API_KEY" in run["error"]
    assert run["decision"] is None


def test_policy_versions_are_immutable(workspace):
    client, fake, _ = workspace
    uploaded = upload_data(client, fake)
    assert (
        client.put(
            "/api/policies",
            json={"percentage": "1", "absolute_minor": 2000, "arithmetic_minor": 1},
        ).status_code
        == 200
    )
    assert client.get("/api/policies").json()[0]["version"] == 2
    assert client.get("/api/runs/" + uploaded["run_id"]).json()["policy_version"] == 1
    assert (
        client.put(
            "/api/policies",
            json={"percentage": "-1", "absolute_minor": 2000, "arithmetic_minor": 1},
        ).status_code
        == 422
    )


def test_pdf_validation_auth_and_reset_guard(workspace, monkeypatch):
    client, _, _ = workspace
    assert (
        client.post(
            "/api/invoices/upload",
            files={"file": ("fake.pdf", b"Not a PDF", "application/pdf")},
        ).status_code
        == 422
    )
    doc = fitz.open()
    for _ in range(4):
        doc.new_page()
    assert (
        client.post(
            "/api/invoices/upload",
            files={"file": ("large.pdf", doc.tobytes(), "application/pdf")},
        ).status_code
        == 422
    )
    doc.close()
    assert (
        client.post(
            "/api/demo/reset", json={"confirmation": "RESET SYNTHETIC DATA"}
        ).status_code
        == 403
    )
    monkeypatch.setattr(settings, "access_token", "test-token")
    assert client.get("/api/policies").status_code == 401
    assert (
        client.get(
            "/api/policies", headers={"Authorization": "Bearer test-token"}
        ).status_code
        == 200
    )


def test_scanned_sample_has_no_text(workspace):
    client, _, _ = workspace
    content = client.get("/api/demo/sample-invoices/scanned-missing-po").content
    with fitz.open(stream=content, filetype="pdf") as doc:
        assert not "".join(p.get_text() for p in doc).strip()
        assert doc[0].get_images()
