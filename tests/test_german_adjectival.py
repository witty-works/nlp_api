"""German nouns made from adjectives take the ending that fits the article
before them (app/german_adjectival.py, #1380)."""

import pytest

from tests.test_api import set_redis  # noqa: F401  (fixture)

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
        # A relative or other pronoun before the noun is no article.
        ("Firmen, die Mitarbeiter suchen, haben es schwer.", "Mitarbeiter", "none"),
        ("Das Unternehmen, das Mitarbeiter sucht, wächst.", "Mitarbeiter", "none"),
        ("Das betrifft alle, Mitarbeiter wie Kunden.", "Mitarbeiter", "none"),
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


@pytest.mark.parametrize("word", ["Angestellter", "Lehrer", "Mitarbeitende"])
def test_rows_hold_only_the_table_columns(row, word):
    # Callers read every value of a row as a form ("Lehrerin".lower()).
    from app.models import BasicWordType, LangType
    from app.query_definitions import declensions_config

    assert set(row(word)) == set(declensions_config[LangType.DE][BasicWordType.NOUN]["columns"])


@pytest.mark.parametrize("word", ["Angestellter", "Mitarbeitende"])
def test_nouns_from_adjectives_are_marked(word):
    from app.german_forms import is_adjectival

    assert is_adjectival(word)


@pytest.mark.parametrize("word", ["Lehrer", "Dividende", "Beamtin", "Kriminalerin", "Weibchen"])
def test_ordinary_nouns_are_not_marked(word):
    # Not the "-in" feminine of a noun made from an adjective ("Beamter"),
    # nor a noun listed as the counterpart of another ("Weibchen" of "Taube").
    from app.german_forms import is_adjectival

    assert not is_adjectival(word)


def test_mitarbeitende_takes_the_word_data_gender():
    from app.german_forms import adjectival_gender

    assert adjectival_gender("Mitarbeitende") == "feminine"


def test_an_unknown_noun_in_ende_counts_as_one():
    from app.german_forms import is_adjectival

    assert is_adjectival("Programmierende")
    # From a verb with a separable first part ("Auftrag geben").
    assert is_adjectival("Auftraggebende")
    assert is_adjectival("Kundenberatende")
    assert not is_adjectival("Dividende")
    # The end of something, or a donation, is no noun made from a
    # participle.
    assert not is_adjectival("Projektende")
    assert not is_adjectival("Teamspende")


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


def test_noun_form_leaves_ordinary_nouns_alone(row):
    from app.german_adjectival import noun_form

    lehrer = row("Lehrer")
    assert noun_form(lehrer, "sg_dat", "definite") == lehrer["sg_dat"]


def test_noun_form_gives_a_noun_from_an_adjective_the_ending_for_the_article(row):
    from app.german_adjectival import noun_form

    mitarbeitende = row("Mitarbeitende")
    assert noun_form(mitarbeitende, "sg_gen", "indefinite") == "Mitarbeitenden"
    assert noun_form(mitarbeitende, "pl_acc", "none") == "Mitarbeitende"
    assert noun_form(mitarbeitende, "sg_dat", "definite") == "Mitarbeitenden"


def test_a_participle_noun_no_source_has_takes_the_ending_for_the_article(set_redis):  # noqa: F811
    # No table or source has "Programmierende"; its stem and ending are
    # read from the word itself ("der Programmierenden" after "dem").
    from tests.test_sentence_fit_check import alternatives_for

    texts = set(alternatives_for("Ich spreche mit dem Programmierer.", "dem Programmierer"))
    assert "der Programmierenden" in texts, texts
