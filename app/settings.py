from typing import Any, Literal, Optional
from functools import lru_cache
import os
import uuid
from urllib.parse import urlsplit, urlunsplit
from pydantic_settings import BaseSettings, SettingsConfigDict
from app.api_keys import valid_key
from app.models import LangType, LlmAccessType

# The /textarea page and the editor script it loads, see TEXTAREA_ENABLED.
TEXTAREA_PATHS = ("/textarea", "/textarea/witty-editor.js", "/textarea/page.js")
TEXTAREA_IMPRINT_PATH = "/textarea/imprint"

# What GET /settings and the start-up log show of the settings, for
# debugging a deployment. An allow-list, so a setting added later stays out
# until someone decides it is safe to show: no keys, passwords, tokens or
# DSNs, and no emails. URLs are shown without credentials (see public_url).
DEBUG_SETTINGS = (
    "environment_type",
    "environment",
    "is_prod",
    "testing",
    "logging_enabled",
    "logging_config_level",
    "languagetool_api",
    "languagetool_verify_ssl",
    "languagetool_compat_root",
    "api_docs_auth_enabled",
    "management_auth_enabled",
    "sentry_traces_sample_rate",
    "sentry_sample_rate",
    "sentry_profiles_sample_rate",
    "text_max_length",
    "guardrail_messages_max_count",
    "guardrail_texts_max_count",
    "guardrail_check_max_length",
    "guardrail_request_max_length",
    "request_max_bytes",
    "aadb2c_tenant_id",
    "aadb2c_client_id",
    "aadb2c_policy",
    "aadb2c_domain",
    "aadb2c_expected_scope",
    "office_sso_client_id",
    "office_sso_expected_scope",
    "office_sso_tenant_id",
    "dashboard_client_id",
    "dashboard_url",
    "dashboard_jwks_url",
    "dashboard_issuer",
    "dashboard_expected_scope",
    "redis_host",
    "redis_port",
    "redis_verify_ssl",
    "default_user_config_enabled",
    "default_user_store_context",
    "default_user_llm_alternatives",
    "default_user_confirm_before_checking",
    "client_config_enabled",
    "require_auth",
    "require_api_key",
    "public_paths",
    "textarea_enabled",
    "root_redirect",
    "slack_enabled",
    "alternatives_max_count",
    "context_checker_local",
    "models",
    "memory_zones",
    "lemmatizer",
    "git_revision",
    "minimum_versions",
    "import_from_dump",
    "log_missing_declension",
    "sentence_fit_check",
    "unfixed_alternatives_as_inspiration",
    "log_metrics",
    "aws_region_name",
    "llm_model",
    "llm_api_base",
    "llm_timeout",
    "llm_max_concurrency",
    "llm_max_requests_per_minute",
    "llm_access",
    "llm_rephrase_mode",
)


def public_url(url: Any) -> Any:
    """A URL as it can be shown: without the user and password some carry
    (redis://user:pass@host), nor a query or fragment, where a key might be."""
    if not isinstance(url, str) or not url:
        return url
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        port = parts.port
    except ValueError:
        return "(not a URL)"
    if ":" in host:
        host = f"[{host}]"
    netloc = f"{host}:{port}" if port else host

    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


