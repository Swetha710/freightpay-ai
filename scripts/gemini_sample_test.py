"""Real Gemini text + vision pipeline test. Use a billing-disabled free-tier key."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from app import database as db
from app.config import settings
from app.main import app

ROOT = Path(__file__).resolve().parents[1]
if not settings.gemini_api_key:
    raise SystemExit("Set GEMINI_API_KEY in .env before running this live test.")
non_po_mode = "--non-po" in sys.argv
results = []
cases = (
    [("non-po-emergency-repair", "READY_FOR_APPROVAL")]
    if non_po_mode
    else [("happy-path", "READY_FOR_APPROVAL"), ("scanned-missing-po", "NEEDS_REVIEW")]
)
with tempfile.TemporaryDirectory(prefix="freightpay-gemini-") as directory:
    engine = create_engine(
        "sqlite:///" + str(Path(directory) / "test.db"),
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def constraints(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    db.engine = engine
    db.SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    settings.storage_dir = Path(directory) / "documents"
    settings.access_token = ""
    with TestClient(app) as client:
        for sample, expected in cases:
            document = (
                ROOT / "data" / "sample_invoices" / (sample + ".pdf")
            ).read_bytes()
            response = client.post(
                "/api/invoices/upload",
                files={"file": (sample + ".pdf", document, "application/pdf")},
            )
            response.raise_for_status()
            submission = response.json()
            run = client.get("/api/runs/" + submission["run_id"]).json()
            invoice = client.get("/api/invoices/" + submission["invoice_id"]).json()
            initial_run = run
            approval = None
            if non_po_mode and run["status"] == "COMPLETED":
                ident = submission["invoice_id"]
                evidence = client.post(
                    "/api/invoices/" + ident + "/evidence",
                    files={
                        "file": (
                            "repair-work-order.pdf",
                            (
                                ROOT
                                / "data"
                                / "sample_evidence"
                                / "repair-work-order.pdf"
                            ).read_bytes(),
                            "application/pdf",
                        )
                    },
                )
                evidence.raise_for_status()
                submitted = client.post(
                    "/api/invoices/" + ident + "/non-po/submit",
                    json={
                        "confirmed_no_po": True,
                        "category": "EMERGENCY_REPAIR",
                        "justification": "Emergency roadside repair restored safe operation; the simulated analyst verified no existing PO applies.",
                        "reference": "VEH-908 / WO-2026-77",
                        "evidence_ids": [evidence.json()["id"]],
                    },
                )
                submitted.raise_for_status()
                authorized = client.post(
                    "/api/invoices/" + ident + "/non-po/authorize",
                    headers={"X-Demo-Role": "MANAGER"},
                    json={
                        "authorized_amount": "1200.00",
                        "reason": "Simulated manager verified the actual synthetic work order and authorized exactly USD 1200.",
                    },
                )
                authorized.raise_for_status()
                run = client.get("/api/runs/" + authorized.json()["run_id"]).json()
                if run.get("decision") == "READY_FOR_APPROVAL":
                    approved = client.post(
                        "/api/invoices/" + ident + "/approve",
                        json={
                            "reason": "Isolated real-provider smoke test: AP verified manager authorization and all controls."
                        },
                    )
                    approved.raise_for_status()
                    approval = client.get("/api/invoices/" + ident).json()[
                        "expense_approval"
                    ]
            result = {
                "initial_run": initial_run,
                "expense_approval": approval,
                "sample": sample,
                "expected": expected,
                "run": run,
                "extraction": invoice["original_extraction"],
            }
            results.append(result)
            print(
                json.dumps(
                    {
                        "sample": sample,
                        "execution_status": run["status"],
                        "decision": run.get("decision"),
                        "error": run.get("error"),
                        "metadata": run.get("extraction_metadata"),
                    }
                )
            )
    engine.dispose()
output = (
    ROOT
    / "storage"
    / ("non_po_gemini_results.json" if non_po_mode else "gemini_sample_results.json")
)
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(results, indent=2), encoding="utf-8")
print("Actual extraction and workflow results saved to", output.name)
raise SystemExit(
    0
    if all(
        r["run"]["status"] == "COMPLETED" and r["run"]["decision"] == r["expected"]
        for r in results
    )
    else 1
)
