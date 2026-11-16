"""Real PDF ingestion/workflows and SQLite transactions; only Gemini is mocked."""

import copy
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

import pymupdf
import pytest
from sqlalchemy import select, func
from app.models import Allocation, Invoice, Run, Policy
from app.config import settings
from app.schemas import Extraction
from app.seed import SAMPLES
from app.services import workflow
from app.services.ai_extraction import ExtractionFailure
from conftest import fixture_data, upload_data


def pdf(data):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (40, 60),
        "\n".join(
            str(data.get(k) or "")
            for k in [
                "vendor_name",
                "invoice_number",
                "po_number",
                "invoice_date",
                "total",
            ]
        ),
    )
    content = doc.tobytes()
    doc.close()
    return content


def partial(number, amount):
    data = fixture_data(SAMPLES[3])
    data.update(invoice_number=number, total=amount, subtotal=amount)
    data["lines"][0]["amount"] = amount
    return data


class Provider:
    def __init__(self, data):
        self.data = data
        self.fail = set()
        self.calls = Counter()
        self.lock = Lock()
        self.active = self.peak = 0

    def extract(self, text, images):
        data = next(d for d in self.data if d["invoice_number"] in text)
        number = data["invoice_number"]
        with self.lock:
            self.calls[number] += 1
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            time.sleep(0.05)
            if number in self.fail:
                raise ExtractionFailure(
                    "Rate limited. Retry later.", "RATE_LIMIT", True
                )
            return Extraction.model_validate(copy.deepcopy(data)), {
                "provider": "batch-test"
            }
        finally:
            with self.lock:
                self.active -= 1


def batch(client, data, extra=()):
    return client.post(
        "/api/invoices/batch",
        files=[
            ("files", (d["invoice_number"] + ".pdf", pdf(d), "application/pdf"))
            for d in data
        ]
        + list(extra),
    )


def run(client, item):
    return client.get("/api/runs/" + item["submission"]["run_id"]).json()


@pytest.mark.parametrize("limit", [1, 2])
def test_ten_invoices_bounded_across_batches_and_single_uploads(
    workspace, monkeypatch, limit
):
    client, _, factory = workspace
    data = [partial("CAP-%02d" % i, "100.00") for i in range(10)]
    provider = Provider(data)
    monkeypatch.setattr(workflow, "GeminiProvider", lambda: provider)
    monkeypatch.setattr(settings, "invoice_processing_concurrency", limit)
    # Independent requests share the same global gate, not just per-batch pools.
    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(batch, client, data[:5])
        second = pool.submit(batch, client, data[5:9])
        single = pool.submit(
            client.post,
            "/api/invoices/upload",
            files={"file": ("last.pdf", pdf(data[9]), "application/pdf")},
        )
        responses = [first.result(), second.result(), single.result()]
    assert [r.status_code for r in responses] == [202, 202, 202]
    items = responses[0].json()["items"] + responses[1].json()["items"]
    items.append({"submission": responses[2].json()})
    assert all(run(client, i)["decision"] == "READY_FOR_APPROVAL" for i in items)
    assert len({i["submission"]["invoice_id"] for i in items}) == 10
    assert len({i["submission"]["document_id"] for i in items}) == 10
    assert len({i["submission"]["run_id"] for i in items}) == 10
    assert provider.peak == limit
    assert sum(provider.calls.values()) == 10
    assert (
        client.get("/api/purchase-orders/PO-1002").json()["remaining_minor"] == 400000
    )
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(Allocation)) == 2


