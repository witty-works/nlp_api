"""German alternatives for an adjective take its ending, unless they are not
German adjectives: "Deaf", "BIPoC" and "PoC" stay as they are, as "trans" does
(#1367)."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.adjectives import Adjectives
from app.main import app
from tests.test_api import set_redis  # noqa: F401  (fixture)
from tests.test_sentence_fit_check import result_for


def alternative_texts(text: str, flagged: str) -> list[str]:
    with TestClient(app) as client:
        result = result_for(text, flagged, client)
    return [a["text"] for a in result["alternatives"] if "text" in a]


@pytest.mark.parametrize(
    "text, flagged",
    [
        ("Sie ist eine taube Frau.", "taube"),
        ("Wir treffen einen tauben Mann.", "tauben"),
    ],
)
def test_deaf_stays_undeclined(set_redis, text, flagged):  # noqa: F811
    alternatives = alternative_texts(text, flagged)
    assert "Deaf" in alternatives
    assert not any(a.startswith("Deaf") and a != "Deaf" for a in alternatives)


def test_poc_and_bipoc_stay_undeclined(set_redis):  # noqa: F811
    alternatives = alternative_texts(
        "Sie ist eine dunkelhäutige Frau.", "dunkelhäutige"
    )
    assert "BIPoC" in alternatives
    assert "PoC" in alternatives


def test_the_second_word_of_of_color_stays_undeclined(set_redis):  # noqa: F811
    alternatives = alternative_texts("Sie ist eine gelbe Frau.", "gelbe")
    assert "of Color" in alternatives
    assert "of Colore" not in alternatives


def align(text: str, ending: str, known: dict | None = None) -> str:
    adjectives = Adjectives.__new__(Adjectives)
    return adjectives.align_form_adjective_german(
        ending, SimpleNamespace(text=text), known
    )


def test_an_adjective_the_table_lacks_still_takes_its_ending():
    # Written in lower case, it is taken for a German adjective.
    assert align("neurodivergent", "e") == "neurodivergente"
    assert align("neurodivergent", "en") == "neurodivergenten"


def test_a_capitalised_word_the_table_lacks_keeps_its_form():
    assert align("Deaf", "e") == "Deaf"
    assert align("BIPoC", "en") == "BIPoC"
