"""The guardrail primitives and /v1.0/guardrail/*: guidance for the request,
a verdict and a reask for the response, and never an LLM call of their own."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.guidance import (
    BARE_TEXT_INSTRUCTION,
    BASE_GUIDANCE,
    guidance,
    merge_guidance,
)
from app.main import app
from app.route_table import registered_routes
from app.models import (
    Config,
    FrenchGenderSeparatorType,
    GermanGenderEndingType,
    LangWithAutoType,
)
from tests.test_api import set_redis  # noqa: F401  (fixture)
from tests.test_llm_calls import answer, prompt_with


def test_guidance_has_base_text():
    assert guidance(Config()).startswith(BASE_GUIDANCE)


@pytest.mark.parametrize(
    "lang, german, french",
    [
        (None, True, True),
        (LangWithAutoType.AUTO, True, True),
        (LangWithAutoType.DE, True, False),
        (LangWithAutoType.deCH, True, False),
        (LangWithAutoType.FR, False, True),
        (LangWithAutoType.EN, False, False),
        (LangWithAutoType.enUS, False, False),
    ],
)
def test_guidance_lines_per_language(lang, german, french):
    text = guidance(Config(), lang)

    assert ("When writing German" in text) is german
    assert ("When writing French" in text) is french


def test_guidance_german_example():
    config = Config(german_gender_ending=GermanGenderEndingType.COLON)

    assert '"Lehrer:in"' in guidance(config)


def test_guidance_inklusivum_has_no_german_line():
    config = Config(german_gender_ending=GermanGenderEndingType.INKLUSIVUM)

    assert "When writing German" not in guidance(config)


def test_merge_appends_to_system_message():
    system = {"role": "system", "content": "Be brief."}
    user = {"role": "user", "content": "Hi"}
    messages = [system, user]

    merged = merge_guidance(messages, "Be kind.")

    assert merged == [{"role": "system", "content": "Be brief.\n\nBe kind."}, user]
    assert system == {"role": "system", "content": "Be brief."}
    assert messages == [system, user]


def test_merge_prepends_system_message():
    user = {"role": "user", "content": "Hi"}

    assert merge_guidance([user], "Be kind.") == [
        {"role": "system", "content": "Be kind."},
        user,
    ]


def test_merge_into_parts_system_message():
    system = {"role": "system", "content": [{"type": "text", "text": "Be brief."}]}

    merged = merge_guidance([system], "Be kind.")

    assert merged[0]["content"] == [
        {"type": "text", "text": "Be brief."},
        {"type": "text", "text": "Be kind."},
    ]
    assert system["content"] == [{"type": "text", "text": "Be brief."}]


def test_default_system_prompt_unchanged(monkeypatch):
    """/v1.0/rephrase and the AI suggestions keep the prompt they had."""
    prompt, calls = prompt_with(monkeypatch, answer("ok"))

    asyncio.run(prompt.handle("hi"))

    system = calls[0]["messages"][0]["content"]
    assert system == BASE_GUIDANCE + "\n\n" + BARE_TEXT_INSTRUCTION
    assert "Do not make biased assumptions." in system
    assert '"Here is .."' in system


AUTH = {"X-TESTING-AUTH": "default@gmail.com"}


@pytest.fixture
def llm_calls(monkeypatch):
    """What the endpoint sent to a model: nothing, if it keeps its promise."""
    calls = []

    async def acompletion(**kwargs):
        calls.append(kwargs)
        return answer("unexpected")

    monkeypatch.setattr("app.prompt.litellm.acompletion", acompletion)
    return calls


def post(path, body, headers=AUTH):
    with TestClient(app) as client:
        return client.post(path, json=body, headers=headers)


def test_input_adds_guidance(set_redis, llm_calls):  # noqa: F811
    user = {"role": "user", "content": "Write a job ad."}

    response = post("/v1.0/guardrail/input", {"messages": [user]})

    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "modify"
    assert body["messages"][0] == {"role": "system", "content": body["guidance"]}
    assert body["messages"][1] == user
    assert body["guidance"].startswith(BASE_GUIDANCE)


def test_input_respects_config(set_redis, llm_calls):  # noqa: F811
    response = post(
        "/v1.0/guardrail/input",
        {
            "messages": [{"role": "user", "content": "Schreib ein Inserat."}],
            "lang": "de",
            "config": {"german_gender_ending": ":in"},
        },
    )

    assert response.status_code == 200
    assert '"Lehrer:in"' in response.json()["guidance"]
    assert "When writing French" not in response.json()["guidance"]


def test_input_passes_other_messages_through(set_redis, llm_calls):  # noqa: F811
    tool_turn = {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "1",
                "type": "function",
                "function": {"name": "f", "arguments": "{}"},
            }
        ],
    }
    messages = [{"role": "user", "content": "Look it up."}, tool_turn]

    response = post("/v1.0/guardrail/input", {"messages": messages})

    assert response.status_code == 200
    assert response.json()["messages"][1:] == messages


def test_input_requires_a_user(set_redis, llm_calls):  # noqa: F811
    response = post(
        "/v1.0/guardrail/input",
        {"messages": [{"role": "user", "content": "Hi"}]},
        headers={},
    )

    assert response.status_code == 401


def test_input_makes_no_llm_call(set_redis, llm_calls):  # noqa: F811
    response = post(
        "/v1.0/guardrail/input", {"messages": [{"role": "user", "content": "Hi"}]}
    )

    assert response.status_code == 200
    assert llm_calls == []


FLAGGED = "The chairman called the policemen."


def check_output(body, headers=AUTH):
    return post("/v1.0/guardrail/output", body, headers)


def test_output_fail_with_reask(set_redis, llm_calls):  # noqa: F811
    response = check_output({"response": FLAGGED, "lang": "en"})

    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "fail"
    assert body["findings"]
    assert body["language"] == "en"
    assert body["reask"]["role"] == "user"
    assert FLAGGED in body["reask"]["content"]


def test_output_pass(set_redis, llm_calls):  # noqa: F811
    response = check_output({"response": "We support inclusion, diversity and equity."})

    assert response.status_code == 200
    assert response.json()["verdict"] == "pass"
    assert "reask" not in response.json()


def test_output_threshold(set_redis, llm_calls):  # noqa: F811
    findings = check_output({"response": FLAGGED, "lang": "en"}).json()["findings"]
    actionable = len([f for f in findings if f.get("alternatives")])

    at = check_output({"response": FLAGGED, "lang": "en", "threshold": actionable})
    above = check_output(
        {"response": FLAGGED, "lang": "en", "threshold": actionable + 1}
    )

    assert at.json()["verdict"] == "fail"
    assert above.json()["verdict"] == "pass"
    assert "reask" not in above.json()


def test_output_rejects_threshold_below_one(set_redis, llm_calls):  # noqa: F811
    response = check_output({"response": FLAGGED, "threshold": 0})

    assert response.status_code == 422


NEUTRAL = "This is a perfectly neutral sentence about the weather today. "


def test_a_long_answer_is_checked_in_full(set_redis, llm_calls):  # noqa: F811
    """Past TEXT_MAX_LENGTH the answer is checked in parts, and the findings
    point into the whole answer."""
    answer = NEUTRAL * 20 + "The chairman called the policemen."

    body = check_output({"response": answer, "lang": "en"}).json()

    assert body["verdict"] == "fail"
    assert body["limit_reached"] is False
    texts = {answer[f["start"] : f["end"]] for f in body["findings"]}
    assert {"chairman", "policemen"} <= texts


def test_an_answer_over_the_cap_is_checked_up_to_it(
    set_redis, llm_calls, monkeypatch
):  # noqa: F811
    """Beyond GUARDRAIL_MAX_LENGTH the rest goes unchecked, which
    `limit_reached` says; the guardrail assists, so that is not a fail."""
    monkeypatch.setattr("app.guardrail.GUARDRAIL_MAX_LENGTH", 2000)
    answer = NEUTRAL * 40 + "The chairman called the policemen."

    body = check_output({"response": answer, "lang": "en"}).json()

    assert body["verdict"] == "pass"
    assert body["limit_reached"] is True


def test_output_empty_response_passes(set_redis, llm_calls):  # noqa: F811
    response = check_output({"response": ""})

    assert response.status_code == 200
    assert response.json()["verdict"] == "pass"
    assert response.json()["findings"] == []


def test_output_requires_a_user(set_redis, llm_calls):  # noqa: F811
    assert check_output({"response": FLAGGED}, headers={}).status_code == 401


def test_output_makes_no_llm_call(set_redis, llm_calls):  # noqa: F811
    response = check_output({"response": FLAGGED, "lang": "en"})

    assert response.status_code == 200
    assert llm_calls == []


def test_output_reports_an_unknown_language_as_null(set_redis, llm_calls):  # noqa: F811
    """The spec's `language: null`, not a missing key."""
    body = check_output({"response": ""}).json()

    assert "language" in body
    assert body["language"] is None