class Settings(BaseSettings):
    """Load environment variables into Python objects using Pydantic."""

    logging_enabled: bool = False
    logging_config_filename: str = "./logs/error.log"
    logging_config_level: str = "ERROR"
    # "production" turns off what only development wants (see is_prod). The
    # default, so an image started without configuration serves no
    # development routes; local work sets ENVIRONMENT_TYPE=development.
    environment_type: str = "production"
    # The environment's name, as Sentry reports it.
    environment: str = "local"
    # Empty: no LanguageTool, so no text goes to a third party unless a
    # deployment names one.
    languagetool_api: Optional[str] = ""
    languagetool_verify_ssl: bool = True
    languagetool_username: Optional[str] = ""
    languagetool_api_key: Optional[str] = ""
    # Serve the LanguageTool-compatible API additionally at the exact paths a
    # real LanguageTool server has (/v2/check, /v2/languages, ...). Needed for
    # clients that build the URL themselves and cannot be given a path, such
    # as the desktop app pointed at localhost. The /lt/v2/... variant is
    # always on; this only adds the root mount.
    languagetool_compat_root: bool = False
    api_docs_username: Optional[str] = ""
    api_docs_password: Optional[str] = ""
    # Guards /docs and the development helpers: /save_openapi_json, /lemmatize,
    # /tokenize, /parse-word-types and /debug/*. Separate from the switch below
    # because reading the schema and minting a credential are not the same
    # risk. (/openapi.json is served unguarded either way.)
    api_docs_auth_enabled: bool = False
    # Guards the endpoints that create or read credentials and configuration, or
    # act on a named user's behalf: /api_key, /user/configs,
    # /organization/configs, /settings and /languagetool_api.
    # Defaults to on so an unconfigured deployment is closed rather than open.
    management_auth_enabled: bool = True
    testing: bool = False
    sentry_dsn: Optional[str] = ""
    sentry_traces_sample_rate: float = 0.0
    sentry_sample_rate: float = 0.0
    sentry_profiles_sample_rate: float = 0.0
    text_max_length: int = 1000
    # What one guardrail request may ask of the server (docs/guardrails.md,
    # Request limits); more is refused with a 422. Messages are passed back,
    # not checked, so their count and size only bound what a request makes
    # the server hold and return. The LiteLLM adapter checks each of its texts
    # up to GUARDRAIL_MAX_LENGTH, twice where it carries a Witty note.
    guardrail_messages_max_count: int = 1000
    guardrail_texts_max_count: int = 20
    guardrail_check_max_length: int = 40000
    guardrail_request_max_length: int = 1000000
    # The largest request body accepted, in bytes; larger is refused with a
    # 413 before it is parsed. 8 MiB fits the largest guardrail request:
    # GUARDRAIL_REQUEST_MAX_LENGTH characters take up to 4 bytes each in
    # UTF-8, or 6 where JSON escapes them as \uXXXX, plus the JSON around
    # them. Raise it with GUARDRAIL_REQUEST_MAX_LENGTH.
    request_max_bytes: int = 8 * 1024 * 1024
    is_prod: bool = False
    terms_of_service: str = ""
    contact: str = ""

    aadb2c_tenant_id: Optional[str] = ""
    aadb2c_client_id: Optional[str] = ""
    aadb2c_policy: Optional[str] = ""
    aadb2c_domain: Optional[str] = ""
    aadb2c_expected_scope: Optional[str] = ""

    office_sso_client_id: Optional[str] = ""
    office_sso_expected_scope: Optional[str] = ""
    # The Entra tenants whose Office tokens are accepted, comma-separated.
    # Empty: any tenant (the email domain still has to be verified).
    office_sso_tenant_id: Optional[str] = ""

    # Dashboard-issued access tokens (Laravel Passport). Unlike the Microsoft
    # issuers these carry neither a `tid` nor a B2C policy, so they are verified
    # against a plain JWKS document looked up by the token header's `kid`.
    dashboard_client_id: Optional[str] = ""
    dashboard_url: Optional[str] = ""
    dashboard_jwks_url: Optional[str] = ""
    dashboard_issuer: Optional[str] = ""
    dashboard_expected_scope: Optional[str] = ""

    sso_configs: dict[str, dict[str, Optional[str]]] = {}

    redis_host: Optional[str] = ""
    redis_port: Optional[str] = ""
    redis_username: Optional[str] = ""
    redis_password: Optional[str] = ""
    # Connect over TLS and check the server's certificate (against
    # redis_ssl_ca_certs if set, else the system's CAs). False: plain TCP.
    redis_verify_ssl: bool = True
    redis_ssl_ca_certs: Optional[str] = ""
    api_key_hmac_key: Optional[str] = ""
    testing_rules: Optional[str] = ""
    testing_organization_rules: Optional[str] = ""

    # Dashboard-less deployments: users authenticate with an API key and there
    # is no SyncUserToNlpApi job to populate their config in Redis. When this is
    # enabled, such a user falls back to the defaults below instead of being
    # rejected with a 403.
    default_user_config_enabled: bool = False
    default_user_store_context: bool = True
    default_user_llm_alternatives: bool = False
    # Whether such a user's clients ask before sending a field's text (the
    # `confirm_before_checking` config), as a suggestion the user may change.
    default_user_confirm_before_checking: bool = False

    # An API key this deployment always has, mapped to DEFAULT_USER_EMAIL, so a
    # server run for one person has a key without a dashboard to mint one or a
    # Redis to keep it in. Written on every start, so it survives restarts even
    # on the in-memory fallback.
    #
    # Only for a deployment whose users you are. Anyone holding this key is that
    # user, and it is as strong as whatever is written in the environment, so
    # mint per-user keys with bin/api_key.py where there is more than one of
    # you.
    default_api_key: Optional[str] = ""
    default_user_email: Optional[str] = ""

    # Let a request decide `store_context` and `llm_alternatives` for itself. A
    # `force` rule in a synced user or organisation config still wins, and
    # `llm_access` below overrules both, so this only hands control to the
    # client where nothing else has an opinion. Off by default: with a
    # dashboard, those two are the dashboard's call.
    client_config_enabled: bool = False

    # Whether a request has to resolve to a user before any text is checked.
    # With it off the API answers anyone who can reach it, which is a deliberate
    # choice for a private deployment and a bad one for a public host.
    #
    # Note what this does *not* do: an unauthenticated request still gets a 200
    # with an empty result set, so that a signed-out client keeps working
    # instead of erroring. Use require_api_key below to refuse it outright.
    require_auth: bool = True

    # Refuse anything that does not resolve to a user, rather than answering it
    # emptily. Off by default so existing deployments keep the lenient
    # behaviour; on, every route outside public_paths answers 401 without a
    # credential.
    #
    # "API key" is the name because that is what a deployment without the
    # dashboard uses (the `x-key` header, minted from DEFAULT_API_KEY), but
    # anything fetch_user accepts satisfies it - an SSO bearer token does too,
    # so browser extension and Word plugin clients keep working. An endpoint
    # that asks for a username and password (management, docs) needs no key
    # on top while that password is asked for.
    require_api_key: bool = False

    # The routes that stay reachable without a credential when require_api_key
    # is on. Kept as a setting rather than a constant so a deployment can open
    # up a route it needs - /slack/commands, say, which authenticates itself by
    # signature and would otherwise be unreachable for Slack. The category list
    # and the config options are the same for everyone and let an options page
    # render before a key has been entered; so is the feature list without a
    # key (with one, it checks the key itself).
    public_paths: list[str] = [
        "/health",
        "/v2.0/categories",
        "/v2.0/config-options",
        "/v2.0/features",
    ]

    # The /textarea page: Witty's editor and a prompt, for checking and
    # rewriting text by hand with an API key. Off by default, so a deployment
    # serves no page it did not ask for. When on, the page and its script are
    # public without listing them in PUBLIC_PATHS: they are static and ask for
    # a key themselves, and every check they make is gated as usual.
    textarea_enabled: bool = False
    # Where the page sends people who need a key: a mailto link under "Getting
    # an API key". Empty leaves the section out.
    textarea_contact: str = "api@witty.works"
    # A link to the deployment's legal information (imprint, "Impressum") in
    # the page footer. Empty leaves it out; only http(s) addresses are linked.
    textarea_imprint_url: str = ""
    # Or the imprint itself, as a Markdown file this server renders at
    # /textarea/imprint, for a deployment with no page of its own to link to.
    # One or the other: both set, or a file that cannot be read, stops the
    # start. Read once, so a change needs a restart.
    textarea_imprint_file: str = ""

    # Where "/" sends a visitor, e.g. "/textarea" or "/docs". Empty keeps the
    # default: the docs outside production, a line of text in it. A path on
    # this host only, so it cannot be made an open redirect. When set, "/" is
    # open behind require_api_key, since it reveals only where it points; the
    # target is gated as usual.
    root_redirect: str = ""

    def open_paths(self) -> list[str]:
        """The paths the require_api_key gate lets through without a key."""
        paths = list(self.public_paths)
        if self.textarea_enabled:
            paths.extend(TEXTAREA_PATHS)
            if self.textarea_imprint_file:
                paths.append(TEXTAREA_IMPRINT_PATH)
        if self.root_redirect:
            paths.append("/")

        return paths

    # Config this deployment starts from, as JSON, for the fields a request does
    # not set itself. Without a dashboard there is nowhere else to say it, and a
    # LanguageTool client cannot say it at all: the protocol carries a language
    # and a category list and nothing further, so options like the German gender
    # ending are otherwise stuck on their built-in default.
    # Example: DEFAULT_CONFIG='{"german_gender_ending": "de-e"}'
    default_config: Optional[str] = ""

    slack_enabled: bool = False
    slack_signing_secret: Optional[str] = ""
    slack_bot_token: Optional[str] = ""
    slack_organization_id: Optional[str] = ""
    alternatives_max_count: int = 5

    # Context Checker Configuration
    context_checker_local: bool = False

    # Remote API configuration per language (used when local models unavailable)
    # Format: {"en": {"url": "...", "api_key": "..."}, "de": {...}, "fr": {...}}
    context_checker: dict[str, dict[str, str]] = {}

    models: list = [
        "en_core_web_lg",
        "de_core_news_lg",
        "fr_core_news_lg",
    ]
    # Evict request-transient Vocab/StringStore entries after each request
    # (spaCy memory zones). Kill switch for production rollout; costs
    # per-language serialization of the spaCy span of a request.
    memory_zones: bool = True
    # Which base lemmatizer to run before the lookup overrides: "lookup"
    # replaces the model's lemmatizer with the rule/lookup one from
    # spacy-lookups-data (deterministic, silently wrong on unknown compounds),
    # "trained" keeps the lemmatizer the model ships (generalizes to unseen
    # words, but needs the overrides to guard inclusive spellings).
    # See docs/spacy-review.md, Phase 1.
    lemmatizer: str = "lookup"
    # Git revision of the code this process serves, baked into the image at
    # build time (Dockerfile ARG GIT_REVISION). Exposed via /version so
    # clients can stamp evaluation state with the exact code it was computed
    # against; empty when running outside a built image.
    git_revision: Optional[str] = ""
    minimum_version_web_ext: Optional[str] = ""
    minimum_version_word_plugin: Optional[str] = ""
    minimum_version_witty_editor: Optional[str] = ""
    minimum_versions: dict[str, str] = {}
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    import_from_dump: bool = True
    log_missing_declension: bool = True
    # Mark alternatives that only a rewrite of the sentence makes fit
    # (app/sentence_fit.py); off to compare latency or to roll back.
    sentence_fit_check: bool = True
    # Without LLM alternatives, show an alternative that only a rewrite of the
    # sentence makes fit as an inspiration (💡) rather than as a suggestion
    # that would leave the sentence wrong.
    unfixed_alternatives_as_inspiration: bool = False
    log_metrics: Optional[bool] = False
    # Bedrock's region. Its credentials are not settings of ours: LiteLLM
    # finds them the standard AWS way (AWS_ACCESS_KEY_ID and
    # AWS_SECRET_ACCESS_KEY, a profile or an instance role).
    aws_region_name: Optional[str] = ""
    # The names these credentials used to have. Read only to refuse a start
    # that still sets them, from the environment or .env, rather than call
    # Bedrock without its keys (validate_aws_names).
    aws_key: Optional[str] = ""
    aws_secret_key: Optional[str] = ""

    # Which model to talk to, as a LiteLLM identifier — the provider is the
    # prefix: `bedrock/…`, `anthropic/…`, `openai/…`, `openrouter/…`. No
    # default: there is no model every deployment can reach, and guessing one
    # would turn a missing setting into a runtime error against someone else's
    # endpoint. Unset simply means this deployment has no LLM.
    llm_model: Optional[str] = ""
    llm_api_key: Optional[str] = ""
    # Only for a provider that is not at its vendor's own address: a self-hosted
    # vLLM or Ollama, a gateway, an Azure deployment.
    llm_api_base: Optional[str] = ""
    # What one LLM call may generate. Reasoning models spend most of it on
    # thinking before they answer (a few hundred to over 3,000 tokens for one
    # rephrasing), and an answer cut off by this limit is refused rather than
    # used.
    llm_max_tokens: int = 2000
    # Provider-specific fields sent in the body of every LLM call, as a JSON
    # object: what LiteLLM has no parameter of its own for. The use it was
    # added for is switching off a Qwen3 model's thinking on a server that
    # passes chat-template arguments on,
    # `{"chat_template_kwargs": {"enable_thinking": false}}`, which
    # makes rephrasings faster without making them worse (docs/llm-models.md).
    # Empty: nothing extra is sent.
    llm_extra_body: dict[str, Any] = {}
    # Which adapter handles what differs between providers (app/llm_provider.py):
    # openai-compatible (the default, today's behaviour), litellm-proxy,
    # openai. Chosen by name, never guessed from the model id.
    llm_provider: str = "openai-compatible"
    # Extra body fields per task (rephrase, write), merged over
    # llm_extra_body: {"rephrase": {"chat_template_kwargs": {...}}}.
    llm_task_extra_body: dict[str, dict[str, Any]] = {}
    # litellm-proxy only: the response header naming the model that answered.
    llm_served_model_header: str = "x-litellm-model-name"
    # The model the deployment expects to answer. Empty: the served model is
    # recorded but not compared. An unknown served model counts as a mismatch.
    llm_expected_model: str = ""
    # On a mismatch: warn (log, count, keep the answer) or refuse (503).
    llm_model_mismatch: Literal["warn", "refuse"] = "warn"
    # Seconds before an LLM call is given up and answered with a 503.
    llm_timeout: float = 60.0
    # LLM calls one worker process runs at once; the rest wait up to
    # llm_timeout for a slot. Providers limit concurrent requests per account
    # (2 for the BFH inference server), so this times WORKERS should stay
    # within that. 0 for no limit.
    llm_max_concurrency: int = 2
    # LLM calls the whole deployment makes per minute, counted in Redis so
    # every worker shares the one budget. Providers limit requests per key
    # (60 a minute for the BFH inference server), and an account that keeps
    # exceeding it risks being blocked; past this the API answers 503 with
    # Retry-After until the next minute instead of calling. 0 for no limit.
    llm_max_requests_per_minute: int = 0
    # What a user is told when the provider refuses a text (a guardrail or
    # content filter of the provider, answered with a 422). Empty: the
    # provider's own reason, if it gives one. Which texts are refused depends
    # on the provider, so the wording is the deployment's.
    llm_refused_message: str = ""

    # Who the deployment is willing to spend LLM tokens on. `users` — the
    # default — means anyone the request resolves to a user for.
    # `llm_allowed_users` narrows that to named emails; an API key counts as
    # the email it maps to, so one list covers both kinds of credential.
    # Leave it empty to allow every user.
    llm_access: LlmAccessType = LlmAccessType.USERS
    llm_allowed_users: list[str] = []
    # When clients ask /v1.0/rephrase, published as `llm.mode` in
    # /v2.0/features. An alternative that fits or carries an edit
    # (`sentence_fit`) never needs it. `on_demand`: when the popover opens
    # only if none of its alternatives fits, else when the user hovers or
    # picks one that needs a rewrite. `on_open`: when the popover opens, for
    # every alternative that does not fit. `never`: not at all.
    llm_rephrase_mode: Literal["on_demand", "on_open", "never"] = "on_demand"

    def debug_view(self) -> dict[str, Any]:
        """The settings that are safe to show, see DEBUG_SETTINGS."""
        view = {name: getattr(self, name) for name in DEBUG_SETTINGS}
        for name in view:
            if name.endswith("_url") or name.endswith("_api") or name.endswith("_base"):
                view[name] = public_url(view[name])
        # Which languages have a remote context checker, not its address or key.
        view["context_checker"] = sorted(self.context_checker)

        return view

    def jwks_url(self) -> str:
        """Resolve the dashboard's JWKS document, RFC 8615 path by default."""
        if self.dashboard_jwks_url:
            return self.dashboard_jwks_url

        if not self.dashboard_url:
            raise ValueError(
                "DASHBOARD_CLIENT_ID is set but neither DASHBOARD_URL nor "
                "DASHBOARD_JWKS_URL is, so dashboard tokens cannot be verified"
            )

        return self.dashboard_url.rstrip("/") + "/.well-known/jwks.json"

    @staticmethod
    def factory():
        """Construct a fully initialized Settings instance.

        Populates derived fields (is_prod, sso_configs, minimum_versions)
        based on environment variables.
        """
        settings = Settings()
        # Exactly one of two values: a typo such as "prod" would otherwise
        # read as development and switch every production safeguard off.
        if settings.environment_type not in ("production", "development"):
            raise ValueError(
                f"ENVIRONMENT_TYPE is {settings.environment_type!r}; it must be"
                " production or development"
            )
        settings.is_prod = settings.environment_type == "production"
        validate_production(settings)
        validate_aws_names(settings)
        validate_llm_provider(settings)
        validate_slack(settings)
        validate_pages(settings)
        validate_default_api_key(settings)

        settings.sso_configs = {
            "aadb2c": {
                "tenant_id": settings.aadb2c_tenant_id,
                "client_id": settings.aadb2c_client_id,
                "policy": settings.aadb2c_policy,
                "domain": settings.aadb2c_domain,
                "expected_scope": settings.aadb2c_expected_scope,
            },
            "office_sso": {
                "client_id": settings.office_sso_client_id,
                "expected_scope": settings.office_sso_expected_scope,
                "tenant_ids": office_sso_tenant_ids(settings),
            },
        }

        if settings.dashboard_client_id:
            if not settings.dashboard_issuer:
                raise ValueError(
                    "DASHBOARD_CLIENT_ID is set but DASHBOARD_ISSUER is not: set"
                    " it to the `iss` the dashboard's tokens carry (its"
                    " OAuthIssuer), which every dashboard token is checked for"
                )
            # Several clients of the one dashboard (the browser extension,
            # the dashboard's own write page), comma-separated: one entry per
            # client, the first under the name it always had.
            # In order, each once: a repeated id would only add a duplicate.
            client_ids = list(
                dict.fromkeys(
                    client_id.strip()
                    for client_id in settings.dashboard_client_id.split(",")
                    if client_id.strip()
                )
            )
            if not client_ids:
                raise ValueError(
                    "DASHBOARD_CLIENT_ID is set but names no client id: list"
                    " one or more, comma-separated, or leave it empty for no"
                    " dashboard sign-in"
                )
            for index, client_id in enumerate(client_ids):
                name = "dashboard" if index == 0 else f"dashboard:{client_id}"
                settings.sso_configs[name] = {
                    "client_id": client_id,
                    "jwks_url": settings.jwks_url(),
                    # Always checked: a token without the claim, or with
                    # another issuer's, is refused.
                    "issuer": settings.dashboard_issuer,
                    "expected_scope": settings.dashboard_expected_scope or None,
                }

        if settings.minimum_version_web_ext:
            settings.minimum_versions["web-ext"] = settings.minimum_version_web_ext

        if settings.minimum_version_word_plugin:
            settings.minimum_versions["word-plugin"] = (
                settings.minimum_version_word_plugin
            )

        if settings.minimum_version_witty_editor:
            settings.minimum_versions["witty-editor"] = (
                settings.minimum_version_witty_editor
            )

        return settings


