"""German nouns made from adjectives take the ending that fits the article
before them (app/german_adjectival.py, #1380)."""

import pytest

from app.german_adjectival import adjectival_form, adjectival_stem, article_type, ending


def test_endings():
    assert ending("none", "masculine", "dat", "sg") == "em"
    assert ending("definite", "masculine", "nom", "sg") == "e"
    assert ending("indefinite", "masculine", "nom", "sg") == "er"
    assert ending("indefinite", "neuter", "acc", "sg") == "es"
    assert ending("none", None, "gen", "pl") == "er"
    assert ending("definite", "feminine", "dat", "sg") == "en"


def test_stem():
    assert adjectival_stem({"pl_dat": "Angestellten", "base_form": "Angestellter"}) == "Angestellt"
    assert adjectival_stem({"pl_dat": None, "base_form": "Gute"}) == "Gut"
    assert adjectival_stem({"pl_dat": "Heurigen", "base_form": "Heurige"}) == "Heurig"


def test_form():
    forms = {"base_form": "Angestellter", "pl_dat": "Angestellten"}
    assert adjectival_form(forms, "sg_dat", "definite", "masculine") == "Angestellten"
    assert adjectival_form(forms, "sg_dat", "none", "masculine") == "Angestelltem"
    assert adjectival_form(forms, "pl_nom", "none", "masculine") == "Angestellte"
    assert adjectival_form(forms, "base_form", "definite", "masculine") == "Angestellter"
    assert adjectival_form(forms, "sg_gen_2", "indefinite", "feminine") == "Angestellten"


@pytest.fixture(scope="module")
def german():
    import spacy

    return spacy.load("de_core_news_lg")


@pytest.mark.model_dependent
@pytest.mark.parametrize(
    ("sentence", "noun", "expected"),
    [
        ("Ich spreche mit dem Mitarbeiter.", "Mitarbeiter", "definite"),
        ("Ich spreche mit unserem neuen Mitarbeiter.", "Mitarbeiter", "indefinite"),
        ("Ich war beim Mitarbeiter.", "Mitarbeiter", "definite"),
        ("Wir suchen Mitarbeiter.", "Mitarbeiter", "none"),
        ("Wir suchen drei Mitarbeiter.", "Mitarbeiter", "none"),
        ("Das ist das Ergebnis eines Mitarbeiters.", "Mitarbeiters", "indefinite"),
        ("Alle Mitarbeiter kamen.", "Mitarbeiter", "definite"),
    ],
)
def test_article_type(german, sentence, noun, expected):
    doc = german(sentence)
    index = next(token.i for token in doc if token.text == noun)
    assert article_type(doc, index) == expected


# The marker in the API's German noun rows (app/db.py fetch_declensions).

@pytest.fixture(scope="module")
def db():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app):
        yield app.state.context.db


@pytest.fixture
def row(db):
    import asyncio

    from app.models import BasicWordType, LangType

    return lambda word: asyncio.run(db.fetch_declensions(LangType.DE, BasicWordType.NOUN, word))


@pytest.mark.parametrize("word", ["Angestellter", "Mitarbeitende"])
def test_rows_carry_the_marker(row, word):
    assert row(word)["adjectival"] is True


def test_an_unknown_noun_in_ende_counts_as_one():
    from app.german_forms import is_adjectival

    assert is_adjectival("Programmierende")
    assert not is_adjectival("Dividende")


@pytest.mark.parametrize("word", ["Lehrer", "Dividende"])
def test_ordinary_nouns_are_not_marked(row, word):
    assert row(word)["adjectival"] is False


def test_mitarbeitende_takes_the_word_data_gender(row):
    assert row("Mitarbeitende")["adjectival_gender"] == "feminine"


def test_computed_forms_match_wiktionary_without_article():
    from app.german_forms import CASES, NUMBERS, _noun
    from app.word_forms import word_forms

    data = word_forms("de")
    words = [
        word
        for (word,) in data._db.execute(
            "SELECT DISTINCT word FROM words WHERE pos = 'noun' AND ',' || markers || ',' LIKE '%,adjectival,%'"
        )
    ]
    assert len(words) > 1000
    mismatches = []
    for word in words:
        for entry in data.entries(word, "noun"):
            if "adjectival" not in entry.markers:
                continue
            forms = _noun(entry)
            for number in NUMBERS:
                for case in CASES:
                    column = f"{number}_{case}"
                    stored = forms[column]
                    if stored and adjectival_form(forms, column, "none", forms["gender_1"]) != stored:
                        mismatches.append((word, column, stored, adjectival_form(forms, column, "none", forms["gender_1"])))
    assert mismatches == [], mismatches[:20]
