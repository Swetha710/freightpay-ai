import pytest
from sqlalchemy import select, func
from app.models import Allocation, ExpenseApproval
from app.services.explanations import explain
from app.services.controls import check
from conftest import fixture_data, upload_data


def expense(workspace):
    client, fake, _ = workspace
    data = fixture_data()
    data.update(
        invoice_number="REPAIR-2026-77", po_number=None, total="1200", subtotal="1200"
    )
    data["lines"] = [
        dict(
            data["lines"][0],
            description="Emergency roadside repair",
            category="MAINTENANCE",
            amount="1200",
        )
    ]
    return upload_data(client, fake, data)


def submit(client, ident):
    content = client.get("/api/demo/sample-invoices/happy-path").content
    attached = client.post(
        "/api/invoices/" + ident + "/evidence",
        files={"file": ("work-order.pdf", content, "application/pdf")},
    )
    assert attached.status_code == 201, attached.text
    body = {
        "confirmed_no_po": True,
        "category": "EMERGENCY_REPAIR",
        "justification": "Emergency vehicle repair required to complete the shipment safely.",
        "reference": "VEH-908 / WO-77",
        "evidence_ids": [attached.json()["id"]],
    }
    response = client.post("/api/invoices/" + ident + "/non-po/submit", json=body)
    assert response.status_code == 202, response.text
    return body, response.json()


def authorize(client, ident):
    response = client.post(
        "/api/invoices/" + ident + "/non-po/authorize",
        headers={"X-Demo-Role": "MANAGER"},
        json={
            "authorized_amount": "1200.00",
            "reason": "Verified work order and emergency repair expense.",
        },
    )
    assert response.status_code == 202, response.text
    return response.json()