def test_independent_pdf_validation_and_batch_limit(workspace, monkeypatch):
    client, fake, _ = workspace
    data = partial("MIX-001", "100.00")
    monkeypatch.setattr(workflow, "GeminiProvider", lambda: Provider([data]))
    many = pymupdf.open()
    for _ in range(4):
        many.new_page()
    response = batch(
        client,
        [data],
        [
            ("files", ("invalid.pdf", b"not a PDF", "application/pdf")),
            ("files", ("pages.pdf", many.tobytes(), "application/pdf")),
            (
                "files",
                (
                    "large.pdf",
                    b"%PDF" + b"x" * (settings.max_upload_mb * 1024 * 1024),
                    "application/pdf",
                ),
            ),
        ],
    )
    items = response.json()["items"]
    assert response.status_code == 202
    assert run(client, items[0])["decision"] == "READY_FOR_APPROVAL"
    assert all(i.get("error") for i in items[1:])
    assert items[1]["error"] == "The uploaded file is not a PDF"
    assert "page" in items[2]["error"].lower()
    assert "MB" in items[3]["error"]
    assert len(fake.calls) == 0
    assert batch(client, [data] * 11).status_code == 422
    assert client.post("/api/invoices/batch").status_code == 422


def test_exact_duplicate_in_batch_shares_active_run_and_obligation(workspace):
    client, fake, factory = workspace
    content = client.get("/api/demo/sample-invoices/happy-path").content
    response = client.post(
        "/api/invoices/batch",
        files=[("files", ("copy.pdf", content, "application/pdf"))] * 2,
    )
    a, b = response.json()["items"]
    assert a["submission"]["run_id"] == b["submission"]["run_id"]
    assert a["submission"]["invoice_id"] == b["submission"]["invoice_id"]
    assert b["submission"]["disposition"] == "ALREADY_PROCESSING"
    assert run(client, a)["decision"] == "READY_FOR_APPROVAL"
    assert len(fake.calls) == 1
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(Run)) == 1


def test_business_duplicate_different_documents_never_creates_two_payables(
    workspace, monkeypatch
):
    client, _, factory = workspace
    data = partial("SAME-BUSINESS", "2000.00")
    monkeypatch.setattr(workflow, "GeminiProvider", lambda: Provider([data]))
    items = batch(client, [data, data]).json()["items"]
    ids = {run(client, i)["invoice_id"] for i in items}
    with factory() as s:
        canonical = s.scalars(
            select(Invoice).where(
                Invoice.number == data["invoice_number"],
                Invoice.canonical_key.is_not(None),
            )
        ).all()
        assert len(canonical) == 1
    # A simultaneous identity conflict may fail or link, but only one payable exists.
    approvals = [
        client.post(
            "/api/invoices/" + i + "/approve",
            json={"reason": "Independent AP verification of source and controls"},
        )
        for i in ids
    ]
    assert sum(r.status_code == 200 for r in approvals) == 1
    assert (
        client.get("/api/purchase-orders/PO-1002").json()["remaining_minor"] == 200000
    )


def test_provider_failure_retry_preserves_identity_audit_and_successes(
    workspace, monkeypatch
):
    client, _, factory = workspace
    data = [partial("OK-001", "100.00"), partial("FAIL-001", "100.00")]
    provider = Provider(data)
    provider.fail.add("FAIL-001")
    monkeypatch.setattr(workflow, "GeminiProvider", lambda: provider)
    items = batch(client, data).json()["items"]
    assert run(client, items[0])["decision"] == "READY_FOR_APPROVAL"
    assert run(client, items[1])["status"] == "FAILED"
    previous = items[1]["submission"]
    provider.fail.clear()
    retried = client.post("/api/runs/" + previous["run_id"] + "/retry")
    assert retried.status_code == 202
    assert retried.json()["invoice_id"] == previous["invoice_id"]
    assert retried.json()["run_id"] != previous["run_id"]
    assert (
        client.get("/api/runs/" + retried.json()["run_id"]).json()["decision"]
        == "READY_FOR_APPROVAL"
    )
    assert run(client, items[1])["status"] == "FAILED"
    assert provider.calls == {"OK-001": 1, "FAIL-001": 2}
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(Run)) == 3
        assert s.scalar(select(func.count()).select_from(Allocation)) == 2


