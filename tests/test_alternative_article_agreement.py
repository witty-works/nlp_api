"""An alternative that takes over the article of the word it replaces has to
agree with it: an adjective in it is declined for that article, and a pronoun
takes no article at all (#1335)."""

import pytest
from fastapi.testclient import TestClient

from app.adjectives import (
    decline_german_adjective,
    german_adjective_ending,
    german_adjective_stem,
)
from app.main import app
from tests.test_api import set_redis  # noqa: F401  (fixture)


def alternatives_for(text: str, word: str) -> list[str]:
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={"text": text},
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
    assert response.status_code == 200
    for result in response.json()["results"]:
        if word in text[result["start"] : result["end"]]:
            return [alternative["text"] for alternative in result["alternatives"]]
    raise AssertionError(f"{word!r} not flagged in {text!r}")


@pytest.mark.parametrize(
    "text, expected, wrong",
    [
        ("Der Herr des Hauses entscheidet.", "Der höfliche Mensch", "Der höflicher"),
        (
            "Wir suchen einen Herrn, der das Projekt leitet.",
            "einen höflichen Menschen",
            "einen höflicher",
        ),
        ("Wir danken dem Herrn.", "dem höflichen Menschen", "dem höflicher"),
        # After "ein" the adjective keeps the ending it is stored with.
        ("Ein Herr kam vorbei.", "Ein höflicher Mensch", "Ein höfliche "),
    ],
)
def test_an_adjective_is_declined_for_the_article(
    set_redis, text, expected, wrong
):  # noqa: F811
    alternatives = alternatives_for(text, "Herr")
    assert expected in alternatives
    assert not any(alternative.startswith(wrong) for alternative in alternatives)


@pytest.mark.parametrize(
    "text, article",
    [
        ("Der Herr des Hauses entscheidet.", "Der"),
        ("Wir suchen einen Herrn, der das Projekt leitet.", "einen"),
    ],
)
def test_a_pronoun_takes_no_article(set_redis, text, article):  # noqa: F811
    alternatives = alternatives_for(text, "Herr")
    assert f"{article} alle" not in alternatives


def test_a_noun_the_tagger_maps_to_a_pronoun_keeps_its_article(
    set_redis,
):  # noqa: F811
    # The model tags a lone "Studi" as a proper noun (NE), but maps it to
    # the universal part of speech PRON.
    alternatives = alternatives_for("Der Professor kennt einen Studenten.", "Studenten")
    assert "Studi" not in alternatives
    assert any(alternative.endswith(" Studi") for alternative in alternatives)


@pytest.mark.parametrize(
    "article, case, gender, plural, ending",
    [
        ("der", "nominativ", "masculine", False, "e"),
        ("den", "akkusativ", "masculine", False, "en"),
        ("dem", "dativ", "masculine", False, "en"),
        ("des", "genitiv", "neuter", False, "en"),
        ("die", "akkusativ", "feminine", False, "e"),
        ("das", "akkusativ", "neuter", False, "e"),
        ("ein", "nominativ", "masculine", False, "er"),
        ("einen", "akkusativ", "masculine", False, "en"),
        ("ein", "nominativ", "neuter", False, "es"),
        ("ein", "akkusativ", "neuter", False, "es"),
        ("eine", "nominativ", "feminine", False, "e"),
        ("einer", "dativ", "feminine", False, "en"),
        ("Unser", "nominativ", "masculine", False, "er"),
        ("jeder", "nominativ", "masculine", False, "e"),
        ("die", "nominativ", None, True, "en"),
        ("den", "dativ", None, True, "en"),
        ("einzelne", "nominativ", None, True, "e"),
        ("einzelne", "genitiv", None, True, "er"),
    ],
)
def test_adjective_ending(article, case, gender, plural, ending):
    assert german_adjective_ending(article, case, gender, plural) == ending


@pytest.mark.parametrize(
    "text, lemma, ending, declined",
    [
        ("höflicher", "höflich", "e", "höfliche"),
        ("leiser", "leise", "en", "leisen"),
        ("leiser", "leise", "e", "leise"),
        # The lemma is no prefix of the word, so the ending is removed.
        ("dunkler", "dunkel", "en", "dunklen"),
    ],
)
def test_adjective_declined_from_its_stem(text, lemma, ending, declined):
    assert (
        decline_german_adjective(german_adjective_stem(text, lemma), ending) == declined
    )


@pytest.mark.parametrize(
    "text, flagged, singular, plural",
    [
        (
            "We are a young team.",
            "young team",
            "an energetic group",
            "energetic groups",
        ),
        # In a compound the last noun is the head: "police cars" is plural
        # however its first noun reads.
        ("They called a paddy wagon.", "paddy wagon", "a police car", "police cars"),
        (
            "We hold a brown-bag session.",
            "brown-bag session",
            "a tech talk",
            "tech talks",
        ),
        # A participle before the noun is part of the phrase.
        ("Enter a first name.", "first name", "a given name", "given names"),
    ],
)
def test_an_english_plural_alternative_takes_no_singular_article(
    set_redis, text, flagged, singular, plural
):  # noqa: F811
    """A rule of several words gives "a" or "an" only to its singular
    alternatives: "an energetic group", but "energetic groups" (#1368)."""
    alternatives = alternatives_for(text, flagged)
    assert singular in alternatives
    assert plural in alternatives
    assert not any(alternative.endswith(" " + plural) for alternative in alternatives)


def test_an_english_compound_is_plural_by_its_last_noun(set_redis):  # noqa: F811
    alternatives = alternatives_for(
        "They have a track record of success.", "track record"
    )
    assert "reference cases" in alternatives
    assert "a reference cases" not in alternatives
    # A participle before the noun is part of the phrase too.
    assert "documented results" in alternatives


def test_an_english_relative_clause_does_not_decide_the_number(
    set_redis,
):  # noqa: F811
    alternatives = alternatives_for("We are a young team.", "young team")
    assert "lively groups that love to explore new ideas" in alternatives


def test_an_english_coordination_before_the_head_keeps_the_article(
    set_redis,
):  # noqa: F811
    """ "directors and officers insurance" is singular by its head,
    "insurance", which the English uncountables do not list."""
    alternatives = alternatives_for("We need a D&O insurance.", "D&O insurance")
    assert "a directors and officers insurance" in alternatives