def test_non_po_requires_evidence_separate_manager_and_all_other_controls(workspace):
    client, fake, factory = workspace
    uploaded = expense(workspace)
    ident = uploaded["invoice_id"]
    assert (
        client.get("/api/runs/" + uploaded["run_id"]).json()["decision"]
        == "NEEDS_REVIEW"
    )
    calls = len(fake.calls)
    _, submitted = submit(client, ident)
    run = client.get("/api/runs/" + submitted["run_id"]).json()
    assert run["decision"] == "NEEDS_REVIEW"
    assert "NON_PO_MANAGER_AUTHORIZATION" in run["result"]["reason_codes"]
    assert (
        client.post(
            "/api/invoices/" + ident + "/approve",
            json={"reason": "Cannot bypass manager"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/invoices/" + ident + "/non-po/authorize",
            json={"authorized_amount": "1200", "reason": "Wrong role"},
        ).status_code
        == 403
    )
    authorized = authorize(client, ident)
    result = client.get("/api/runs/" + authorized["run_id"]).json()
    assert result["decision"] == "READY_FOR_APPROVAL", result
    assert result["result"]["authorization_type"] == "NON_PO"
    assert len(fake.calls) == calls
    for _ in range(2):
        response = client.post(
            "/api/invoices/" + ident + "/approve",
            json={"reason": "Approve independently authorized expense"},
        )
        assert response.status_code == 200, response.text
    with factory() as session:
        assert session.get(ExpenseApproval, ident).amount_minor == 120000
        assert (
            session.scalar(
                select(func.count())
                .select_from(Allocation)
                .where(Allocation.invoice_id == ident)
            )
            == 0
        )
    detail = client.get("/api/invoices/" + ident).json()
    assert detail["po_id"] is None and detail["lifecycle"] == "APPROVED"
    actors = {a["actor"] for a in detail["audit"]}
    assert {"demo.manager@freightpay.local", "demo.analyst@freightpay.local"} <= actors


def test_non_po_correction_invalidates_prior_authorization_and_retains_original(
    workspace,
):
    client, fake, _ = workspace
    ident = expense(workspace)["invoice_id"]
    submit(client, ident)
    authorize(client, ident)
    calls = len(fake.calls)
    corrected = client.post(
        "/api/invoices/" + ident + "/correct",
        json={
            "values": {"invoice_date": "2026-11-11"},
            "reason": "Verified corrected calendar date from supplier.",
        },
    )
    assert corrected.status_code == 202, corrected.text
    detail = client.get("/api/invoices/" + ident).json()
    assert detail["non_po"]["status"] == "STALE"
    assert detail["original_extraction"]["invoice_date"] == "2026-11-10"
    assert detail["effective_data"]["invoice_date"] == "2026-11-11"
    assert detail["decision"] == "NEEDS_REVIEW"
    assert len(fake.calls) == calls
    assert (
        client.post(
            "/api/invoices/" + ident + "/approve",
            json={"reason": "Old authorization must not apply"},
        ).status_code
        == 409
    )


def test_missing_po_is_not_automatically_a_non_po_expense(workspace):
    client, fake, _ = workspace
    data = fixture_data()
    data["po_number"] = None
    ident = upload_data(client, fake, data)["invoice_id"]
    submit(client, ident)
    # Even manager authorization cannot turn ordinary freight into an emergency repair.
    response = client.post(
        "/api/invoices/" + ident + "/non-po/authorize",
        headers={"X-Demo-Role": "MANAGER"},
        json={
            "authorized_amount": "5000",
            "reason": "Test independently retained charge controls",
        },
    )
    assert response.status_code == 202
    run = client.get("/api/runs/" + response.json()["run_id"]).json()
    assert run["decision"] == "NEEDS_REVIEW"
    assert "NON_PO_CHARGES" in run["result"]["reason_codes"]


def test_explicit_po_cannot_be_bypassed_with_non_po(workspace):
    client, fake, _ = workspace
    ident = upload_data(client, fake)["invoice_id"]
    content = client.get("/api/demo/sample-invoices/happy-path").content
    evidence = client.post(
        "/api/invoices/" + ident + "/evidence",
        files={"file": ("proof.pdf", content, "application/pdf")},
    ).json()
    response = client.post(
        "/api/invoices/" + ident + "/non-po/submit",
        json={
            "confirmed_no_po": True,
            "category": "EMERGENCY_REPAIR",
            "justification": "A long enough justification for this test.",
            "reference": "WO-1",
            "evidence_ids": [evidence["id"]],
        },
    )
    assert response.status_code == 409


def test_drafts_persist_and_reject_stale_versions_and_approved_edits(workspace):
    client, fake, _ = workspace
    ident = upload_data(client, fake)["invoice_id"]
    root = "/api/invoices/" + ident
    body = {
        "values": {"invoice_number": "corrected draft"},
        "note": "Need supplier confirmation",
        "revision": 0,
    }
    response = client.put(root + "/draft", json=body)
    assert response.status_code == 200, response.text
    assert client.get(root + "/draft").json()["note"] == body["note"]
    assert client.put(root + "/draft", json=body).status_code == 409
    assert client.get(root).json()["effective_data"]["invoice_number"] == "INV-2026-001"
    assert (
        client.post(
            root + "/approve", json={"reason": "Approve valid original"}
        ).status_code
        == 200
    )
    body["revision"] = 1
    assert client.put(root + "/draft", json=body).status_code == 409
    assert (
        client.post(
            root + "/correct",
            json={"values": {"total": "1"}, "reason": "Attempt silent approved edit"},
        ).status_code
        == 409
    )


def test_line_category_correction_is_revalidated_without_model_call(workspace):
    client, fake, _ = workspace
    ident = upload_data(client, fake)["invoice_id"]
    detail = client.get("/api/invoices/" + ident).json()
    lines = detail["effective_data"]["lines"]
    lines[0]["category"] = "UNKNOWN"
    calls = len(fake.calls)
    response = client.post(
        "/api/invoices/" + ident + "/correct",
        json={
            "values": {"lines": lines},
            "reason": "Visual inspection shows an unclassified charge.",
        },
    )
    assert response.status_code == 202, response.text
    after = client.get("/api/invoices/" + ident).json()
    assert after["decision"] == "NEEDS_REVIEW"
    assert after["original_extraction"]["lines"][0]["category"] == "BASE_FREIGHT"
    assert len(fake.calls) == calls


def test_balance_explanation_uses_actual_recorded_values():
    result = explain(
        check(
            "PO_BALANCE_EXCEEDED",
            False,
            "Balance control",
            expected=400000,
            actual=500000,
        ),
        "PO-1002",
    )
    assert "$5,000.00" in result["what_went_wrong"]
    assert "$4,000.00" in result["what_went_wrong"]
    assert "$1,000.00" in result["what_went_wrong"]
    assert "procurement" in result["recommended_action"]
    assert result["why_it_matters"] and result["expected_display"] == "$4,000.00"


def test_non_po_approved_obligation_still_blocks_duplicates(workspace):
    client, fake, factory = workspace
    first = expense(workspace)
    ident = first["invoice_id"]
    submit(client, ident)
    authorize(client, ident)
    assert (
        client.post(
            "/api/invoices/" + ident + "/approve",
            json={"reason": "Approve authorized repair"},
        ).status_code
        == 200
    )
    from app.models import Document
    from pathlib import Path

    with factory() as session:
        doc = session.get(Document, first["document_id"])
        content = Path(doc.path).read_bytes()
    duplicate = upload_data(client, fake, content=content)
    result = client.get("/api/runs/" + duplicate["run_id"]).json()
    assert result["decision"] == "BLOCKED", result


def test_supporting_evidence_cannot_be_borrowed_from_another_invoice(workspace):
    client, fake, _ = workspace
    first = expense(workspace)
    content = client.get("/api/demo/sample-invoices/happy-path").content
    attached = client.post(
        "/api/invoices/" + first["invoice_id"] + "/evidence",
        files={"file": ("proof.pdf", content, "application/pdf")},
    ).json()
    data = fixture_data()
    data.update(invoice_number="ANOTHER-REPAIR", po_number=None)
    other = upload_data(client, fake, data)
    body = {
        "confirmed_no_po": True,
        "category": "EMERGENCY_REPAIR",
        "justification": "Emergency repair on a different vehicle with no applicable PO.",
        "reference": "WO-OTHER",
        "evidence_ids": [attached["id"]],
    }
    assert (
        client.post(
            "/api/invoices/" + other["invoice_id"] + "/non-po/submit", json=body
        ).status_code
        == 422
    )


def test_non_po_does_not_override_suspended_vendor(workspace):
    client, fake, factory = workspace
    ident = expense(workspace)["invoice_id"]
    submit(client, ident)
    from app.models import Vendor

    with factory() as session:
        session.get(Vendor, "V-001").status = "SUSPENDED"
        session.commit()
    authorized = authorize(client, ident)
    assert (
        client.get("/api/runs/" + authorized["run_id"]).json()["decision"] == "BLOCKED"
    )


def test_invalid_manager_amount_returns_validation_error(workspace):
    client, _, _ = workspace
    ident = expense(workspace)["invoice_id"]
    submit(client, ident)
    response = client.post(
        "/api/invoices/" + ident + "/non-po/authorize",
        headers={"X-Demo-Role": "MANAGER"},
        json={
            "authorized_amount": "not-money",
            "reason": "Validate before any authorization",
        },
    )
    assert response.status_code == 422, response.text


def test_authorized_non_po_resolves_only_known_missing_po_note(workspace):
    client, fake, _ = workspace
    fake.data = fixture_data()
    fake.data.update(
        invoice_number="NOTE-REPAIR",
        po_number=None,
        total="1200",
        subtotal="1200",
        warnings=["PO number not found on the document."],
    )
    fake.data["lines"] = [
        dict(fake.data["lines"][0], category="MAINTENANCE", amount="1200")
    ]
    ident = upload_data(client, fake)["invoice_id"]
    submit(client, ident)
    authorized = authorize(client, ident)
    run = client.get("/api/runs/" + authorized["run_id"]).json()
    assert run["decision"] == "READY_FOR_APPROVAL", run
    warning = next(
        c for c in run["result"]["checks"] if c["code"] == "EXTRACTION_WARNING"
    )
    assert warning["status"] == "PASS"
    assert warning["evidence"]["resolved_missing_po_notes"] == [
        "PO number not found on the document."
    ]
    assert client.get("/api/invoices/" + ident).json()["original_extraction"][
        "warnings"
    ] == ["PO number not found on the document."]


def test_manager_authority_never_waives_unrelated_extraction_warnings(workspace):
    client, fake, _ = workspace
    fake.data = fixture_data()
    fake.data.update(
        invoice_number="TAX-NOTE-REPAIR",
        po_number=None,
        total="1200",
        subtotal="1200",
        warnings=[
            "PO number not found on the document.",
            "Unsupported tax structure requires investigation.",
        ],
    )
    fake.data["lines"] = [
        dict(fake.data["lines"][0], category="MAINTENANCE", amount="1200")
    ]
    ident = upload_data(client, fake)["invoice_id"]
    submit(client, ident)
    authorized = authorize(client, ident)
    run = client.get("/api/runs/" + authorized["run_id"]).json()
    assert run["decision"] == "NEEDS_REVIEW"
    warning = next(
        c for c in run["result"]["checks"] if c["code"] == "EXTRACTION_WARNING"
    )
    assert warning["evidence"]["unresolved_warnings"] == [
        "Unsupported tax structure requires investigation."
    ]
    assert (
        client.post(
            "/api/invoices/" + ident + "/approve",
            json={"reason": "Manager authority cannot waive tax uncertainty"},
        ).status_code
        == 409
    )


def test_confirmed_po_resolves_missing_note_but_unrelated_correction_does_not(
    workspace,
):
    client, fake, _ = workspace
    data = fixture_data()
    data.update(po_number=None, warnings=["Missing PO reference."])
    uploaded = upload_data(client, fake, data)
    ident = uploaded["invoice_id"]
    corrected = client.post(
        "/api/invoices/" + ident + "/correct",
        json={
            "values": {"invoice_date": "2026-11-11"},
            "reason": "Verified date only; PO remains unresolved.",
        },
    )
    run = client.get("/api/runs/" + corrected.json()["run_id"]).json()
    assert "EXTRACTION_WARNING" in run["result"]["reason_codes"]
    confirmed = client.post(
        "/api/invoices/" + ident + "/confirm-po",
        json={
            "po_id": "PO-1001",
            "reason": "Procurement confirmed the correct purchase order.",
        },
    )
    run = client.get("/api/runs/" + confirmed.json()["run_id"]).json()
    assert run["decision"] == "READY_FOR_APPROVAL", run


@pytest.mark.parametrize(
    "note,expected",
    [
        ("PO number not found in document", True),
        ("The PO reference is missing.", True),
        ("No purchase order number was provided on the invoice.", True),
        ("The invoice does not contain a purchase order number.", True),
        ("PO number not found; invoice total is uncertain.", False),
        ("PO number is unreadable.", False),
        ("Unsupported tax structure requires investigation.", False),
        ("Currency and purchase order reference conflict.", False),
    ],
)
def test_missing_po_note_resolution_is_a_whole_statement(note, expected):
    from app.services.extraction_warnings import is_missing_po_note

    assert is_missing_po_note(note) is expected
