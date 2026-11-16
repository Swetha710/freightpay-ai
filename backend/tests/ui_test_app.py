"""Isolated browser fixture server. NEVER use as a normal application entrypoint."""

import os
import sys
from pathlib import Path

if os.environ.get("FREIGHTPAY_BROWSER_TEST") != "1":
    raise RuntimeError(
        "This ASGI entrypoint is only for explicit isolated browser tests"
    )
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.main import app as app
from app.seed import SAMPLES
from app.services import workflow
from app.schemas import Extraction
from conftest import fixture_data
from test_batch_upload import partial


class BrowserTestProvider:
    def extract(self, text, images):
        for number, amount in [("QA-2026-07", "2000.00"), ("QA-2026-08", "2500.00")]:
            if number in text:
                return Extraction.model_validate(partial(number, amount)), {
                    "provider": "test-only"
                }
        sample = next((sample for sample in SAMPLES if sample["number"] in text), None)
        if sample is None and images:
            sample = SAMPLES[1]
        if sample is None:
            raise RuntimeError("No browser test extraction fixture matches this input")
        return Extraction.model_validate(fixture_data(sample)), {
            "provider": "test-only",
            "model": "browser-test-fixture",
            "duration_ms": 0,
        }


workflow.GeminiProvider = BrowserTestProvider
