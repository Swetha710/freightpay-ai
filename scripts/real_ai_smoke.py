"""Optional real-provider smoke test. Requires a running server with GEMINI_API_KEY.
Uses normal upload endpoints; creates real submissions in the selected workspace.
"""

import argparse
import json
import os
import time
from pathlib import Path
import httpx
from dotenv import load_dotenv

load_dotenv()
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--url", default="http://127.0.0.1:8000")
parser.add_argument("--output", default="storage/real_ai_smoke_results.json")
parser.add_argument(
    "--sample",
    action="append",
    help="Sample ID to process (repeatable); omit for all five",
)
args = parser.parse_args()
headers = (
    {"Authorization": "Bearer " + os.environ["ACCESS_TOKEN"]}
    if os.getenv("ACCESS_TOKEN")
    else {}
)
results = []
with httpx.Client(base_url=args.url, headers=headers, timeout=30) as client:
    health = client.get("/api/health")
    health.raise_for_status()
    if not health.json()["ai_configured"]:
        raise SystemExit(
            "Configure GEMINI_API_KEY on the server before running the real AI smoke test."
        )
    samples = client.get("/api/demo/sample-invoices")
    samples.raise_for_status()
    chosen = samples.json()
    if args.sample:
        unknown = set(args.sample) - {sample["id"] for sample in chosen}
        if unknown:
            raise SystemExit("Unknown sample IDs: " + ", ".join(sorted(unknown)))
        chosen = [sample for sample in chosen if sample["id"] in args.sample]
    for sample in chosen:
        document = client.get("/api/demo/sample-invoices/" + sample["id"])
        document.raise_for_status()
        response = client.post(
            "/api/invoices/upload",
            files={
                "file": (sample["id"] + ".pdf", document.content, "application/pdf")
            },
        )
        response.raise_for_status()
        submission = response.json()
        deadline = time.monotonic() + 240
        while True:
            response = client.get("/api/runs/" + submission["run_id"])
            response.raise_for_status()
            run = response.json()
            if run["status"] in ("FAILED", "COMPLETED") or time.monotonic() >= deadline:
                break
            time.sleep(0.75)
        results.append(
            {
                "sample": sample["id"],
                "expected_on_fresh_database": sample["expected"],
                "run": run,
            }
        )
        print(sample["id"], run["status"], run.get("decision"))
output = Path(args.output)
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(results, indent=2), encoding="utf-8")
print("Actual results saved to", output)
raise SystemExit(
    0
    if all(r["run"].get("decision") == r["expected_on_fresh_database"] for r in results)
    else 1
)