@pytest.fixture
def open_deployment():
    """REQUIRE_AUTH off, as a deployment that answers anyone chooses."""
    from app.main import context

    context.settings.require_auth = False
    yield
    context.settings.require_auth = True


def test_open_deployment_checks_without_a_key(
    set_redis, llm_calls, open_deployment  # noqa: F811
):
    """With REQUIRE_AUTH off the guardrail answers anyone, as /v2.4/check does:
    the operator chose that, so there is no mistyped key to hide."""
    response = check_output({"response": FLAGGED, "lang": "en"}, headers={})

    assert response.status_code == 200
    assert response.json()["verdict"] == "fail"


def test_open_deployment_adds_guidance_without_a_key(
    set_redis, llm_calls, open_deployment  # noqa: F811
):
    response = post(
        "/v1.0/guardrail/input",
        {"messages": [{"role": "user", "content": "Hi"}]},
        headers={},
    )

    assert response.status_code == 200
    assert response.json()["guidance"].startswith(BASE_GUIDANCE)


@pytest.mark.parametrize("suffix, example", [("short", "utilisateur·rice"), ("full", "utilisateur·trice")])
def test_guidance_names_the_french_suffix(suffix, example):
    config = Config(french_gender_suffix=suffix)

    assert f'"{example}"' in guidance(config)