def test_batch_same_po_concurrent_approval_revalidates_balance(workspace, monkeypatch):
    client, _, _ = workspace
    data = [partial("PO-RACE-07", "2000.00"), partial("PO-RACE-08", "2500.00")]
    monkeypatch.setattr(workflow, "GeminiProvider", lambda: Provider(data))
    items = batch(client, data).json()["items"]
    assert all(run(client, i)["decision"] == "READY_FOR_APPROVAL" for i in items)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda i: client.post(
                    "/api/invoices/" + i["submission"]["invoice_id"] + "/approve",
                    json={"reason": "Reviewed source and current PO authorization"},
                ),
                items,
            )
        )
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert client.get("/api/purchase-orders/PO-1002").json()["remaining_minor"] in [
        150000,
        200000,
    ]


def test_approved_exact_duplicate_batch_is_blocked(workspace):
    client, fake, _ = workspace
    content = client.get("/api/demo/sample-invoices/happy-path").content
    first = upload_data(client, fake, content=content)
    assert (
        client.post(
            "/api/invoices/" + first["invoice_id"] + "/approve",
            json={"reason": "Source and financial controls independently verified"},
        ).status_code
        == 200
    )
    items = client.post(
        "/api/invoices/batch",
        files=[("files", ("approved.pdf", content, "application/pdf"))] * 2,
    ).json()["items"]
    assert all(run(client, i)["decision"] == "BLOCKED" for i in items)
    assert client.get("/api/purchase-orders/PO-1001").json()["remaining_minor"] == 0


def test_optional_note_partial_approval_then_second_exceeds_balance(workspace):
    client, fake, _ = workspace
    data = partial("QA-2026-07", "2000.00")
    data["warnings"] = ["Quantity and unit price were not provided for the line item."]
    first = upload_data(client, fake, data)
    result = client.get("/api/runs/" + first["run_id"]).json()
    assert result["decision"] == "READY_FOR_APPROVAL"
    assert result["result"]["checks"]
    assert (
        client.post(
            "/api/invoices/" + first["invoice_id"] + "/approve",
            json={
                "reason": "Verified printed line amount and partial PO authorization"
            },
        ).status_code
        == 200
    )
    assert (
        client.get("/api/purchase-orders/PO-1002").json()["remaining_minor"] == 200000
    )
    second = upload_data(client, fake, partial("QA-2026-08", "2500.00"))
    result = client.get("/api/runs/" + second["run_id"]).json()
    assert result["decision"] == "NEEDS_REVIEW"
    assert "PO_BALANCE_EXCEEDED" in result["result"]["reason_codes"]


@pytest.mark.parametrize(
    "warning",
    [
        "Quantity and unit price were not provided for the line item. Total is uncertain.",
        "Quantity is unreadable.",
    ],
)
def test_optional_note_cannot_waive_ambiguous_values(workspace, warning):
    client, fake, _ = workspace
    data = partial("WARN-001", "2000.00")
    data["warnings"] = [warning]
    submission = upload_data(client, fake, data)
    assert (
        client.get("/api/runs/" + submission["run_id"]).json()["decision"]
        == "NEEDS_REVIEW"
    )


@pytest.mark.parametrize(
    "amount,percentage,absolute,decision",
    [
        ("2900.00", "2", 5000, "NEEDS_REVIEW"),
        ("2975.00", "2", 5000, "READY_FOR_APPROVAL"),
        ("2900.00", "4", 10000, "READY_FOR_APPROVAL"),
    ],
)
def test_final_variance_uses_pinned_policy(
    workspace, amount, percentage, absolute, decision
):
    client, fake, factory = workspace
    with factory() as s:
        policy = s.get(Policy, 1)
        policy.percentage = percentage
        policy.absolute_minor = absolute
        s.commit()
    data = fixture_data(SAMPLES[1])
    data.update(
        invoice_number="QA-FINAL", po_number="PO-2001", total=amount, subtotal=amount
    )
    data["lines"][0]["amount"] = str(int(amount.split(".")[0]) - 500) + ".00"
    submission = upload_data(client, fake, data)
    assert (
        client.get("/api/runs/" + submission["run_id"]).json()["decision"] == decision
    )
