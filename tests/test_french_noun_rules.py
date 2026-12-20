"""French noun rules match nouns only (#1365)."""

import pytest

from tests.test_api import set_redis  # noqa: F401  (fixture)
from tests.test_french_adjective_rules import check


def alternatives(result):
    return [a["text"] for a in result["alternatives"]]


def test_a_noun_rule_does_not_match_the_verb_after_a_subject_pronoun(
    set_redis,  # noqa: F811
):
    for text in (
        "Il analyse les données.",
        "Elle analyse les données.",
        "On analyse les données.",
        "L'on analyse les données.",
    ):
        results = check(text)

        assert not [r for r in results if "analyse" in r["text"]], text
        assert not [r for r in results if "Elle lecture" in alternatives(r)], text


def test_the_noun_is_still_flagged(set_redis):  # noqa: F811
    [result] = [
        r for r in check("L'analyse des données est utile.") if r["text"] == "analyse"
    ]

    assert "lecture" in alternatives(result)


@pytest.mark.parametrize(
    "text, noun",
    [
        ("Avec elle chef de projet, l'équipe a gagné.", "chef"),
        ("Selon elle directeur et chef sont des mots neutres.", "directeur"),
    ],
)
def test_a_noun_after_a_stressed_pronoun_is_still_flagged(
    text, noun, set_redis  # noqa: F811
):
    assert [r for r in check(text) if noun in r["text"]], text