def test_guidance_french_example():
    config = Config(french_gender_separator=FrenchGenderSeparatorType.POINT)

    assert '"étudiant.e"' in guidance(config)


def test_input_passes_non_text_parts_through(set_redis, llm_calls):  # noqa: F811
    user = {
        "role": "user",
        "content": [
            {"type": "text", "text": "What is in this picture?"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        ],
    }

    response = post("/v1.0/guardrail/input", {"messages": [user]})

    assert response.status_code == 200
    assert response.json()["messages"][1] == user


def test_output_passes_text_in_no_language(set_redis, llm_calls):  # noqa: F811
    """Not only an empty answer: one whose language cannot be told passes too."""
    response = check_output({"response": "12345 67890 !!! ???"})

    assert response.status_code == 200
    assert response.json()["verdict"] == "pass"


def test_guardrail_routes_have_their_own_version(monkeypatch):
    """Gateways are configured with these paths: they move with the guardrail
    contract, not with /v1.0/rephrase's. Both versions are 1.0 today, so the
    routes are rebuilt with the guardrail version moved on, to tell them apart."""
    import importlib

    import app.routes.guardrail as plain
    import app.routes.guardrail_litellm as litellm_adapter
    import app.version_validators as versions

    assert any("/guardrail/" in route.path for _, route in registered_routes(app))
    monkeypatch.setattr(versions, "GUARDRAIL_API_VERSION", "9.9")
    try:
        paths = [
            route.path
            for module in (importlib.reload(plain), importlib.reload(litellm_adapter))
            for route in module.router.routes
        ]
    finally:
        monkeypatch.undo()
        importlib.reload(plain)
        importlib.reload(litellm_adapter)

    assert paths
    assert all(path.startswith("/v9.9/guardrail/") for path in paths)


def test_output_does_not_need_languagetool(set_redis, llm_calls, monkeypatch):  # noqa: F811
    """The guardrail sits in front of every model call; a LanguageTool outage
    must not take it down. It does not use LanguageTool at all."""
    from app.main import context

    monkeypatch.setattr(context.settings, "languagetool_api", "http://127.0.0.1:9/v2")

    response = check_output({"response": "Die Lehrer kommen morgen.", "lang": "de"})

    assert response.status_code == 200
    assert response.json()["verdict"] == "fail"


def test_guidance_endpoint(set_redis, llm_calls):  # noqa: F811
    """The bare guidance, for gateways that can only set a fixed system prompt."""
    with TestClient(app) as client:
        response = client.get("/v1.0/guardrail/guidance", headers=AUTH)

    assert response.status_code == 200
    assert response.json()["guidance"] == guidance(Config())


def test_guidance_endpoint_follows_the_config(set_redis, llm_calls):  # noqa: F811
    """test@gmail.com's organization forces the "In" format."""
    with TestClient(app) as client:
        response = client.get(
            "/v1.0/guardrail/guidance",
            params={"lang": "de"},
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )

    assert response.status_code == 200
    assert '"LehrerIn"' in response.json()["guidance"]
    assert "When writing French" not in response.json()["guidance"]


def test_guidance_endpoint_requires_a_user(set_redis, llm_calls):  # noqa: F811
    with TestClient(app) as client:
        assert client.get("/v1.0/guardrail/guidance").status_code == 401


def test_reask_asks_to_rephrase_what_has_no_alternative(
    set_redis, llm_calls
):  # noqa: F811
    """A finding without alternatives does not fail the answer, but where the
    answer fails anyway the model is asked to rephrase it too, and why."""
    body = check_output({"response": "Die Lehrer sind #diebesten!", "lang": "de"}).json()

    assert body["verdict"] == "fail"
    issues = json.loads(body["reask"]["content"].split('"issues list":\n', 1)[1])
    rephrase = [i for i in issues if i["issue"] == "#diebesten"]
    assert rephrase and rephrase[0]["alternatives"] == []
    assert rephrase[0]["explanation"]


def test_no_alternative_alone_does_not_fail(set_redis, llm_calls):  # noqa: F811
    body = check_output({"response": "Wir sind #diebesten!", "lang": "de"}).json()

    assert body["verdict"] == "pass"
    assert body["findings"]


@pytest.mark.parametrize("parts", [False, True], ids=["string", "content parts"])
def test_input_leaves_guided_messages_alone(parts, set_redis, llm_calls):  # noqa: F811
    """A client that keeps its conversation sends the guided messages back;
    they must not collect a second copy each turn."""
    user = {"role": "user", "content": "Write a job ad."}
    system = {"role": "system", "content": "You are helpful."}
    if parts:
        system["content"] = [{"type": "text", "text": "You are helpful."}]
    first = post("/v1.0/guardrail/input", {"messages": [system, user]}).json()

    again = post("/v1.0/guardrail/input", {"messages": first["messages"]}).json()

    assert first["action"] == "modify"
    assert again["action"] == "none"
    assert again["messages"] == first["messages"]


@pytest.mark.parametrize(
    "path,body",
    [
        ("/v1.0/guardrail/input", {"messages": [{"role": "user", "content": "Hi"}]}),
        ("/v1.0/guardrail/output", {"response": "The chairman is late."}),
        ("/v2.4/check", {"text": "The chairman is late."}),
    ],
)
def test_a_null_config_means_no_config(path, body, set_redis, llm_calls):  # noqa: F811
    response = post(path, {**body, "config": None})

    assert response.status_code == 200


def test_output_keeps_rewrite_alternatives_as_suggestions(
    set_redis, llm_calls, monkeypatch  # noqa: F811
):
    # The reask has the gateway's model rewrite the answer, so an alternative
    # that needs a rewrite stays a suggestion, whatever
    # UNFIXED_ALTERNATIVES_AS_INSPIRATION says for users without an LLM.
    from app.main import context

    monkeypatch.setattr(context.settings, "unfixed_alternatives_as_inspiration", True)
    findings = check_output({"response": "Der neue Lehrer kam."}).json()["findings"]
    [lehrer] = [f for f in findings if f["text"] == "Lehrer"]
    alternative = next(a for a in lehrer["alternatives"] if a["text"] == "Lehrer*in")
    assert alternative["sentence_fit"] == "rewrite"
    assert "inspiration" not in alternative
