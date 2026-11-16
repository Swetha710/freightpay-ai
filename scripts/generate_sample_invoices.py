import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.seed import generate_samples, generate_work_order

generate_samples(Path(__file__).resolve().parents[1] / "data" / "sample_invoices")
print("Generated six real synthetic invoice PDFs (including one image-only PDF).")

generate_work_order(Path(__file__).resolve().parents[1] / "data" / "sample_evidence")
