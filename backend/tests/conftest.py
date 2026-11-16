import copy
from decimal import Decimal
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from app import database as db
from app.config import settings
from app.main import app
from app import main
from app.seed import SAMPLES, generate_samples
from app.schemas import Extraction
from app.services import workflow


def fixture_data(sample=None):
    sample = sample or SAMPLES[0]
    total = sum(amount for _, _, amount in sample["lines"])
    return {
        "vendor_name": sample["vendor"],
        "vendor_address": "410 Logistics Way, Columbus, OH 43215",
        "invoice_number": sample["number"],
        "invoice_date": "2026-11-10",
        "due_date": "2026-12-10",
        "po_number": sample["po"],
        "currency": "USD",
        "shipment_reference": "SHP-202600",
        "invoice_type": sample["type"],
        "lines": [
            {
                "description": name,
                "category": cat,
                "quantity": None,
                "unit_price": None,
                "amount": str(Decimal(amount) / 100),
                "source_page": 1,
                "source_text": name,
            }
            for name, cat, amount in sample["lines"]
        ],
        "subtotal": str(Decimal(total) / 100),
        "tax": "0.00",
        "total": str(Decimal(total) / 100),
        "payment_terms": "Net 30",
        "evidence": {
            key: None
            for key in [
                "vendor_name",
                "invoice_number",
                "po_number",
                "total",
                "invoice_date",
            ]
        },
        "warnings": [],
    }


class FakeProvider:
    """Only injected by isolated tests; never imported by application code."""

    def __init__(self):
        self.data = fixture_data()
        self.calls = []
        self.error = None

    def extract(self, text, images):
        self.calls.append({"text": text, "image_pages": [page for page, _ in images]})
        if self.error:
            raise self.error
        return Extraction.model_validate(copy.deepcopy(self.data)), {
            "model": "test-only-injected-provider",
            "duration_ms": 0,
        }


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite:///" + str(tmp_path / "isolated.db"),
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(engine, "connect")
    def configure(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")

    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", factory)
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "storage")
    monkeypatch.setattr(settings, "access_token", "")
    monkeypatch.setattr(settings, "demo_reset_enabled", False)
    monkeypatch.setattr(main, "SAMPLE_DIR", tmp_path / "samples")
    generate_samples(main.SAMPLE_DIR)
    fake = FakeProvider()
    monkeypatch.setattr(workflow, "GeminiProvider", lambda: fake)
    with TestClient(app) as client:
        yield client, fake, factory
    engine.dispose()


def upload_data(client, fake, data=None, content=None):
    if data is not None:
        fake.data = copy.deepcopy(data)
    if content is None:
        doc = fitz.open()
        page = doc.new_page()
        d = fake.data
        text = "SYNTHETIC INVOICE FOR AUTOMATED INTEGRATION TEST\n" + "\n".join(
            str(d.get(key) or "")
            for key in [
                "vendor_name",
                "invoice_number",
                "po_number",
                "invoice_date",
                "total",
            ]
        )
        page.insert_text((40, 60), text, fontsize=11)
        content = doc.tobytes()
        doc.close()
    response = client.post(
        "/api/invoices/upload",
        files={"file": ("invoice.pdf", content, "application/pdf")},
    )
    assert response.status_code == 202, response.text
    return response.json()
