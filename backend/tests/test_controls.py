from decimal import Decimal
from types import SimpleNamespace as NS
import pytest
from app.services.controls import (
    minor,
    normalize_number,
    check,
    decision,
    validate_invoice,
    match_vendor,
    policy_checks,
    rank_candidates,
)
from conftest import fixture_data


def test_exact_decimal_money():
    assert minor("0.10") + minor("0.20") == 30
    assert minor("5000.00") == 500000
    with pytest.raises(ValueError):
        minor("1.001")
    with pytest.raises(ValueError):
        minor("NaN")


@pytest.mark.parametrize(
    "original,expected",
    [(" inv-0001 ", "INV-0001"), ("INV.001", "INV.001"), ("001", "001")],
)
def test_identifier_normalization(original, expected):
    assert normalize_number(original) == expected


@pytest.mark.parametrize(
    "field", ["vendor_name", "invoice_number", "invoice_date", "currency", "total"]
)
def test_required_fields(field):
    data = fixture_data()
    data[field] = None
    assert any(
        c["status"] == "FAIL" and c["code"] == "REQUIRED_" + field.upper()
        for c in validate_invoice(data)
    )


def test_invoice_arithmetic_and_quantity():
    data = fixture_data()
    data["tax"] = "1.00"
    assert any(
        c["code"] == "TOTAL_ARITHMETIC" and c["status"] == "FAIL"
        for c in validate_invoice(data)
    )
    data = fixture_data()
    data["lines"][0].update(quantity="2", unit_price="2001")
    assert any(
        c["code"] == "LINE_QUANTITY_1" and c["status"] == "FAIL"
        for c in validate_invoice(data)
    )


def test_rounding_tolerance():
    data = fixture_data()
    data["tax"] = "0.01"
    assert (
        next(c for c in validate_invoice(data) if c["code"] == "TOTAL_ARITHMETIC")[
            "status"
        ]
        == "PASS"
    )
    data["tax"] = "0.02"
    assert (
        next(c for c in validate_invoice(data) if c["code"] == "TOTAL_ARITHMETIC")[
            "status"
        ]
        == "FAIL"
    )


def test_vendor_exact_alias_and_ambiguity():
    vendor = NS(id="v", name="NorthStar Freight LLC", aliases=["North Star Freight"])
    assert match_vendor("north star freight", [vendor])[0] is vendor
    assert match_vendor("NorthStarr Freight", [vendor])[0] is None
    assert match_vendor("NorthStar Freight LLC", [vendor, vendor])[0] is None


@pytest.mark.parametrize(
    "variance,expected",
    [(5000, "PASS"), (5001, "FAIL"), (-5000, "PASS"), (-5001, "FAIL")],
)
def test_both_tolerance_boundaries(variance, expected):
    data = fixture_data()
    data["total"] = str(Decimal(500000 + variance) / 100)
    data["matched_vendor_id"] = "V-001"
    po = NS(
        id="p",
        vendor_id="V-001",
        entity="US-LOGISTICS",
        currency="USD",
        status="OPEN",
        authorized_minor=500000,
        partial=False,
    )
    lines = [
        NS(
            category=line["category"],
            amount_minor=minor(line["amount"]),
            quantity=None,
            unit_price=None,
        )
        for line in data["lines"]
    ]
    checks = policy_checks(
        data, po, lines, 500000, NS(percentage="2", absolute_minor=5000)
    )
    assert (
        next(c for c in checks if c["code"] == "AMOUNT_TOLERANCE")["status"] == expected
    )
    if variance > 0:
        assert (
            next(c for c in checks if c["code"] == "PO_BALANCE_EXCEEDED")["status"]
            == "FAIL"
        )


def test_zero_balance_is_safe():
    data = fixture_data()
    data["matched_vendor_id"] = "V-001"
    po = NS(
        vendor_id="V-001",
        entity="US-LOGISTICS",
        currency="USD",
        status="OPEN",
        authorized_minor=0,
        partial=False,
    )
    checks = policy_checks(data, po, [], 0, NS(percentage="2", absolute_minor=5000))
    assert decision(checks) == "NEEDS_REVIEW"


def test_blocking_precedence():
    assert (
        decision(
            [
                check("review", False, "Review"),
                check("block", False, "Block", blocking=True),
            ]
        )
        == "BLOCKED"
    )
    assert decision([check("review", False, "Review")]) == "NEEDS_REVIEW"
    assert decision([check("pass", True, "Pass")]) == "READY_FOR_APPROVAL"


def test_candidate_ranking_capacity_and_category():
    data = fixture_data()
    pos = [
        NS(id="p1", status="OPEN", currency="USD", entity="US-LOGISTICS"),
        NS(id="p2", status="OPEN", currency="USD", entity="US-LOGISTICS"),
    ]
    result = rank_candidates(
        data,
        pos,
        {"p1": 400000, "p2": 500000},
        {p.id: [NS(category="BASE_FREIGHT")] for p in pos},
    )
    assert result[0]["po_id"] == "p2"
    assert result[0]["reasons"]
