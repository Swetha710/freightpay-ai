"""Deterministic financial controls. No AI calls or binary-float money."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher

D = Decimal


def minor(value):
    if value is None:
        return None
    number = D(str(value)) * 100
    if not number.is_finite() or number != number.to_integral_value():
        raise ValueError("Money must have at most two decimal places")
    return int(number)


def normalize_name(value):
    return re.sub(r"[^a-z0-9]", "", (value or "").casefold())


def normalize_number(value):
    return value.strip().upper() if value and value.strip() else None


def check(
    code,
    passed,
    explanation,
    expected=None,
    actual=None,
    blocking=False,
    skipped=False,
    evidence=None,
):
    return dict(
        code=code,
        status="SKIPPED" if skipped else "PASS" if passed else "FAIL",
        explanation=explanation,
        expected=expected,
        actual=actual,
        blocking=blocking,
        evidence=evidence or {},
    )


def decision(checks):
    if any(c["status"] == "FAIL" and c["blocking"] for c in checks):
        return "BLOCKED"
    if any(c["status"] in ("FAIL", "WARNING") for c in checks):
        return "NEEDS_REVIEW"
    return "READY_FOR_APPROVAL"


def match_vendor(name, vendors):
    key = normalize_name(name)
    exact = [
        v
        for v in vendors
        if key and key in [normalize_name(v.name), *map(normalize_name, v.aliases)]
    ]
    if len(exact) == 1:
        return exact[0], check(
            "VENDOR_MATCH",
            True,
            "Matched approved master name or known alias.",
            actual=exact[0].name,
        )
    fuzzy = sorted(
        [
            (SequenceMatcher(None, key, normalize_name(v.name)).ratio(), v.name)
            for v in vendors
        ],
        reverse=True,
    )[:3]
    return None, check(
        "VENDOR_AMBIGUOUS" if exact else "VENDOR_NOT_FOUND",
        False,
        "Analyst confirmation is required; fuzzy similarity never authorizes a vendor.",
        evidence={
            "suggestions": [
                {"name": n, "similarity": str(round(s, 3))} for s, n in fuzzy
            ]
        },
    )


def validate_invoice(data, tolerance=1):
    checks = []
    for field in ("vendor_name", "invoice_number", "invoice_date", "currency", "total"):
        checks.append(
            check(
                "REQUIRED_" + field.upper(),
                bool(data.get(field) and str(data[field]).strip()),
                "Required field: " + field.replace("_", " "),
                actual=data.get(field),
            )
        )
    try:
        date.fromisoformat(data.get("invoice_date") or "")
        valid_date = True
    except ValueError:
        valid_date = False
    checks.append(
        check(
            "INVOICE_DATE",
            valid_date,
            "Invoice date must be a valid ISO calendar date.",
            actual=data.get("invoice_date"),
        )
    )
    checks.append(
        check(
            "SUPPORTED_CURRENCY",
            data.get("currency") == "USD",
            "MVP supports USD invoices only.",
            expected="USD",
            actual=data.get("currency"),
        )
    )
    values = {}
    for field in ("subtotal", "tax", "total"):
        try:
            values[field] = minor(data.get(field))
        except (ValueError, InvalidOperation):
            values[field] = None
    total, subtotal, tax = (values[x] for x in ("total", "subtotal", "tax"))
    checks.append(
        check(
            "POSITIVE_AMOUNT",
            total is not None and total > 0,
            "Invoice total must be positive and exactly representable in cents.",
            actual=total,
        )
    )
    checks.append(
        check(
            "TAX_CONVENTION",
            subtotal is not None and tax is not None and tax >= 0,
            "Subtotal and separately stated nonnegative tax are required; authorization is tax-inclusive.",
        )
    )
    checks.append(
        check(
            "TOTAL_ARITHMETIC",
            None not in (total, subtotal, tax)
            and abs((subtotal or 0) + (tax or 0) - (total or 0)) <= tolerance,
            "Subtotal plus tax must equal total within rounding tolerance.",
            expected=None if subtotal is None or tax is None else subtotal + tax,
            actual=total,
        )
    )
    amounts = []
    for index, line in enumerate(data.get("lines", [])):
        try:
            amount = minor(line.get("amount"))
        except (ValueError, InvalidOperation):
            amount = None
        checks.append(
            check(
                "LINE_AMOUNT_" + str(index + 1),
                amount is not None and amount >= 0,
                "Line amounts must be supported positive or zero cent values.",
                actual=amount,
            )
        )
        amounts.append(amount)
        if line.get("quantity") is not None and line.get("unit_price") is not None:
            product = D(line["quantity"]) * D(line["unit_price"]) * 100
            checks.append(
                check(
                    "LINE_QUANTITY_" + str(index + 1),
                    amount is not None
                    and abs(product - D(amount)) <= tolerance
                    and D(line["quantity"]) > 0,
                    "Quantity multiplied by unit price must reconcile.",
                    expected=str(product),
                    actual=amount,
                )
            )
    checks.append(
        check(
            "LINE_TOTAL",
            bool(amounts)
            and all(a is not None for a in amounts)
            and subtotal is not None
            and abs(sum(a or 0 for a in amounts) - (subtotal or 0)) <= tolerance,
            "Line amounts must reconcile with subtotal.",
            expected=subtotal,
            actual=sum(a or 0 for a in amounts),
        )
    )
    checks.append(
        check(
            "INVOICE_TYPE",
            data.get("invoice_type") in ("FINAL", "PARTIAL"),
            "Credit notes and unknown invoice types require review.",
            actual=data.get("invoice_type"),
        )
    )
    return checks


def rank_candidates(data, pos, balances, lines_by_po):
    requested = minor(data.get("total")) or 0
    categories = {line["category"] for line in data["lines"]}
    ranked = []
    for po in pos:
        if (
            po.status != "OPEN"
            or po.currency != data.get("currency")
            or po.entity != "US-LOGISTICS"
        ):
            continue
        balance = balances[po.id]
        allowed = {line.category for line in lines_by_po[po.id]}
        overlap = len(categories & allowed)
        # Transparent integer ranking: capacity, category overlap, proximity.
        score = (100 if requested <= balance else 0) + overlap * 10
        ranked.append(
            dict(
                po_id=po.id,
                score=score,
                remaining_minor=balance,
                distance_minor=abs(balance - requested),
                reasons=[
                    "Same vendor, currency and buying entity",
                    "Open PO",
                    f"{overlap} authorized charge categories overlap",
                    "Sufficient balance"
                    if balance >= requested
                    else "Insufficient balance",
                ],
            )
        )
    return sorted(
        ranked, key=lambda item: (-item["score"], item["distance_minor"], item["po_id"])
    )


def policy_checks(
    data,
    po,
    lines,
    remaining,
    policy,
    allocated_categories=None,
    allocated_quantities=None,
):
    total = minor(data.get("total"))
    checks = [
        check(
            "PO_VENDOR",
            data.get("matched_vendor_id") == po.vendor_id,
            "PO must belong to the matched vendor.",
            expected=po.vendor_id,
            actual=data.get("matched_vendor_id"),
        ),
        check(
            "PO_ENTITY",
            po.entity == "US-LOGISTICS",
            "PO must belong to the buying entity.",
        ),
        check("PO_OPEN", po.status == "OPEN", "PO must be open.", actual=po.status),
        check(
            "CURRENCY_MISMATCH",
            data.get("currency") == po.currency,
            "Invoice and PO currencies must match.",
            expected=po.currency,
            actual=data.get("currency"),
        ),
        check(
            "PO_BALANCE_EXCEEDED",
            total is not None and 0 < total <= remaining,
            "Approval may never allocate above the remaining authorized balance.",
            expected=remaining,
            actual=total,
            evidence={
                "authorized_minor": po.authorized_minor,
                "allocated_minor": po.authorized_minor - remaining,
                "remaining_minor": remaining,
            },
        ),
    ]
    allowed = {line.category for line in lines}
    unauthorized = sorted({line["category"] for line in data["lines"]} - allowed)
    checks.append(
        check(
            "UNAUTHORIZED_CHARGE",
            not unauthorized,
            "Each charge category requires independent PO authorization.",
            expected=sorted(allowed),
            actual=unauthorized,
        )
    )
    partial = data.get("invoice_type") == "PARTIAL"
    checks.append(
        check(
            "PARTIAL_ALLOWED",
            not partial or po.partial,
            "Partial invoices require explicit PO permission.",
        )
    )
    variance = None if total is None else total - remaining
    permitted = (
        min(D(remaining) * D(policy.percentage) / 100, D(policy.absolute_minor))
        if remaining > 0
        else D(0)
    )
    checks.append(
        check(
            "AMOUNT_TOLERANCE",
            partial
            or (variance is not None and remaining > 0 and abs(variance) <= permitted),
            "Final invoices must pass both percentage and absolute variance limits. Partial invoices are evaluated against authorized capacity.",
            expected=str(permitted),
            actual=variance,
            skipped=partial,
            evidence={
                "percentage": policy.percentage,
                "absolute_minor": policy.absolute_minor,
            },
        )
    )
    used_amounts = allocated_categories or {}
    used_quantities = allocated_quantities or {}
    for category in sorted(allowed):
        authorized = sum(
            line.amount_minor for line in lines if line.category == category
        )
        requested = sum(
            minor(line.get("amount")) or 0
            for line in data["lines"]
            if line["category"] == category
        )
        # Category amounts are authorization limits; tolerance cannot override them.
        checks.append(
            check(
                "CATEGORY_LIMIT_" + category,
                requested + used_amounts.get(category, 0) <= authorized,
                "Cumulative category charges must remain authorized.",
                expected=authorized,
                actual=requested + used_amounts.get(category, 0),
            )
        )
        po_category_lines = [line for line in lines if line.category == category]
        inv_category_lines = [
            line for line in data["lines"] if line["category"] == category
        ]
        if any(line.quantity is not None for line in po_category_lines):
            quantity_complete = all(
                line.get("quantity") is not None for line in inv_category_lines
            )
            qty = sum(
                (D(line.get("quantity") or "0") for line in inv_category_lines), D(0)
            ) + D(used_quantities.get(category, "0"))
            max_qty = sum((D(line.quantity or "0") for line in po_category_lines), D(0))
            checks.append(
                check(
                    "PO_QUANTITY_" + category,
                    quantity_complete and qty <= max_qty,
                    "Cumulative line quantities must not exceed authorization.",
                    expected=str(max_qty),
                    actual=str(qty),
                )
            )
        prices = [
            D(line.unit_price)
            for line in po_category_lines
            if line.unit_price is not None
        ]
        if prices:
            valid_prices = all(
                line.get("unit_price") is not None
                and D(line["unit_price"]) <= max(prices)
                for line in inv_category_lines
            )
            checks.append(
                check(
                    "PO_UNIT_PRICE_" + category,
                    valid_prices,
                    "Invoice unit prices must not exceed the authorized category unit price.",
                    expected=str(max(prices)),
                )
            )
    return checks
