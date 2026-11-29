import json
import re

import pytest

from app.settings import DEBUG_SETTINGS, Settings, public_url


@pytest.fixture
def no_environment(monkeypatch):
    for name in ("ENVIRONMENT_TYPE", "ENVIRONMENT"):
        monkeypatch.delenv(name, raising=False)

    return monkeypatch


def test_environment_defaults(no_environment):
    settings = Settings(_env_file=None)
    # An image run without configuration serves no development routes.
    assert settings.environment_type == "production"
    assert settings.environment == "local"


def test_environment_from_the_environment(no_environment):
    no_environment.setenv("ENVIRONMENT_TYPE", "production")
    no_environment.setenv("ENVIRONMENT", "bfh")

    settings = Settings(_env_file=None)
    assert settings.environment_type == "production"
    assert settings.environment == "bfh"


@pytest.mark.parametrize(
    "key", ["change-me", "REPLACE-ME", "x" * 19, "spaces are not allowed in keys"]
)
def test_an_unusable_default_api_key_stops_the_start(monkeypatch, key):
    """Written to Redis on every start, so a placeholder would be a working,
    guessable key. The message says why, without the key."""
    monkeypatch.setenv("DEFAULT_API_KEY", key)

    with pytest.raises(ValueError, match="DEFAULT_API_KEY is not a usable key") as e:
        Settings.factory()
    assert key not in str(e.value)


@pytest.mark.parametrize("key", ["", "x" * 20, "a-B_9" * 8])
def test_a_usable_or_no_default_api_key_starts(monkeypatch, key):
    monkeypatch.setenv("DEFAULT_API_KEY", key)

    assert Settings.factory().default_api_key == key


def test_the_shipped_example_key_is_refused(monkeypatch):
    """.env.example ships a placeholder that has to be replaced."""
    with open(".env.example") as file:
        values = [
            line.split("=", 1)[1].strip()
            for line in file
            if line.startswith("DEFAULT_API_KEY=")
        ]
    assert values
    for value in values:
        monkeypatch.setenv("DEFAULT_API_KEY", value)
        with pytest.raises(ValueError, match="DEFAULT_API_KEY"):
            Settings.factory()


SECRET_NAME = re.compile(r"key|secret|password|token|dsn", re.IGNORECASE)
# Names the pattern catches that hold no secret: whether a key is required.
NOT_SECRET = {"require_api_key"}


def secret_names(names) -> list[str]:
    return [n for n in names if SECRET_NAME.search(n) and n not in NOT_SECRET]


def test_debug_settings_name_no_secret():
    """The allow-list is the only thing that decides what GET /settings shows,
    so a setting whose name says it is secret must never be on it."""
    assert not secret_names(DEBUG_SETTINGS)
    # A misspelt name would fail on every request rather than here.
    assert set(DEBUG_SETTINGS) <= set(Settings.model_fields)


def test_debug_view_leaves_out_secrets(monkeypatch):
    for name, value in {
        "LLM_API_KEY": "llm-secret",
        "AWS_SECRET_KEY": "aws-secret",
        "API_KEY_HMAC_KEY": "hmac-secret",
        "REDIS_PASSWORD": "redis-secret",
        "SLACK_BOT_TOKEN": "slack-secret",
        "SENTRY_DSN": "https://dsn-secret@sentry.example/1",
        "CONTEXT_CHECKER": '{"en": {"url": "https://cc.example", "api_key": "cc-secret"}}',
        "LANGUAGETOOL_API": "https://lt-user:lt-secret@lt.example:8010/v2?key=q-secret",
        "LLM_API_BASE": "https://llm.example/v1#frag-secret",
    }.items():
        monkeypatch.setenv(name, value)

    view = Settings(_env_file=None).debug_view()

    assert not secret_names(view)
    assert "secret" not in json.dumps(view, default=str)
    assert view["languagetool_api"] == "https://lt.example:8010/v2"
    assert view["llm_api_base"] == "https://llm.example/v1"
    assert view["context_checker"] == ["en"]


