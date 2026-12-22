"""What reaches Sentry: no credential, no request body, no local variables,
and log and exception messages only through the privacy filter (AGENTS.md,
1.1). The user's text reaches Sentry in none of them."""

import json
from types import SimpleNamespace

import pytest
import sentry_sdk
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sentry_sdk.transport import Transport

from app.sentry import (
    sentry_clean_event_data,
    sentry_options,
    sentry_traces_sampler,
)


def event(path="/v1.0/guardrail/output", **request):
    return {
        "request": {
            "url": "https://nlp.example" + path,
            "headers": {"x-key": "a-real-key-0123456789", "user-agent": "curl"},
            "query_string": "api_key=a-real-key-0123456789&email=jane@acme.example",
            "data": {
                "response": "Call jane@acme.example at 0791234567",
                "messages": [{"role": "user", "content": "see https://x.example/a"}],
            },
            **request,
        }
    }


def test_an_error_event_carries_no_key_and_no_body():
    cleaned = sentry_clean_event_data(event(), {})
    request = cleaned["request"]

    assert "x-key" not in request["headers"]
    assert request["headers"]["user-agent"] == "curl"
    assert "query_string" not in request
    # Not filtered, gone: the filter catches emails and numbers, not the
    # sentences people write about themselves.
    assert "data" not in request


def test_stack_frames_carry_no_local_variables():
    frame = {"function": "checked_results", "vars": {"sentence": "My son is autistic"}}
    cleaned = sentry_clean_event_data(
        {"exception": {"values": [{"stacktrace": {"frames": [frame]}}]}}, {}
    )
    frame = cleaned["exception"]["values"][0]["stacktrace"]["frames"][0]
    assert "vars" not in frame
    assert frame["function"] == "checked_results"


def test_exception_messages_go_through_the_filter():
    cleaned = sentry_clean_event_data(
        {
            "exception": {
                "values": [{"type": "ValueError", "value": "bad jane@acme.example"}]
            }
        },
        {},
    )
    value = cleaned["exception"]["values"][0]
    assert value["type"] == "ValueError"
    assert "jane@acme.example" not in value["value"]


def test_log_messages_go_through_the_filter():
    """An ERROR log line becomes an event of its own; whatever a line quotes
    reaches Sentry only filtered."""
    cleaned = sentry_clean_event_data(
        {
            "message": "mail jane@acme.example",
            "logentry": {
                "message": "noun missing for %s",
                "params": ["jane@acme.example", 791234567],
                "formatted": "noun missing for jane@acme.example",
            },
            "breadcrumbs": {
                "values": [{"message": "call 0791234567", "category": "nlp_api"}]
            },
        },
        {},
    )

    assert "jane@acme.example" not in str(cleaned)
    assert "0791234567" not in str(cleaned)
    assert cleaned["logentry"]["message"] == "noun missing for %s"
    assert cleaned["breadcrumbs"]["values"][0]["category"] == "nlp_api"


def test_only_check_requests_are_traced():
    sampler = sentry_traces_sampler(0.25)

    assert sampler({"asgi_scope": {"path": "/v2.4/check"}}) == 0.25
    assert sampler({"asgi_scope": {"path": "/v1.0/write"}}) == 0
    # A caller's trace does not make another route traced.
    assert sampler({"asgi_scope": {"path": "/v1.0/write"}, "parent_sampled": True}) == 0
    assert sampler({}) == 0


class Capture(Transport):
    def __init__(self, options=None):
        super().__init__(options)
        self.items = []

    def capture_envelope(self, envelope):
        for item in envelope.items:
            payload = item.payload.json
            if payload is None:
                payload = item.payload.get_bytes().decode("utf-8", "replace")
            self.items.append((item.type, payload))


@pytest.fixture
def sent():
    """What the API's Sentry setup would send for requests to a small app
    with a /check route and another route, as JSON."""
    settings = SimpleNamespace(
        sentry_dsn="https://public@sentry.example/1",
        sentry_sample_rate=1.0,
        sentry_traces_sample_rate=1.0,
        sentry_profiles_sample_rate=0.0,
        environment="test",
    )
    transport = Capture()
    sentry_sdk.init(**sentry_options("test", settings), transport=transport)

    app = FastAPI()

    @app.post("/v2.4/check")
    async def check(request: Request):
        sentence = (await request.json())["text"]
        if sentence.startswith("fail"):
            raise ValueError("cannot check")
        return {"ok": True}

    @app.post("/v1.0/write")
    async def write(request: Request):
        await request.json()
        return {"ok": True}

    client = TestClient(app, raise_server_exceptions=False)
    # Names Sentry filters by itself (api_key, sessionid) and names it does
    # not (email, draft).
    headers = {
        "x-key": "a-real-key-0123456789",
        "cookie": "sessionid=a-session; draft=autistic",
    }
    client.post(
        "/v2.4/check?api_key=a-real-key-0123456789&email=jane@acme.example",
        json={"text": "My son is autistic"},
        headers=headers,
    )
    client.post(
        "/v2.4/check", json={"text": "fail: my son is autistic"}, headers=headers
    )
    client.post("/v1.0/write", json={"text": "Write about my son"}, headers=headers)
    sentry_sdk.flush()
    yield transport.items
    sentry_sdk.init()


def test_the_sdk_sends_an_error_and_check_spans(sent):
    types = [kind for kind, _ in sent]
    assert "event" in types
    assert "span" in types


def test_the_sdk_sends_no_key_no_cookie_and_no_text(sent):
    dump = json.dumps(sent, default=str)

    assert "a-real-key" not in dump
    assert "a-session" not in dump
    assert "jane@acme.example" not in dump
    assert "my son" not in dump.lower()
    assert "autistic" not in dump


def test_the_sdk_sends_no_span_for_other_routes(sent):
    spans = json.dumps([p for kind, p in sent if kind == "span"], default=str)

    assert "/v2.4/check" in spans
    assert "/v1.0/write" not in spans
