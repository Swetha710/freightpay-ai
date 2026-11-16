import base64
import json
from types import SimpleNamespace as NS

import httpx
import pytest
from google.genai import errors, types

from app.config import settings
from app.schemas import Extraction
from app.services import ai_extraction
from conftest import fixture_data, upload_data


@pytest.fixture
def sdk(monkeypatch):
    state = NS(calls=[], delays=[], client_options=None, outcomes=[], closed=False)

    class Client:
        def __init__(self, **kwargs):
            state.client_options = kwargs
            self.models = NS(generate_content=self.generate)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            state.closed = True

        def generate(self, **kwargs):
            state.calls.append(kwargs)
            if state.outcomes:
                outcome = state.outcomes.pop(0)
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome
            return NS(
                text=json.dumps(fixture_data()),
                usage_metadata=types.GenerateContentResponseUsageMetadata(
                    prompt_token_count=500,
                    candidates_token_count=200,
                    total_token_count=700,
                ),
            )

    monkeypatch.setattr(ai_extraction.genai, "Client", Client)
    monkeypatch.setattr(settings, "gemini_api_key", "test-only-key")
    monkeypatch.setattr(ai_extraction.time, "sleep", state.delays.append)
    return state


def test_real_sdk_schema_text_and_usage(sdk):
    data, metadata = ai_extraction.GeminiProvider().extract("actual invoice text", [])
    assert isinstance(data, Extraction)
    request = sdk.calls[0]
    assert request["config"].response_schema is Extraction
    assert request["config"].response_mime_type == "application/json"
    assert request["config"].automatic_function_calling.disable is True
    assert request["contents"][0].parts[0].text.endswith("actual invoice text")
    assert sdk.client_options["vertexai"] is False
    assert (
        sdk.client_options["http_options"].timeout == settings.ai_timeout_seconds * 1000
    )
    assert sdk.client_options["http_options"].retry_options.attempts == 1
    assert metadata["usage"]["total_tokens"] == 700
    assert metadata["provider"] == "google-gemini" and sdk.closed


def test_scanned_page_uses_bytes_not_a_file_name(sdk):
    content = b"actual-png-content"
    ai_extraction.GeminiProvider().extract(
        "PAGE 1: no text", [(1, base64.b64encode(content).decode())]
    )
    parts = sdk.calls[0]["contents"][0].parts
    assert parts[1].text == "Source image page 1"
    assert parts[2].inline_data.data == content
    assert parts[2].inline_data.mime_type == "image/png"


@pytest.mark.parametrize("text", ["not JSON", "{}", "", '{"total":"NaN"}'])
def test_invalid_responses_retry_three_times(sdk, text):
    sdk.outcomes = [NS(text=text)] * 3
    with pytest.raises(
        ai_extraction.ExtractionFailure, match="invalid invoice response"
    ) as captured:
        ai_extraction.GeminiProvider().extract("invoice", [])
    assert captured.value.code == "invalid_model_response"
    assert len(sdk.calls) == 3 and sdk.delays == [1, 2] and sdk.closed


@pytest.mark.parametrize(
    "error",
    [
        httpx.ReadTimeout("timeout"),
        TimeoutError("timeout"),
        httpx.ConnectError("network"),
    ],
)
def test_timeouts_and_network_failures_are_bounded(sdk, error):
    sdk.outcomes = [error] * 3
    with pytest.raises(ai_extraction.ExtractionFailure) as captured:
        ai_extraction.GeminiProvider().extract("invoice", [])
    assert captured.value.retryable
    assert len(sdk.calls) == 3 and sdk.delays == [1, 2]


@pytest.mark.parametrize(
    "status,expected",
    [
        (401, "authentication_or_permission_error"),
        (403, "authentication_or_permission_error"),
        (404, "model_access_error"),
        (400, "invalid_extraction_request"),
    ],
)
def test_nontransient_api_errors_never_retry_or_expose_body(sdk, status, expected):
    sdk.outcomes = [
        errors.APIError(status, {"error": {"message": "secret raw payload"}})
    ]
    with pytest.raises(ai_extraction.ExtractionFailure) as captured:
        ai_extraction.GeminiProvider().extract("invoice", [])
    assert captured.value.code == expected
    assert "secret" not in str(captured.value)
    assert len(sdk.calls) == 1 and not sdk.delays


def test_rate_limit_honors_google_retry_info(sdk):
    error = errors.APIError(
        429,
        {
            "error": {
                "details": [
                    {
                        "@type": "type.googleapis.com/google.rpc.RetryInfo",
                        "retryDelay": "4s",
                    }
                ]
            }
        },
    )
    sdk.outcomes = [error] * 3
    with pytest.raises(ai_extraction.ExtractionFailure, match="free-tier quota"):
        ai_extraction.GeminiProvider().extract("invoice", [])
    assert len(sdk.calls) == 3 and sdk.delays == [4, 4]


def test_long_retry_after_asks_for_later_retry(sdk):
    response = httpx.Response(
        429,
        headers={"retry-after": "60"},
        request=httpx.Request("POST", "https://generativelanguage.googleapis.com"),
    )
    sdk.outcomes = [errors.APIError(429, {"error": {}}, response)]
    with pytest.raises(ai_extraction.ExtractionFailure, match="free-tier quota"):
        ai_extraction.GeminiProvider().extract("invoice", [])
    assert len(sdk.calls) == 1 and not sdk.delays


def test_server_error_can_recover(sdk):
    sdk.outcomes = [errors.APIError(503, {"error": {}})]
    data, _ = ai_extraction.GeminiProvider().extract("invoice", [])
    assert data.total == "5000"
    assert len(sdk.calls) == 2 and sdk.delays == [1]


def test_missing_key_never_calls_api(sdk, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        ai_extraction.GeminiProvider().extract("invoice", [])
    assert not sdk.calls


def test_safe_provider_failure_is_visible_in_workflow(workspace):
    client, fake, _ = workspace
    fake.error = ai_extraction.ExtractionFailure(
        "Gemini free-tier quota was reached. Retry later.",
        "rate_limit_exceeded",
        retryable=True,
    )
    uploaded = upload_data(client, fake)
    run = client.get("/api/runs/" + uploaded["run_id"]).json()
    assert run["status"] == "FAILED" and run["decision"] is None
    assert "Gemini free-tier quota" in run["error"]
    failed = next(e for e in run["events"] if e["status"] == "FAILED")
    assert failed["evidence"]["provider_code"] == "rate_limit_exceeded"
