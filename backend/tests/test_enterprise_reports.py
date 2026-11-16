import csv
import io
import zipfile
from datetime import datetime, timezone
from app.models import Invoice
from app.seed import SAMPLES
from conftest import fixture_data, upload_data


def test_search_supplier_po_amount_and_bounded_filters(workspace):
    client, fake, _ = workspace
    uploaded = upload_data(client, fake)
    for term in ["NorthStar Freight", "PO-1001", "5000.00", "INV-2026-001"]:
        response = client.get("/api/invoices", params={"q": term})
        assert response.status_code == 200, response.text
        assert uploaded["invoice_id"] in {row["id"] for row in response.json()["items"]}
    response = client.get(
        "/api/invoices",
        params={
            "min_amount": "4999",
            "max_amount": "5001",
            "sort": "amount",
            "order": "asc",
        },
    )
    assert response.status_code == 200, response.text
    assert all(
        499900 <= row["total_minor"] <= 500100 for row in response.json()["items"]
    )
    assert (
        client.get(
            "/api/invoices", params={"min_amount": "6000", "max_amount": "5000"}
        ).status_code
        == 422
    )
    assert (
        client.get("/api/invoices", params={"date_from": "not-a-date"}).status_code
        == 422
    )
    assert client.get("/api/invoices", params={"sort": "unexpected"}).status_code == 422


def test_exception_filter_uses_latest_result_and_export_matches(workspace):
    client, fake, _ = workspace
    sample = SAMPLES[4]
    failed = upload_data(client, fake, fixture_data(sample))
    response = client.get("/api/invoices", params={"exception": "UNAUTHORIZED_CHARGE"})
    assert response.status_code == 200, response.text
    assert {row["id"] for row in response.json()["items"]} == {failed["invoice_id"]}
    export = client.get(
        "/api/reports/invoices.csv", params={"exception": "UNAUTHORIZED_CHARGE"}
    )
    assert export.status_code == 200, export.text
    rows = list(csv.DictReader(io.StringIO(export.text)))
    assert len(rows) == 1 and rows[0]["invoice_id"] == failed["invoice_id"]
    run = client.get("/api/runs/" + failed["run_id"]).json()
    rule = next(
        c for c in run["result"]["checks"] if c["code"] == "UNAUTHORIZED_CHARGE"
    )
    assert rule["what_went_wrong"] and rule["recommended_action"]
    assert rule["evidence"]["unauthorized_lines"][0]["category"] == "DETENTION"


def test_reporting_counts_real_submissions_and_vendor_values(workspace):
    client, fake, _ = workspace
    content = client.get("/api/demo/sample-invoices/happy-path").content
    first = upload_data(client, fake, content=content)
    upload_data(
        client, fake, content=content
    )  # linked copy, still an actual PDF submission
    report = client.get("/api/dashboard/summary").json()
    assert report["submissions"] == 2
    vendor = next(v for v in report["vendors"] if v["vendor_id"] == "V-001")
    assert vendor["pending_minor"] == 500000
    assert vendor["approved_minor"] == 800000
    assert report["metric_definitions"]["duplicates"]
    assert (
        client.post(
            "/api/invoices/" + first["invoice_id"] + "/approve",
            json={"reason": "Verified for report test"},
        ).status_code
        == 200
    )
    report = client.get("/api/dashboard/summary").json()
    vendor = next(v for v in report["vendors"] if v["vendor_id"] == "V-001")
    assert vendor["pending_minor"] == 0 and vendor["approved_minor"] == 1300000
    assert report["decisions"]["READY_FOR_APPROVAL"] == 0
    today = datetime.now(timezone.utc).date().isoformat()
    assert (
        client.get(
            "/api/dashboard/summary", params={"date_from": today, "date_to": today}
        ).json()["submissions"]
        == 2
    )
    assert (
        client.get("/api/dashboard/summary", params={"date_from": "2099-01-01"}).json()[
            "submissions"
        ]
        == 0
    )
    export = client.get("/api/reports/vendors.csv")
    assert export.status_code == 200 and "NorthStar Freight" in export.text


def test_bulk_zip_contains_selected_real_pdf_and_csv_is_formula_safe(workspace):
    client, fake, factory = workspace
    uploaded = upload_data(client, fake)
    response = client.post(
        "/api/documents/zip", json={"invoice_ids": [uploaded["invoice_id"]]}
    )
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        files = [n for n in archive.namelist() if n.endswith(".pdf")]
        assert len(files) == 1
        assert archive.read(files[0]).startswith(b"%PDF-")
        assert ".." not in files[0]
    with factory() as session:
        session.get(Invoice, uploaded["invoice_id"]).number = "=MALICIOUS_FORMULA()"
        session.commit()
    export = client.get("/api/reports/invoices.csv")
    row = next(
        r
        for r in csv.DictReader(io.StringIO(export.text))
        if r["invoice_id"] == uploaded["invoice_id"]
    )
    assert row["invoice_number"].startswith("'=")
    assert (
        client.post(
            "/api/documents/zip", json={"invoice_ids": ["does-not-exist"]}
        ).status_code
        == 404
    )


def test_invalid_amount_filters_return_actionable_validation_errors(workspace):
    client, _, _ = workspace
    for value in ["not-money", "NaN", "1.001"]:
        response = client.get("/api/invoices", params={"min_amount": value})
        assert response.status_code == 422, response.text