def office_sso_tenant_ids(settings: Settings) -> list[str]:
    """OFFICE_SSO_TENANT_ID as lower-case GUIDs, the form a token's `tid`
    takes. A value that is set but names no valid GUID stops the start: read
    as empty it would let every tenant in, and a tenant's domain name never
    matches a `tid`, so every Office user would be refused."""
    value = settings.office_sso_tenant_id or ""
    if not value:
        return []
    tenant_ids = []
    for tenant_id in (part.strip() for part in value.split(",")):
        if not tenant_id:
            continue
        try:
            tenant_ids.append(str(uuid.UUID(tenant_id)))
        except ValueError:
            raise ValueError(
                f"OFFICE_SSO_TENANT_ID: {tenant_id!r} is not a tenant id; list"
                " the directory (tenant) ids, GUIDs, comma-separated"
            ) from None
    if not tenant_ids:
        raise ValueError(
            "OFFICE_SSO_TENANT_ID is set but names no tenant id: list one or"
            " more, comma-separated, or leave it empty to accept any tenant"
        )
    return list(dict.fromkeys(tenant_ids))


def validate_production(settings: Settings) -> None:
    """Stop a production start on the switches that are for tests and local
    work only: TESTING lets any request name its user in X-Testing-Auth, and
    MANAGEMENT_AUTH_ENABLED=false opens the endpoints that mint keys and
    read and write every user's config."""
    if not settings.is_prod:
        return
    if settings.testing:
        raise ValueError(
            "TESTING is on in production, which lets any request act as any"
            " user (X-Testing-Auth). Turn it off, or set"
            " ENVIRONMENT_TYPE=development where that is wanted."
        )
    if not settings.management_auth_enabled:
        raise ValueError(
            "MANAGEMENT_AUTH_ENABLED is off in production, which opens /api_key"
            " and the user and organisation configs to anyone. Turn it on, or"
            " set ENVIRONMENT_TYPE=development where that is wanted."
        )


