import pytest
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.exc import IntegrityError
from app.services.schema_integrity import ensure_canonical_uniqueness


def test_missing_legacy_unique_index_is_added_and_enforced(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "legacy.db"))
    with engine.begin() as c:
        c.execute(
            text("CREATE TABLE invoices (id TEXT PRIMARY KEY, canonical_key TEXT)")
        )
        c.execute(text("INSERT INTO invoices VALUES ('a', 'ENTITY|VENDOR|INV')"))
    ensure_canonical_uniqueness(engine)
    ensure_canonical_uniqueness(engine)
    assert any(i["unique"] for i in inspect(engine).get_indexes("invoices"))
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(text("INSERT INTO invoices VALUES ('b', 'ENTITY|VENDOR|INV')"))
    engine.dispose()


def test_migration_refuses_conflicting_keys_without_reset(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "conflicts.db"))
    with engine.begin() as c:
        c.execute(
            text("CREATE TABLE invoices (id TEXT PRIMARY KEY, canonical_key TEXT)")
        )
        c.execute(text("INSERT INTO invoices VALUES ('a','same'), ('b','same')"))
    with pytest.raises(RuntimeError, match="reconcile"):
        ensure_canonical_uniqueness(engine)
    with engine.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM invoices")) == 2
    engine.dispose()
