"""French word forms from Wiktionary (app/french_forms.py): noun rows in
the shape of the rule data's French table, and adjective feminines and
plurals."""

import pytest

from app.french_forms import adjective_plural, declension, feminine
from app.models import BasicWordType, LangType
from app.query_definitions import declensions_config


def test_the_keys_are_the_tables_columns():
    columns = declensions_config[LangType.FR][BasicWordType.NOUN]["columns"]
    assert list(declension("collaborateur")) == columns


def test_a_masculine_noun_with_its_feminine():
    assert declension("collaborateur") == {
        "gender_1": "masculine",
        "gender_2": None,
        "base_form": "collaborateur",
        "plural": "collaborateurs",
        "collective_noun": None,
        "collective_noun_2": None,
        "female_form": "collaboratrice",
        "male_form": None,
    }


def test_a_feminine_noun_with_its_masculine():
    forms = declension("collaboratrice")
    assert (forms["gender_1"], forms["female_form"], forms["male_form"]) == (
        "feminine",
        None,
        "collaborateur",
    )


def test_a_noun_of_both_genders():
    forms = declension("élève")
    assert (forms["gender_1"], forms["gender_2"], forms["plural"]) == (
        "masculine",
        "feminine",
        "élèves",
    )
    assert forms["female_form"] is None and forms["male_form"] is None


def test_the_person_entry_is_preferred():
    # "chef": the entry with the most senses lists no feminine.
    forms = declension("chef")
    assert forms["female_form"] == "cheffe"
    assert forms["gender_2"] == "feminine"


def test_the_first_feminine_listed_wins():
    # Wiktionary lists "autrice" before "auteure", as the rule data has it.
    assert declension("auteur")["female_form"] == "autrice"


def test_a_plural_leads_to_its_noun():
    assert declension("chefs")["base_form"] == "chef"


def test_a_counterpart_does_not_lead_to_its_noun():
    # "cheffe" is a noun of its own, not a form of "chef".
    forms = declension("cheffe")
    assert forms is None or forms["base_form"] == "cheffe"


@pytest.mark.parametrize("text", ["", " ", "xyzzyesque"])
def test_an_unknown_noun(text):
    assert declension(text) is None


@pytest.mark.parametrize(
    ("adjective", "expected"),
    [
        ("actif", "active"),
        ("frais", "fraîche"),
        ("seul", "seule"),
        # Marked invariable.
        ("chic", "chic"),
        # Marked for both genders: one form for both, whatever feminine
        # Wiktionary also proposes ("célibatrice", "kakie").
        ("orange", "orange"),
        ("cis", "cis"),
        ("disponible", "disponible"),
        ("célibataire", "célibataire"),
        ("kaki", "kaki"),
        # No forms and no gender in the extract: unknown, not invariable
        # ("enseignante"); the ending rules answer.
        ("enseignant", None),
        ("xyzzyesque", None),
    ],
)
def test_feminine(adjective, expected):
    assert feminine(adjective) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("actif", "actifs"),
        ("active", "actives"),
        ("principal", "principaux"),
        ("principale", "principales"),
        # No plural listed: the word ends in -s or -x already.
        ("frais", "frais"),
        ("heureux", "heureux"),
        ("heureuse", "heureuses"),
        ("chic", "chic"),
        ("célibataire", "célibataires"),
        # No forms in the extract: unknown ("disponibles"); pluralizefr
        # answers.
        ("disponible", None),
        ("xyzzyesque", None),
    ],
)
def test_adjective_plural(text, expected):
    assert adjective_plural(text) == expected


@pytest.mark.parametrize("word", ["1er", "ce"])
def test_no_typographic_forms(word):
    # Wiktionary lists "1ʳᵉ" for "1er" and "Cᵉ" for "ce".
    assert not any(char in (feminine(word) or "") for char in "ʳᵉˢ")
    assert not any(char in (adjective_plural(word) or "") for char in "ʳᵉˢ")


def test_the_word_keeps_its_case():
    # The lookup also finds "Ce"; "ce" stays as written.
    assert feminine("ce") in (None, "ce", "cette")