@pytest.mark.parametrize(
    "url,expected",
    [
        ("redis://user:pass@redis.example:6379/0", "redis://redis.example:6379/0"),
        ("http://[::1]:8010/v2", "http://[::1]:8010/v2"),
        ("https://example.org", "https://example.org"),
        ("", ""),
        (None, None),
        ("http://example.org:notaport/", "(not a URL)"),
    ],
)
def test_public_url(url, expected):
    assert public_url(url) == expected


def test_no_languagetool_unless_named(monkeypatch):
    """Text goes to no third party a deployment did not name."""
    monkeypatch.delenv("LANGUAGETOOL_API", raising=False)

    assert Settings(_env_file=None).languagetool_api == ""


@pytest.mark.parametrize(
    "name,value,message",
    [
        ("TESTING", "true", "TESTING is on in production"),
        ("MANAGEMENT_AUTH_ENABLED", "false", "MANAGEMENT_AUTH_ENABLED is off"),
    ],
)
def test_test_switches_stop_a_production_start(monkeypatch, name, value, message):
    monkeypatch.setenv("ENVIRONMENT_TYPE", "production")
    monkeypatch.setenv("TESTING", "false")
    monkeypatch.setenv("MANAGEMENT_AUTH_ENABLED", "true")
    Settings.factory()

    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=message):
        Settings.factory()

    # Outside production they are what the test suite runs with.
    monkeypatch.setenv("ENVIRONMENT_TYPE", "development")
    Settings.factory()


@pytest.mark.parametrize(
    "name,new_name",
    [("AWS_KEY", "AWS_ACCESS_KEY_ID"), ("AWS_SECRET_KEY", "AWS_SECRET_ACCESS_KEY")],
)
def test_old_aws_variable_names_stop_the_start(monkeypatch, name, new_name):
    monkeypatch.delenv("AWS_KEY", raising=False)
    monkeypatch.delenv("AWS_SECRET_KEY", raising=False)
    Settings.factory()

    monkeypatch.setenv(name, "something")
    with pytest.raises(ValueError, match=new_name):
        Settings.factory()


def test_an_unknown_task_in_task_extra_body_stops_the_start(monkeypatch):
    monkeypatch.setenv("LLM_TASK_EXTRA_BODY", '{"rephrasing": {"x": 1}}')
    with pytest.raises(ValueError, match="LLM_TASK_EXTRA_BODY.*rephrasing"):
        Settings.factory()
    monkeypatch.setenv("LLM_TASK_EXTRA_BODY", '{"rephrase": {"x": 1}}')
    Settings.factory()


def test_unknown_llm_provider_stops_the_start(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "nope")
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        Settings.factory()
    monkeypatch.setenv("LLM_PROVIDER", "litellm-proxy")
    Settings.factory()


def test_a_dashboard_issuer_is_required(monkeypatch):
    monkeypatch.setenv("DASHBOARD_CLIENT_ID", "1")
    monkeypatch.setenv("DASHBOARD_URL", "https://dashboard.example.com")
    monkeypatch.delenv("DASHBOARD_ISSUER", raising=False)

    with pytest.raises(ValueError, match="DASHBOARD_ISSUER"):
        Settings.factory()

    monkeypatch.setenv("DASHBOARD_ISSUER", "https://dashboard.example.com")
    issuer = Settings.factory().sso_configs["dashboard"]["issuer"]
    assert issuer == "https://dashboard.example.com"