def validate_aws_names(settings: Settings) -> None:
    """Stop the start on the old names of the Bedrock credentials, which are
    no longer passed on: Bedrock would be called without its keys."""
    if settings.aws_key or settings.aws_secret_key:
        raise ValueError(
            "AWS_KEY and AWS_SECRET_KEY are no longer read; set AWS_ACCESS_KEY_ID"
            " and AWS_SECRET_ACCESS_KEY instead, or use an AWS profile or"
            " instance role"
        )


def validate_llm_provider(settings: Settings) -> None:
    """Stop the start on an LLM_PROVIDER no adapter has, naming the known
    ones, rather than fail every LLM call later."""
    from app.llm_provider import LLM_TASKS, PROVIDERS

    if settings.llm_provider not in PROVIDERS:
        raise ValueError(
            f"LLM_PROVIDER {settings.llm_provider!r} is not one of: "
            + ", ".join(PROVIDERS)
        )
    # A misspelt task would otherwise be ignored without a word.
    unknown = set(settings.llm_task_extra_body) - set(LLM_TASKS)
    if unknown:
        raise ValueError(
            f"LLM_TASK_EXTRA_BODY names {', '.join(sorted(unknown))}, which is"
            f" not a task; the tasks are: {', '.join(LLM_TASKS)}"
        )


