"""Reported D/G reproductions: PDFs differ, provider output is controlled."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import pytest
from sqlalchemy import select, func, text
from app.models import Allocation, Invoice
from app.services import workflow
from test_batch_upload import Provider, partial, batch, run, pdf

NOTE = {"reason": "Verified source document and financial authorization"}


def total(session):
    return session.scalar(
        select(func.sum(Allocation.amount_minor)).where(
            Allocation.po_id == "PO-1002", Allocation.status == "ACTIVE"
        )
    )


def prepare_d(workspace, monkeypatch):
    client, _, factory = workspace
    data = [partial("QA-2026-07", "2000.00"), partial("QA-2026-08", "2500.00")]
    provider = Provider(data)
    monkeypatch.setattr(workflow, "GeminiProvider", lambda: provider)
    items = batch(client, data).json()["items"]
    assert all(run(client, i)["decision"] == "READY_FOR_APPROVAL" for i in items)
    with factory() as s:
        assert total(s) == 600000
    return client, factory, items


def test_batch_d_sequential_committed_balance_and_no_second_allocation(
    workspace, monkeypatch
):
    client, factory, items = prepare_d(workspace, monkeypatch)
    a, b = [i["submission"]["invoice_id"] for i in items]
    assert client.post(f"/api/invoices/{a}/approve", json=NOTE).status_code == 200
    with factory() as s:
        assert total(s) == 800000
        assert s.get(Invoice, a).lifecycle == "APPROVED"
    assert (
        client.get("/api/purchase-orders/PO-1002").json()["remaining_minor"] == 200000
    )
    response = client.post(f"/api/invoices/{b}/approve", json=NOTE)
    assert response.status_code == 409
    with factory() as s:
        assert total(s) == 800000
        assert s.get(Invoice, b).lifecycle != "APPROVED"
        assert not s.scalar(select(Allocation.id).where(Allocation.invoice_id == b))


def test_batch_d_rejection_contract_requires_revalidation_and_amounts(
    workspace, monkeypatch
):
    client, _, items = prepare_d(workspace, monkeypatch)
    a, b = [i["submission"]["invoice_id"] for i in items]
    assert client.post(f"/api/invoices/{a}/approve", json=NOTE).status_code == 200
    response = client.post(f"/api/invoices/{b}/approve", json=NOTE)
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert "$2,500.00" in detail["message"] and "$2,000.00" in detail["message"]
    assert detail["revalidation_required"] is True
    assert detail["requested_minor"] == 250000 and detail["available_minor"] == 200000
    # Rejected stale approval eligibility must stay revoked after a reload.
    invoice = client.get(f"/api/invoices/{b}").json()
    assert invoice["decision"] == "NEEDS_REVIEW"
    assert (
        client.get("/api/runs/" + items[1]["submission"]["run_id"]).json()["decision"]
        == "READY_FOR_APPROVAL"
    )


def test_batch_d_simultaneous_approvals_never_overspend(workspace, monkeypatch):
    client, factory, items = prepare_d(workspace, monkeypatch)
    ids = [i["submission"]["invoice_id"] for i in items]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda i: client.post(f"/api/invoices/{i}/approve", json=NOTE), ids
            )
        )
    assert sorted(r.status_code for r in responses) == [200, 409]
    with factory() as s:
        assert total(s) in (800000, 850000)
        assert total(s) <= 1000000
        assert sum(s.get(Invoice, i).lifecycle == "APPROVED" for i in ids) == 1


@pytest.mark.parametrize("concurrent", [False, True])
@pytest.mark.parametrize("review", [False, True])
def test_batch_g_distinct_hashes_one_canonical_and_one_allocation(
    workspace, monkeypatch, concurrent, review
):
    client, _, factory = workspace
    data = partial("QA-BUSINESS-DUPLICATE", "2000.00")
    if review:
        data["warnings"] = ["Total needs independent source verification."]
    provider = Provider([data])
    monkeypatch.setattr(workflow, "GeminiProvider", lambda: provider)
    contents = [pdf(data) for _ in range(3)]
    assert len({hashlib.sha256(p).hexdigest() for p in contents}) == 3

    def upload(content):
        response = client.post(
            "/api/invoices/upload",
            files={"file": ("layout.pdf", content, "application/pdf")},
        )
        assert response.status_code == 202, response.text
        return response.json()

    if concurrent:
        with ThreadPoolExecutor(max_workers=3) as pool:
            submissions = list(pool.map(upload, contents))
    else:
        submissions = [upload(p) for p in contents]
    with factory() as s:
        records = s.scalars(
            select(Invoice).where(Invoice.normalized_number == data["invoice_number"])
        ).all()
        canonical = [i for i in records if i.canonical_key]
        assert len(canonical) == 1
        root = canonical[0].id
        assert all(i.id == root or i.original_invoice_id == root for i in records)
        assert s.execute(text("PRAGMA index_list(invoices)")).all()
    if review:
        # Review duplicates must link just as ready duplicates do, never approve.
        assert all(
            client.post(
                "/api/invoices/" + x["invoice_id"] + "/approve", json=NOTE
            ).status_code
            == 409
            for x in submissions
        )
        with factory() as s:
            assert total(s) == 600000
        return
    # Attempt every provisional ID and every ID resolved by batch polling.
    ids = {x["invoice_id"] for x in submissions}
    ids.update(
        client.get("/api/runs/" + x["run_id"]).json()["invoice_id"] for x in submissions
    )
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = list(
            pool.map(
                lambda i: client.post("/api/invoices/" + i + "/approve", json=NOTE), ids
            )
        )
    assert sum(r.status_code == 200 for r in responses) == 1
    with factory() as s:
        assert total(s) == 800000
        assert (
            s.scalar(
                select(func.count())
                .select_from(Allocation)
                .where(Allocation.invoice_id.in_(ids))
            )
            == 1
        )


def test_batch_g_legacy_root_without_canonical_key_is_linked(workspace, monkeypatch):
    client, _, factory = workspace
    data = partial("LEGACY-IDENTITY", "2000.00")
    monkeypatch.setattr(workflow, "GeminiProvider", lambda: Provider([data]))
    first = client.post(
        "/api/invoices/upload",
        files={"file": ("old.pdf", pdf(data), "application/pdf")},
    ).json()
    with factory() as s:
        original = s.get(Invoice, first["invoice_id"])
        original.canonical_key = None
        s.commit()
    second = client.post(
        "/api/invoices/upload",
        files={"file": ("new-layout.pdf", pdf(data), "application/pdf")},
    ).json()
    resolved = client.get("/api/runs/" + second["run_id"]).json()
    assert resolved["invoice_id"] == first["invoice_id"]


def test_final_approval_duplicate_safeguard_even_if_primary_evaluator_misses_root(
    workspace, monkeypatch
):
    import copy
    from app import main

    client, _, factory = workspace
    data = partial("APPROVAL-SAFEGUARD", "2000.00")
    monkeypatch.setattr(workflow, "GeminiProvider", lambda: Provider([data]))
    first = client.post(
        "/api/invoices/upload",
        files={"file": ("invoice.pdf", pdf(data), "application/pdf")},
    ).json()
    previous = client.get("/api/runs/" + first["run_id"]).json()["result"]
    with factory() as s:
        # Legacy/import anomaly: normalized business identity exists without a key.
        legacy = Invoice(
            entity="US-LOGISTICS",
            vendor_id="V-001",
            number=data["invoice_number"],
            normalized_number=data["invoice_number"],
            total_minor=200000,
            lifecycle="PROCESSED",
            decision="READY_FOR_APPROVAL",
        )
        s.add(legacy)
        s.commit()
    # Independently verify the additional approval guard, not just evaluate().
    monkeypatch.setattr(
        main, "evaluate", lambda *args, **kwargs: copy.deepcopy(previous)
    )
    response = client.post(
        "/api/invoices/" + first["invoice_id"] + "/approve", json=NOTE
    )
    assert response.status_code == 409
    assert (
        "APPROVAL_BUSINESS_DUPLICATE"
        in response.json()["detail"]["result"]["reason_codes"]
    )
    with factory() as s:
        assert total(s) == 600000
        assert s.get(Invoice, first["invoice_id"]).lifecycle != "APPROVED"
