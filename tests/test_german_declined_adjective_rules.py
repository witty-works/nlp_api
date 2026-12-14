"""German adjective rules flag the declined forms of their adjective.

Not yet one at the start of a sentence, which spaCy tags a proper noun
("Zielorientiertes Arbeiten ist gefragt."), as it does a surname there.

The German lookup lemmatizer knows the forms of common adjectives
("analytischen" to "analytisch"), but for rarer ones it often knows only some:
"zielorientierte" lemmatises to "zielorientiert", "zielorientierten" and
"zielorientierter" to themselves. Or it reduces a form to a lemma without the
adjective's own e: "präzisen" to "präzis", where the rule is "präzise". Those
forms found no rule (#1364).
"""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.db import Db
from app.main import app
from tests.test_api import set_redis  # noqa: F401  (fixture)


def check(text, addons=("hr",)):
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={"text": text, "lang": "de", "config": {"addons": list(addons)}},
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )
    assert response.status_code == 200
    return response.json()["results"]


def results(text, addons=("hr",)):
    return [(r["text"], r["text_id"]) for r in check(text, addons)]


@pytest.mark.parametrize(
    "text, word, rule",
    [
        (
            "Wir suchen eine zielorientierte Person.",
            "zielorientierte",
            "zielorientiert",
        ),
        (
            "Wir suchen einen zielorientierten Menschen.",
            "zielorientierten",
            "zielorientiert",
        ),
        (
            "Ein zielorientierter Mensch ist gesucht.",
            "zielorientierter",
            "zielorientiert",
        ),
        (
            "Ein zielorientiertes Team arbeitet hier.",
            "zielorientiertes",
            "zielorientiert",
        ),
        (
            "Mit zielorientiertem Arbeiten kommen wir weiter.",
            "zielorientiertem",
            "zielorientiert",
        ),
        # The lemma lacks the adjective's own e.
        ("Mit präzisen Worten.", "präzisen", "präzise"),
        ("Ein präzises Team.", "präzises", "präzise"),
        ("Ein präziser Plan.", "präziser", "präzise"),
        ("Ein frigider Mensch.", "frigider", "frigide"),
        ("Die frigiden Menschen.", "frigiden", "frigide"),
    ],
)
def test_declined_forms_of_an_adjective_rule_are_flagged(
    text, word, rule, set_redis  # noqa: F811
):
    assert (word, rule) in results(text)


@pytest.mark.parametrize(
    "text, word, alternative",
    [
        (
            "Wir suchen einen zielorientierten Menschen.",
            "zielorientierten",
            "pragmatischen",
        ),
        (
            "Ein zielorientierter Mensch ist gesucht.",
            "zielorientierter",
            "pragmatischer",
        ),
        (
            "Ein zielorientiertes Team arbeitet hier.",
            "zielorientiertes",
            "pragmatisches",
        ),
    ],
)
def test_the_alternatives_take_the_ending_of_the_form(
    text, word, alternative, set_redis  # noqa: F811
):
    (result,) = [r for r in check(text) if r["text"] == word]
    assert alternative in [a.get("text") for a in result["alternatives"]]


def test_a_declined_form_follows_the_rule_add_on(set_redis):  # noqa: F811
    # The rule belongs to the HR add-on; without it the form stays unflagged.
    text = "Wir suchen einen zielorientierten Menschen."
    assert ("zielorientierten", "zielorientiert") not in results(text, addons=())


def test_a_noun_spelled_like_a_declined_adjective_is_not_flagged(
    set_redis,  # noqa: F811
):
    # End to end: "Zielorientierter" as a noun is not flagged by the adjective
    # rule. What keeps the fallback itself away from nouns is tested on
    # `fetch_declined_adjective_rules` below.
    flagged = [text for text, _ in results("Er ist ein Zielorientierter.")]
    assert "Zielorientierter" not in flagged


def test_a_surname_at_the_start_of_a_sentence_is_not_read_as_an_adjective(
    set_redis,  # noqa: F811
):
    assert ("Brauner", "braun") not in results("Brauner schreibt.")


def rule(word_type):
    return SimpleNamespace(word_types=[{"word_type": word_type}])


def lookup(found):
    """A Db whose rule lookup answers ``found`` (lemma to rules) and records
    what it was asked."""
    db = Db.__new__(Db)
    db.asked = []

    async def fetch_rules(language, token, text, lemma, addons, **kwargs):
        db.asked.append(text)
        return found.get(text, [])

    db.fetch_rules = fetch_rules
    return db


def token(text, lemma=None, pos="ADJ", sent_start=False):
    return SimpleNamespace(
        text=text, lemma_=lemma or text, pos_=pos, is_sent_start=sent_start
    )


def declined(db, tok):
    return asyncio.run(db.fetch_declined_adjective_rules(None, tok, tok.lemma_, []))


def test_the_stem_of_an_unreduced_form_is_looked_up():
    adjective = rule("a")
    db = lookup({"zielorientiert": [adjective]})
    tok = token("zielorientierten")
    assert declined(db, tok) == [adjective]
    assert tok.lemma_ == "zielorientiert"


def test_the_lemma_with_its_e_is_looked_up():
    adjective = rule("a")
    db = lookup({"präzise": [adjective]})
    tok = token("präzisen", lemma="präzis")
    assert declined(db, tok) == [adjective]
    assert tok.lemma_ == "präzise"


def test_a_rule_for_another_word_type_with_the_same_stem_is_not_taken():
    db = lookup({"zielorientiert": [rule("n")]})
    tok = token("zielorientierten")
    assert declined(db, tok) == []
    assert tok.lemma_ == "zielorientierten"


@pytest.mark.parametrize(
    "pos, sent_start, looked_up",
    [
        ("ADJ", False, True),
        ("ADJ", True, True),
        ("PROPN", True, False),
        ("PROPN", False, False),
        ("NOUN", False, False),
    ],
)
def test_only_adjectives_lose_an_ending(pos, sent_start, looked_up):
    # Not a proper noun, even at the start of a sentence, where spaCy also
    # tags an adjective so ("Zielorientiertes Arbeiten"): a surname there
    # would be read as an adjective.
    db = lookup({"Zielorientiert": [rule("a")]})
    tok = token("Zielorientiertes", pos=pos, sent_start=sent_start)
    assert bool(declined(db, tok)) is looked_up
    assert bool(db.asked) is looked_up


def test_the_word_itself_is_not_looked_up_again():
    # "präzise" as its own lemma: the candidates are "präzis" and "präzise",
    # and the second is the word, already looked up.
    db = lookup({})
    declined(db, token("präzise"))
    assert "präzise" not in db.asked