def validate_slack(settings: Settings) -> None:
    """Stop the start on Slack switched on without its credentials, rather
    than serving /slack/commands with nothing to check a signature against."""
    if settings.slack_enabled and not (
        settings.slack_bot_token and settings.slack_signing_secret
    ):
        raise ValueError(
            "SLACK_ENABLED is on but SLACK_BOT_TOKEN or SLACK_SIGNING_SECRET is"
            " not set"
        )


def validate_pages(settings: Settings) -> None:
    """Stop the start on a ROOT_REDIRECT or imprint that cannot work, rather
    than serving a page that sends visitors elsewhere or lacks its imprint."""
    # "//host" and "/\host" are read by browsers as another host, and they
    # drop tabs and newlines first, so "/\t/host" is one too.
    redirect = settings.root_redirect
    if redirect and (
        not redirect.startswith("/")
        or redirect.startswith("//")
        or "\\" in redirect
        or any(c.isspace() or not c.isprintable() for c in redirect)
    ):
        raise ValueError(
            f"ROOT_REDIRECT must be a path on this host such as /textarea, got {redirect!r}"
        )

    # A broken imprint is a legal problem, not a cosmetic one, so it stops
    # the start rather than leaving the footer without it.
    if not settings.textarea_imprint_file:
        return
    if settings.textarea_imprint_url:
        raise ValueError(
            "TEXTAREA_IMPRINT_URL and TEXTAREA_IMPRINT_FILE are both set; use one"
        )
    if not os.access(settings.textarea_imprint_file, os.R_OK):
        raise ValueError(
            f"TEXTAREA_IMPRINT_FILE {settings.textarea_imprint_file!r} cannot be read"
        )


def validate_default_api_key(settings: Settings) -> None:
    """Stop the start on a DEFAULT_API_KEY that POST /api_key would refuse,
    such as the placeholder in .env.example, rather than writing a guessable
    key to Redis on every start. The message does not quote the key."""
    if not settings.default_api_key:
        return
    try:
        valid_key(settings.default_api_key)
    except ValueError as error:
        raise ValueError(
            f"DEFAULT_API_KEY is not a usable key: {error}. Mint one with"
            " `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`"
            " or leave it empty."
        ) from None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.factory()


def reset_settings_cache() -> None:
    """Clear the cached settings instance (primarily for tests)."""
    try:
        get_settings.cache_clear()  # type: ignore[attr-defined]
    except Exception:
        pass
