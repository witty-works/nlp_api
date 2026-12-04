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
