from pathlib import Path
import csv
import pymupdf as fitz
from sqlalchemy import select
from .models import Vendor, PO, POLine, Policy, Invoice, InvoiceLine, Allocation

SAMPLES = [
    {
        "id": "happy-path",
        "name": "A clean match",
        "description": "NorthStar Freight ? $5,000 ? PO-1001",
        "expected": "READY_FOR_APPROVAL",
        "vendor": "NorthStar Freight LLC",
        "number": "INV-2026-001",
        "po": "PO-1001",
        "type": "FINAL",
        "lines": [
            ("Base freight", "BASE_FREIGHT", 400000),
            ("Fuel surcharge", "FUEL_SURCHARGE", 70000),
            ("Detention", "DETENTION", 30000),
        ],
    },
    {
        "id": "scanned-missing-po",
        "name": "The missing reference",
        "description": "Image-only PDF ? two plausible purchase orders",
        "expected": "NEEDS_REVIEW",
        "vendor": "BlueRiver Transport Inc",
        "number": "BRT-2026-087",
        "po": None,
        "type": "FINAL",
        "lines": [
            ("Base freight", "BASE_FREIGHT", 250000),
            ("Fuel surcharge", "FUEL_SURCHARGE", 50000),
        ],
    },
    {
        "id": "business-duplicate",
        "name": "Same invoice, new layout",
        "description": "Changed PDF hash ? previously approved invoice",
        "expected": "BLOCKED",
        "vendor": "NorthStar Freight LLC",
        "number": "INV-2026-ARCHIVE-014",
        "po": "PO-1099",
        "type": "FINAL",
        "lines": [("Base freight", "BASE_FREIGHT", 200000)],
    },
    {
        "id": "partial-over-balance",
        "name": "A balance that matters",
        "description": "$5,000 requested ? $4,000 remaining on PO-1002",
        "expected": "NEEDS_REVIEW",
        "vendor": "NorthStar Freight LLC",
        "number": "INV-2026-002-B",
        "po": "PO-1002",
        "type": "PARTIAL",
        "lines": [("Base freight", "BASE_FREIGHT", 500000)],
    },
    {
        "id": "unauthorized-charge",
        "name": "A small charge, a real exception",
        "description": "$30 detention ? within tolerance, outside authorization",
        "expected": "NEEDS_REVIEW",
        "vendor": "NorthStar Freight LLC",
        "number": "INV-2026-003",
        "po": "PO-1003",
        "type": "FINAL",
        "lines": [
            ("Base freight", "BASE_FREIGHT", 430000),
            ("Fuel surcharge", "FUEL_SURCHARGE", 70000),
            ("Detention", "DETENTION", 3000),
        ],
    },
]

SAMPLES.append(
    {
        "id": "non-po-emergency-repair",
        "name": "An emergency beyond the PO",
        "description": "RoadLink | $1,200 roadside repair | requires evidence and manager authorization",
        "expected": "NEEDS_REVIEW",
        "vendor": "RoadLink Emergency Services",
        "number": "RL-2026-077",
        "po": None,
        "type": "FINAL",
        "lines": [
            ("Emergency roadside vehicle repair / WO-2026-77", "MAINTENANCE", 120000)
        ],
    }
)