def test_several_dashboard_client_ids(monkeypatch):
    """The extension and the dashboard's write page are two clients of one
    dashboard; the API accepts the tokens of both."""
    monkeypatch.setenv("DASHBOARD_CLIENT_ID", "1, 2")
    monkeypatch.setenv("DASHBOARD_URL", "https://dashboard.example.com")
    monkeypatch.setenv("DASHBOARD_ISSUER", "https://dashboard.example.com")
    configs = Settings.factory().sso_configs
    assert configs["dashboard"]["client_id"] == "1"
    assert configs["dashboard:2"]["client_id"] == "2"
    assert configs["dashboard:2"]["issuer"] == configs["dashboard"]["issuer"]
    assert configs["dashboard:2"]["jwks_url"] == configs["dashboard"]["jwks_url"]


def test_one_dashboard_client_id_as_before(monkeypatch):
    monkeypatch.setenv("DASHBOARD_CLIENT_ID", "1")
    monkeypatch.setenv("DASHBOARD_URL", "https://dashboard.example.com")
    monkeypatch.setenv("DASHBOARD_ISSUER", "https://dashboard.example.com")
    configs = Settings.factory().sso_configs
    assert [name for name in configs if name.startswith("dashboard")] == ["dashboard"]


def test_a_list_without_any_client_id_stops_the_start(monkeypatch):
    """A typo such as "," would otherwise switch dashboard sign-in off silently."""
    monkeypatch.setenv("DASHBOARD_CLIENT_ID", " , ")
    monkeypatch.setenv("DASHBOARD_URL", "https://dashboard.example.com")
    monkeypatch.setenv("DASHBOARD_ISSUER", "https://dashboard.example.com")
    with pytest.raises(ValueError, match="DASHBOARD_CLIENT_ID"):
        Settings.factory()


def test_a_repeated_client_id_is_one_entry(monkeypatch):
    monkeypatch.setenv("DASHBOARD_CLIENT_ID", "1, 2, 1")
    monkeypatch.setenv("DASHBOARD_URL", "https://dashboard.example.com")
    monkeypatch.setenv("DASHBOARD_ISSUER", "https://dashboard.example.com")
    configs = Settings.factory().sso_configs
    assert [name for name in configs if name.startswith("dashboard")] == [
        "dashboard",
        "dashboard:2",
    ]


@pytest.mark.parametrize("value", ["prod", "Production", "live", ""])
def test_an_unknown_environment_type_stops_the_start(monkeypatch, value):
    """A typo must not silently switch production's safeguards off."""
    monkeypatch.setenv("ENVIRONMENT_TYPE", value)
    with pytest.raises(ValueError, match="ENVIRONMENT_TYPE"):
        Settings.factory()


@pytest.mark.parametrize("value", ["production", "development"])
def test_the_known_environment_types_start(monkeypatch, value):
    monkeypatch.setenv("ENVIRONMENT_TYPE", value)
    monkeypatch.setenv("TESTING", "false")
    monkeypatch.setenv("MANAGEMENT_AUTH_ENABLED", "true")
    assert Settings.factory().is_prod is (value == "production")


def test_office_sso_answers_any_tenant_by_default(monkeypatch):
    monkeypatch.delenv("OFFICE_SSO_TENANT_ID", raising=False)
    assert Settings.factory().sso_configs["office_sso"]["tenant_ids"] == []


def test_office_sso_tenant_ids_are_a_list(monkeypatch):
    monkeypatch.setenv(
        "OFFICE_SSO_TENANT_ID",
        "11111111-2222-3333-4444-555555555555, AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE",
    )
    assert Settings.factory().sso_configs["office_sso"]["tenant_ids"] == [
        "11111111-2222-3333-4444-555555555555",
        "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
    ]


@pytest.mark.parametrize("value", [" , ", "contoso.onmicrosoft.com"])
def test_an_office_sso_tenant_id_that_is_no_guid_stops_the_start(monkeypatch, value):
    """A typo would otherwise refuse every Office user, or, read as empty,
    silently let every tenant in."""
    monkeypatch.setenv("OFFICE_SSO_TENANT_ID", value)
    with pytest.raises(ValueError, match="OFFICE_SSO_TENANT_ID"):
        Settings.factory()
