import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.database import Base, engine, SessionLocal
from app.seed import seed, export_csv

Base.metadata.create_all(engine)
with SessionLocal() as session:
    seed(session)
    export_csv(session, Path(__file__).resolve().parents[1] / "data")
print("Database initialized; synthetic procurement CSVs exported.")