def generate_samples(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for i, sample in enumerate(SAMPLES):
        if (directory / (sample["id"] + ".pdf")).exists():
            continue  # Preserve existing fixture hashes during additive updates.
        doc = fitz.open()
        page = doc.new_page(width=612, height=792)
        color = [(0.06, 0.16, 0.26), (0.04, 0.32, 0.34), (0.25, 0.18, 0.36)][i % 3]
        page.draw_rect(fitz.Rect(0, 0, 612, 126), color=color, fill=color)
        page.insert_text((42, 55), sample["vendor"], fontsize=21, color=(1, 1, 1))
        page.insert_text(
            (42, 83),
            "SYNTHETIC SUPPLIER | 410 Logistics Way, Columbus, OH 43215",
            fontsize=9,
            color=(1, 1, 1),
        )
        page.insert_text(
            (42, 159),
            "INVOICE" if i % 2 == 0 else "FREIGHT SERVICES / INVOICE",
            fontsize=21,
            color=color,
        )
        rows = [
            f"Invoice number: {sample['number']}",
            "Invoice date: 2026-11-10",
            "Due date: 2026-12-10",
            "Payment terms: Net 30",
            "Bill to: US Logistics Enterprise / US-LOGISTICS",
            "Currency: USD",
            f"Invoice type: {sample['type']}",
            f"Shipment reference: SHP-{202600 + i}",
        ]
        if sample["po"]:
            rows.append("Purchase order: " + sample["po"])
        for j, row in enumerate(rows):
            page.insert_text((42, 190 + j * 19), row, fontsize=11)
        y = 395
        page.draw_rect(
            fitz.Rect(38, y - 18, 574, y + 8),
            color=(0.9, 0.93, 0.94),
            fill=(0.9, 0.93, 0.94),
        )
        page.insert_text((45, y), "SERVICE DESCRIPTION", fontsize=10)
        page.insert_text((465, y), "AMOUNT (USD)", fontsize=10)
        total = 0
        for name, category, amount in sample["lines"]:
            y += 38
            total += amount
            page.insert_text((45, y), name, fontsize=12)
            page.insert_text((480, y), f"{amount / 100:,.2f}", fontsize=12)
        y += 53
        for label, amount in [
            ("Subtotal", total),
            ("Tax", 0),
            ("Total due USD", total),
        ]:
            page.insert_text((340, y), label, fontsize=12)
            page.insert_text((475, y), f"{amount / 100:,.2f}", fontsize=12)
            y += 27
        page.insert_text(
            (42, 745),
            "Synthetic interview demonstration data. No actual payment requested.",
            fontsize=9,
            color=color,
        )
        if sample["id"] == "scanned-missing-po":
            pixels = page.get_pixmap(matrix=fitz.Matrix(1.7, 1.7))
            scanned = fitz.open()
            scanned.new_page(width=612, height=792).insert_image(
                fitz.Rect(0, 0, 612, 792), stream=pixels.tobytes("png")
            )
            doc.close()
            doc = scanned
        doc.save(directory / (sample["id"] + ".pdf"))
        doc.close()


def seed(session):
    if session.get(Vendor, "V-004") is None:
        session.add(
            Vendor(
                id="V-004",
                name="RoadLink Emergency Services",
                aliases=["RoadLink Emergency"],
                category="MAINTENANCE",
            )
        )
        session.flush()
    if session.scalar(select(Policy)):
        session.commit()
        return
    session.add(
        Policy(version=1, percentage="2", absolute_minor=5000, arithmetic_minor=1)
    )
    vendors = [
        Vendor(
            id="V-001",
            name="NorthStar Freight LLC",
            aliases=["NorthStar Freight", "North Star Freight LLC"],
        ),
        Vendor(
            id="V-002", name="BlueRiver Transport Inc", aliases=["BlueRiver Transport"]
        ),
        Vendor(
            id="V-003",
            name="IronGate Fleet Services",
            aliases=[],
            status="SUSPENDED",
            category="MAINTENANCE",
        ),
    ]
    session.add_all(vendors)
    session.flush()
    definitions = [
        (
            "PO-1001",
            "V-001",
            500000,
            False,
            [("BASE_FREIGHT", 400000), ("FUEL_SURCHARGE", 70000), ("DETENTION", 30000)],
        ),
        ("PO-1002", "V-001", 1000000, True, [("BASE_FREIGHT", 1000000)]),
        (
            "PO-1003",
            "V-001",
            500000,
            False,
            [("BASE_FREIGHT", 430000), ("FUEL_SURCHARGE", 70000)],
        ),
        (
            "PO-2001",
            "V-002",
            300000,
            False,
            [("BASE_FREIGHT", 250000), ("FUEL_SURCHARGE", 50000)],
        ),
        (
            "PO-2002",
            "V-002",
            300000,
            False,
            [("BASE_FREIGHT", 250000), ("FUEL_SURCHARGE", 50000)],
        ),
        ("PO-1099", "V-001", 200000, False, [("BASE_FREIGHT", 200000)]),
    ]
    for pid, vid, amount, partial, lines in definitions:
        session.add(PO(id=pid, vendor_id=vid, authorized_minor=amount, partial=partial))
        session.flush()
        for cat, value in lines:
            session.add(
                POLine(
                    po_id=pid,
                    description=cat.replace("_", " ").title(),
                    category=cat,
                    amount_minor=value,
                )
            )
    session.flush()
    for ident, number, po, amount in [
        ("seed-approved-014", "INV-2026-ARCHIVE-014", "PO-1099", 200000),
        ("seed-partial-002", "INV-2026-002-A", "PO-1002", 600000),
    ]:
        inv = Invoice(
            id=ident,
            canonical_key=f"US-LOGISTICS|V-001|{number}",
            vendor_id="V-001",
            number=number,
            normalized_number=number,
            date="2026-11-01",
            po_id=po,
            currency="USD",
            subtotal_minor=amount,
            tax_minor=0,
            total_minor=amount,
            decision="READY_FOR_APPROVAL",
            lifecycle="APPROVED",
        )
        session.add(inv)
        session.flush()
        session.add(
            InvoiceLine(
                invoice_id=ident,
                description="Prior approved freight",
                category="BASE_FREIGHT",
                amount_minor=amount,
            )
        )
        session.add(Allocation(invoice_id=ident, po_id=po, amount_minor=amount))
    session.commit()


def export_csv(session, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for filename, model in [
        ("vendors", Vendor),
        ("purchase_orders", PO),
        ("purchase_order_lines", POLine),
        ("previous_invoices", Invoice),
    ]:
        rows = session.scalars(select(model)).all()
        columns = [c.name for c in model.__table__.columns]
        with (directory / (filename + ".csv")).open(
            "w", newline="", encoding="utf-8"
        ) as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            for row in rows:
                writer.writerow({key: getattr(row, key) for key in columns})


def generate_work_order(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "repair-work-order.pdf"
    if path.exists():
        return
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((45, 70), "SYNTHETIC EMERGENCY SERVICE RECORD", fontsize=19)
    page.insert_text(
        (45, 115),
        "RoadLink Emergency Services\nWork order: WO-2026-77\nVehicle: VEH-908\nDate: 2026-11-10\nShipment: SHP-202605\nEmergency roadside repair to restore safe operation.\nService performed: replacement of failed roadside engine component.\nVerified service amount: USD 1,200.00\nPrepared solely for the FreightPay AI interview demonstration.\nThis record is supporting evidence, not manager authorization.",
        fontsize=12,
    )
    doc.save(path)
    doc.close()
