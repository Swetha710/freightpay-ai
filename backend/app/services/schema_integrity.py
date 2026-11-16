"""Add the financial identity constraint to legacy tables without data loss."""

from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError


def ensure_canonical_uniqueness(engine):
    inspector = inspect(engine)
    constraints = inspector.get_unique_constraints("invoices")
    indexes = inspector.get_indexes("invoices")
    if any(c.get("column_names") == ["canonical_key"] for c in constraints):
        return
    if any(
        i.get("unique") and i.get("column_names") == ["canonical_key"] for i in indexes
    ):
        return
    if "canonical_key" not in {c["name"] for c in inspector.get_columns("invoices")}:
        raise RuntimeError(
            "Legacy invoice schema lacks canonical_key. Back up and migrate the database before starting."
        )
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE UNIQUE INDEX uq_invoices_canonical_identity ON invoices (canonical_key)"
                )
            )
    except IntegrityError as error:
        raise RuntimeError(
            "Conflicting canonical invoice identities prevent startup. Back up and reconcile the duplicate obligations; no records were reset."
        ) from error
