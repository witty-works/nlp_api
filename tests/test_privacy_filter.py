"""The privacy filter's email and URL patterns backtrack: on one long run
without spaces they take time quadratic in its length (#916). Nothing that
reaches the filter today is long, but a caller passing whole texts must not
be able to stall a worker."""

import time

import pytest

from app.privacy_filter import PrivacyFilter


@pytest.fixture(scope="module")
def privacy_filter():
    return PrivacyFilter()


def test_emails_urls_and_numbers_are_replaced(privacy_filter):
    text = (
        "Phone number is 212-555-5555 http://127.0.0.1:8000/ jones@example.org"
        " my username is jones21."
    )
    assert privacy_filter.clean(text) == (
        "Phone number is <NUMBER>-<NUMBER>-<NUMBER> <URL> <EMAIL>"
        " my username is jones<NUMBER>."
    )


def test_the_spacing_between_words_is_kept(privacy_filter):
    assert privacy_filter.clean("Ruf  an:\n\twww.example.org") == "Ruf  an:\n\t<URL>"


@pytest.mark.parametrize(
    "text",
    [
        "a" * 40000,
        "a." * 20000,
        "a-" * 20000,
        "1." * 20000,
        "a@" + "a." * 20000,
        ("a." * 128 + " ") * 155,
    ],
    ids=[
        "letters",
        "dots",
        "dashes",
        "digits and dots",
        "email with dots",
        "many runs at the limit",
    ],
)
def test_a_long_run_without_spaces_is_cleaned_quickly(privacy_filter, text):
    # Took 5 to 63 seconds each before; the bound leaves room for a slow
    # runner.
    started = time.perf_counter()
    privacy_filter.clean(text)
    assert time.perf_counter() - started < 2


def test_a_run_too_long_to_check_is_removed_whole(privacy_filter):
    """Not kept unchecked: it may hold an address."""
    run = "x" * 300
    assert privacy_filter.clean(f"Text {run} end") == "Text <REMOVED> end"


def test_a_long_url_within_the_limit_is_still_a_url(privacy_filter):
    url = "https://example.org/path?" + "q=1&" * 50
    assert privacy_filter.clean(f"See {url} now") == "See <URL> now"
