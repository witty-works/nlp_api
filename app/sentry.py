import sentry_sdk
from sentry_sdk.integrations.aiohttp import AioHttpIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration
from sentry_sdk.integrations.fastapi import FastApiIntegration

from app.privacy_filter import get_privacy_filter
from app.privacy_filter import PrivacyFilter

# What the SDK collects by itself, for events and spans. By default
# sentry-sdk 3 collects HTTP bodies, query strings, cookies, local variables,
# Redis commands and the prompts and replies of LLM calls; the user's text or
# credentials can be in each of them. Headers named like `x-key`, `auth` or
# `session` are always sent as "[Filtered]".
SENTRY_DATA_COLLECTION = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "denylist", "terms": ["x-key", "x_key"]}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "graphql": {"document": False, "variables": False},
    "gen_ai": {"inputs": False, "outputs": False},
    "mcp": {"inputs": False, "outputs": False},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}


def _clean_request(event: dict, privacy_filter: PrivacyFilter) -> None:
    """No credential and no text in an event's request: the key header goes,
    the query string goes (the management routes take keys there), and the
    body goes whole. Filtering it was not enough: the privacy filter catches
    emails and numbers, not what people write about themselves, and every
    route but the management ones carries the user's text."""
    request = event.get("request")
    if not isinstance(request, dict):
        return
    headers = request.get("headers")
    if isinstance(headers, dict):
        for name in [n for n in headers if n.lower() in ("x-key", "x_key")]:
            del headers[name]
    request.pop("query_string", None)
    request.pop("data", None)


def _clean_messages(event: dict, privacy_filter: PrivacyFilter) -> None:
    """Log messages through the privacy filter: the event's own, which an
    ERROR log line becomes, and the breadcrumbs of the lines before it. The
    code does not log request text; this is for a line that does anyway."""
    if isinstance(event.get("message"), str):
        event["message"] = privacy_filter.clean(event["message"])
    logentry = event.get("logentry")
    if isinstance(logentry, dict):
        for key in ("message", "formatted", "params"):
            if key in logentry:
                logentry[key] = privacy_filter.clean_var(logentry[key])
    breadcrumbs = event.get("breadcrumbs")
    values = breadcrumbs.get("values") if isinstance(breadcrumbs, dict) else breadcrumbs
    for breadcrumb in values if isinstance(values, list) else []:
        if isinstance(breadcrumb, dict) and isinstance(breadcrumb.get("message"), str):
            breadcrumb["message"] = privacy_filter.clean(breadcrumb["message"])


def sentry_clean_sensitive_frame(
    frame: dict, privacy_filter: PrivacyFilter
) -> dict:  # pragma: no cover
    """Clean sensitive data from a Sentry stack frame.

    Args:
        frame: Stack frame dictionary from Sentry event
        privacy_filter: PrivacyFilter instance for cleaning data

    Returns:
        Cleaned frame dictionary
    """
    # Local variables hold the text being checked under many names (sentence,
    # suggestion, alternatives, *_form); none of them goes. Sentry is also
    # initialised without them; this is for an event that has them anyway.
    frame.pop("vars", None)
    return frame


def sentry_clean_event_data(event: dict, hint: dict) -> dict:  # pragma: no cover
    """Clean sensitive data from Sentry events before sending.

    Args:
        event: Sentry event dictionary
        hint: Additional context hints from Sentry

    Returns:
        Cleaned event dictionary
    """
    privacy_filter = get_privacy_filter()

    # Clean exception frames, and the messages, which may quote input
    for exception in event.get("exception", {}).get("values", []):
        if isinstance(exception.get("value"), str):
            exception["value"] = privacy_filter.clean(exception["value"])
        for frame in exception.get("stacktrace", {}).get("frames", []):
            sentry_clean_sensitive_frame(frame, privacy_filter)

    # Clean thread frames
    for thread in event.get("threads", {}).get("values", []):
        for frame in thread.get("stacktrace", {}).get("frames", []):
            sentry_clean_sensitive_frame(frame, privacy_filter)

    _clean_request(event, privacy_filter)
    _clean_messages(event, privacy_filter)

    return event


def sentry_traces_sampler(rate: float):
    """The sampler that traces `/check` requests at ``rate`` and nothing else,
    not even a request that continues a caller's sampled trace."""

    def sampler(sampling_context: dict) -> float:
        scope = sampling_context.get("asgi_scope") or {}
        path = scope.get("path") if isinstance(scope, dict) else None
        if isinstance(path, str) and path.endswith("/check"):
            return rate
        return 0

    return sampler


def sentry_options(version: str, settings) -> dict:
    """The options `sentry_sdk.init` is called with."""
    return {
        "dsn": settings.sentry_dsn,
        "sample_rate": settings.sentry_sample_rate,
        "traces_sampler": sentry_traces_sampler(settings.sentry_traces_sample_rate),
        # Profiles are taken while a sampled /check request is traced.
        "profile_session_sample_rate": settings.sentry_profiles_sample_rate,
        "profile_lifecycle": "trace",
        "integrations": [
            AioHttpIntegration(),
            StarletteIntegration(),
            FastApiIntegration(),
        ],
        "release": version,
        "environment": settings.environment,
        "before_send": sentry_clean_event_data,
        "data_collection": SENTRY_DATA_COLLECTION,
        "max_request_body_size": "never",
    }


def set_up_sentry_sdk(version: str, settings):
    """Initialize Sentry SDK with privacy filters and integrations.

    Args:
        version: Application version string for release tracking
        settings: Settings instance with Sentry configuration

    Returns:
        Initialized sentry_sdk module, or None if Sentry is disabled
    """
    if not settings.sentry_dsn or settings.testing:
        return None

    sentry_sdk.init(**sentry_options(version, settings))

    return sentry_sdk
