"""German adjective rules flag every declined form of their adjective.

The German lookup lemmatizer knows the forms of common adjectives
("analytischen" to "analytisch"), but for rarer ones it often knows only some:
"zielorientierte" lemmatises to "zielorientiert", "zielorientierten" and
"zielorientierter" to themselves. Those forms found no rule (#1364).
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.test_api import set_redis  # noqa: F401  (fixture)


def results(text, addons=("hr",)):
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={"text": text, "lang": "de", "config": {"addons": list(addons)}},
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )
    assert response.status_code == 200
    return [(r["text"], r["text_id"]) for r in response.json()["results"]]


@pytest.mark.parametrize(
    "text, word",
    [
        ("Wir suchen eine zielorientierte Person.", "zielorientierte"),
        ("Wir suchen einen zielorientierten Menschen.", "zielorientierten"),
        ("Ein zielorientierter Mensch ist gesucht.", "zielorientierter"),
        ("Ein zielorientiertes Team arbeitet hier.", "zielorientiertes"),
        ("Mit zielorientiertem Arbeiten kommen wir weiter.", "zielorientiertem"),
    ],
)
def test_every_declined_form_of_an_adjective_rule_is_flagged(
    text, word, set_redis  # noqa: F811
):
    assert (word, "zielorientiert") in results(text)


def test_a_declined_form_follows_the_rule_add_on(set_redis):  # noqa: F811
    # The rule belongs to the HR add-on; without it the form stays unflagged.
    text = "Wir suchen einen zielorientierten Menschen."
    assert ("zielorientierten", "zielorientiert") not in results(text, addons=())


def test_a_noun_ending_like_a_declined_adjective_is_not_read_as_one(
    set_redis,  # noqa: F811
):
    # Only adjectives lose an ending: "Zielorientierter" written as a noun is
    # not looked up as "zielorientiert" by this.
    flagged = [text for text, _ in results("Er ist ein Zielorientierter.")]
    assert "Zielorientierter" not in flagged


@pytest.mark.parametrize(
    "text, stems",
    [
        ("zielorientierten", ["zielorientiert", "zielorientierte"]),
        ("zielorientierte", ["zielorientiert"]),
        ("leisen", ["leis", "leise"]),
        ("gut", []),
        ("gute", ["gut"]),
        ("ne", []),
    ],
)
def test_german_adjective_stems(text, stems):
    from app.db import german_adjective_stems

    assert german_adjective_stems(text) == stems
