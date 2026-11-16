from types import SimpleNamespace as NS
import pytest
from app.config import settings
from app.models import PO, Vendor
from app.services.controls import policy_checks
from conftest import fixture_data, upload_data


def test_original_can_reprocess_after_duplicate_children(workspace):
    client, fake, _ = workspace
    content = client.get("/api/demo/sample-invoices/happy-path").content
    original = upload_data(client, fake, content=content)
    upload_data(client, fake, content=content)
    response = client.post("/api/invoices/" + original["invoice_id"] + "/reprocess")
    assert response.status_code == 202
    run = client.get("/api/runs/" + response.json()["run_id"]).json()
    assert run["decision"] == "READY_FOR_APPROVAL", run


def test_bad_correction_is_validation_error_not_server_failure(workspace):
    client, fake, _ = workspace
    uploaded = upload_data(client, fake)
    for values in [
        {"total": "not-money"},
        {"invoice_type": "SOMETHING"},
        {"bank_account": "do not allow"},
    ]:
        result = client.post(
            "/api/invoices/" + uploaded["invoice_id"] + "/correct",
            json={"values": values, "reason": "Analyst correction attempt"},
        )
        assert result.status_code == 422, result.text


def test_numeric_substring_is_not_source_evidence(workspace):
    client, fake, _ = workspace
    data = fixture_data()
    data.update(total="500", subtotal="500")
    data["lines"] = [dict(data["lines"][0], amount="500")]
    content = client.get("/api/demo/sample-invoices/happy-path").content
    uploaded = upload_data(client, fake, data, content)
    result = client.get("/api/runs/" + uploaded["run_id"]).json()["result"]
    assert "SOURCE_TOTAL" in result["reason_codes"]
    assert "Eligible for human approval" not in result["next_action"]


def test_changed_po_status_or_vendor_prevents_approval(workspace):
    client, fake, factory = workspace
    uploaded = upload_data(client, fake)
    with factory() as session:
        session.get(PO, "PO-1001").status = "CLOSED"
        session.commit()
    result = client.post(
        "/api/invoices/" + uploaded["invoice_id"] + "/approve",
        json={"reason": "Approval after master data changed"},
    )
    assert result.status_code == 409
    assert (
        client.get("/api/purchase-orders/PO-1001").json()["remaining_minor"] == 500000
    )


@pytest.mark.parametrize("status", ["INACTIVE", "SUSPENDED"])
def test_vendor_approval_status(workspace, status):
    client, fake, factory = workspace
    with factory() as session:
        session.get(Vendor, "V-001").status = status
        session.commit()
    uploaded = upload_data(client, fake)
    assert client.get("/api/runs/" + uploaded["run_id"]).json()["decision"] == "BLOCKED"


def test_percentage_is_an_independent_limit():
    data = fixture_data()
    data["matched_vendor_id"] = "V-001"
    data["total"] = "1020"
    po = NS(
        vendor_id="V-001",
        entity="US-LOGISTICS",
        currency="USD",
        status="OPEN",
        authorized_minor=100000,
        partial=False,
    )
    policy = NS(percentage="2", absolute_minor=5000)
    checks = policy_checks(data, po, [], 100000, policy)
    assert (
        next(c for c in checks if c["code"] == "AMOUNT_TOLERANCE")["status"] == "PASS"
    )
    data["total"] = "1020.01"
    checks = policy_checks(data, po, [], 100000, policy)
    assert (
        next(c for c in checks if c["code"] == "AMOUNT_TOLERANCE")["status"] == "FAIL"
    )


def test_authorized_quantity_and_unit_price_controls():
    data = fixture_data()
    data["matched_vendor_id"] = "V-001"
    data["lines"] = [
        dict(data["lines"][0], quantity="3", unit_price="101", amount="303")
    ]
    data["total"] = "303"
    data["invoice_type"] = "PARTIAL"
    po = NS(
        vendor_id="V-001",
        entity="US-LOGISTICS",
        currency="USD",
        status="OPEN",
        authorized_minor=100000,
        partial=True,
    )
    lines = [
        NS(category="BASE_FREIGHT", amount_minor=100000, quantity="4", unit_price="100")
    ]
    checks = policy_checks(
        data,
        po,
        lines,
        100000,
        NS(percentage="2", absolute_minor=5000),
        {},
        {"BASE_FREIGHT": "2"},
    )
    assert (
        next(c for c in checks if c["code"] == "PO_QUANTITY_BASE_FREIGHT")["status"]
        == "FAIL"
    )
    assert (
        next(c for c in checks if c["code"] == "PO_UNIT_PRICE_BASE_FREIGHT")["status"]
        == "FAIL"
    )


def test_reject_and_awaiting_actions_audited(workspace):
    client, fake, _ = workspace
    uploaded = upload_data(client, fake)
    root = "/api/invoices/" + uploaded["invoice_id"]
    assert (
        client.post(
            root + "/review-action",
            json={
                "reason": "Need supplier confirmation",
                "status": "AWAITING_SUPPLIER",
            },
        ).status_code
        == 200
    )
    assert (
        client.post(
            root + "/reject", json={"reason": "Supplier withdrew this invoice"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            root + "/approve", json={"reason": "Invalid post-rejection attempt"}
        ).status_code
        == 409
    )
    detail = client.get(root).json()
    assert detail["lifecycle"] == "REJECTED" and len(detail["audit"]) == 2
    assert (
        client.get("/api/purchase-orders/PO-1001").json()["remaining_minor"] == 500000
    )


def test_reset_requires_confirmation_and_restores_seed(workspace, monkeypatch):
    client, fake, _ = workspace
    upload_data(client, fake)
    monkeypatch.setattr(settings, "demo_reset_enabled", True)
    assert (
        client.post("/api/demo/reset", json={"confirmation": "yes"}).status_code == 422
    )
    response = client.post(
        "/api/demo/reset", json={"confirmation": "RESET SYNTHETIC DATA"}
    )
    assert response.status_code == 200, response.text
    assert client.get("/api/dashboard/summary").json()["submissions"] == 0
    assert (
        client.get("/api/purchase-orders/PO-1002").json()["remaining_minor"] == 400000
    )


def test_unknown_api_never_returns_spa_html(workspace):
    client, _, _ = workspace
    response = client.get("/api/not-a-real-endpoint")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
