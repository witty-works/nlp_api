"""German word forms from Wiktionary in the shape of the rule data's tables
(app/german_forms.py), for words the tables lack."""

import pytest

from app.german_forms import declension
from app.models import BasicWordType, LangType
from app.query_definitions import declensions_config

NOUN, VERB, ADJ = BasicWordType.NOUN, BasicWordType.VERB, BasicWordType.ADJECTIVE


def columns(word_type):
    return set(declensions_config[LangType.DE][word_type]["columns"])


@pytest.mark.parametrize("word_type", [NOUN, VERB, ADJ])
def test_the_keys_are_the_tables_columns(word_type):
    word = {NOUN: "Kunde", VERB: "arbeiten", ADJ: "schnell"}[word_type]
    assert set(declension(word, word_type)) == columns(word_type)


def test_a_person_noun_is_preferred_to_its_homonym():
    # "der Kunde" (customer), not "die Kunde" (news), which has more senses.
    forms = declension("Kunde", NOUN)
    assert forms["gender_1"] == "masculine"
    assert forms["sg_gen"] == "Kunden"
    assert forms["female_form"] == "Kundin"
    assert forms["male_form"] is None
    # From Witty's file (witty/de.tsv), not from Wiktionary.
    assert forms["collective_noun"] == "Kundschaft"


def test_a_form_leads_to_its_noun():
    assert declension("Kunden", NOUN)["base_form"] == "Kunde"
    assert declension("Mitarbeitern", NOUN)["base_form"] == "Mitarbeiter"


def test_noun_cases():
    forms = declension("Mitarbeiter", NOUN)
    assert (forms["sg_nom"], forms["sg_gen"], forms["pl_dat"]) == (
        "Mitarbeiter",
        "Mitarbeiters",
        "Mitarbeitern",
    )


def test_a_feminine_person_noun_has_its_masculine():
    forms = declension("Mitarbeiterin", NOUN)
    assert forms["gender_1"] == "feminine"
    assert forms["male_form"] == "Mitarbeiter"
    assert forms["pl_nom"] == "Mitarbeiterinnen"


def test_a_noun_is_capitalised_as_the_table_query_does():
    assert declension("kunde", NOUN)["base_form"] == "Kunde"


def test_verb_forms():
    forms = declension("arbeiten", VERB)
    assert forms["present_ich"] == "arbeite"
    assert forms["present_du"] == "arbeitest"
    assert forms["present_pronoun"] == "arbeitet"
    assert forms["past_tense_ich"] == "arbeitete"
    assert forms["conjunctive_ich"] == "arbeitete"
    assert forms["past_participle"] == "gearbeitet"
    assert forms["imperativ_singular"] == "arbeite"
    assert forms["imperativ_plural"] == "arbeitet"
    assert forms["helping_verb"] == "haben"
    assert forms["infinitiv_zu"] == "zu arbeiten"
    assert forms["base_form"] == "arbeiten"


def test_a_separable_verb():
    forms = declension("aufstehen", VERB)
    assert forms["present_pronoun"] == "steht auf"
    assert forms["helping_verb"] == "sein"
    assert forms["infinitiv_zu"] == "aufzustehen"
    assert forms["past_participle"] == "aufgestanden"


def test_a_verb_form_leads_to_its_verb():
    assert declension("arbeitete", VERB)["base_form"] == "arbeiten"


@pytest.mark.parametrize(
    "lemma, comparative, superlative",
    [("schnell", "schneller", "schnellsten"), ("gut", "besser", "besten")],
)
def test_adjective_comparison(lemma, comparative, superlative):
    forms = declension(lemma, ADJ)
    assert (forms["comparative"], forms["superlative"], forms["is_absolute"]) == (
        comparative,
        superlative,
        False,
    )


def test_an_adjective_wiktionary_does_not_compare_has_no_comparison():
    # The rule data's table decides which adjectives are absolute.
    forms = declension("absolut", ADJ)
    assert (forms["comparative"], forms["superlative"], forms["is_absolute"]) == (
        None,
        None,
        False,
    )


@pytest.mark.parametrize("word_type", [NOUN, VERB, ADJ])
def test_an_unknown_word_has_no_forms(word_type):
    assert declension("zzyzzx", word_type) is None
    assert declension("", word_type) is None


@pytest.mark.parametrize("word", ["Controllerin", "Bankkaufmann"])
def test_a_counterpart_is_not_a_form_of_its_pair(word):
    # Wiktionary lists "Controllerin" as the feminine of "Controller", and
    # has no entry of its own for it: it is another word, not a case form.
    assert declension(word, NOUN) is None


@pytest.mark.parametrize(
    "lemma, form",
    [("steuern", "steuere"), ("verbessern", "verbessere"), ("arbeiten", "arbeite")],
)
def test_the_first_person_present_ends_in_e(lemma, form):
    # Wiktionary lists the short colloquial "steuer" first.
    assert declension(lemma, VERB)["present_ich"] == form


def fetch(word, word_type=NOUN):
    import asyncio

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app):
        db = app.state.context.db
        return asyncio.run(db.fetch_declensions(LangType.DE, word_type, word))


def test_a_word_the_table_has_keeps_the_table_row():
    # Only the table holds collective nouns.
    assert fetch("Kunde")["collective_noun"] == "Kundschaft"


def test_a_noun_missing_from_the_table_gets_wiktionary_forms():
    forms = fetch("Tischler")
    assert forms["sg_gen"] == "Tischlers"
    assert forms["female_form"] == "Tischlerin"


def test_a_verb_missing_from_the_table_gets_wiktionary_forms():
    assert fetch("tischlern", VERB)["past_participle"] == "getischlert"


def test_a_word_neither_has_stays_without_forms():
    assert fetch("Zzyzzx") is None


@pytest.mark.parametrize("word", ["Studierendenschaft", "Kollegschaft", "Fantasiestation"])
def test_a_suffix_is_not_taken_for_a_noun(word):
    # "-schaft" and "-ion" form feminine nouns; "der Schaft" and "das Ion"
    # are other words, and give such a compound the wrong gender.
    import asyncio

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app):
        forms = asyncio.run(app.state.context.nouns.german_noun_lookup(word))
    assert forms is None or forms["gender_1"] == "feminine"


def test_an_adjective_without_comparison_in_wiktionary_still_declines():
    # Wiktionary lists no comparison for most adjectives ("vereinbar"); that
    # does not make them take no ending ("eine vereinbare Lösung").
    forms = declension("vereinbar", ADJ)
    assert forms["is_absolute"] is False
    assert forms["comparative"] is None


@pytest.mark.parametrize("word", ["Podcasterinnen", "Zzyzologe"])
def test_a_feminine_plural_or_a_suffix_is_no_noun_of_its_own(word):
    # "-innen" is not "Rinne", "-loge" not "die Loge".
    import asyncio

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app):
        forms = asyncio.run(app.state.context.nouns.german_noun_lookup(word))
    assert forms is None or "inne" not in (forms["sg_nom"] or "").lower()
    assert forms is None or forms["base_form"] not in ("Rinne", "Loge")
    assert forms is None or forms["gender_1"] != "feminine" or word != "Zzyzologe"


@pytest.mark.parametrize(
    ("word", "column", "counterpart"),
    [
        ("Lehrerin", "male_form", "Lehrer"),
        ("Ärztin", "male_form", "Arzt"),
        ("Kollegin", "male_form", "Kollege"),
        ("Kauffrau", "male_form", "Kaufmann"),
        ("Lehrer", "female_form", "Lehrerin"),
        ("Friseur", "female_form", "Friseurin"),
        ("Prinz", "female_form", "Prinzessin"),
        ("Großvater", "female_form", "Großmutter"),
        # Wiktionary also names a counterpart that is another word: it is
        # no form of this one ("Krankenpfleger" for "Krankenschwester").
        ("Krankenschwester", "male_form", None),
        ("Hebamme", "male_form", None),
    ],
)
def test_a_counterpart_shares_the_stem(word, column, counterpart):
    assert declension(word, NOUN)[column] == counterpart


def test_counterparts_derived_otherwise_or_from_a_pair_of_words():
    from app.german_forms import is_counterpart

    assert is_counterpart("Friseur", "Friseuse")
    assert is_counterpart("Ballerino", "Ballerina")
    assert is_counterpart("Marxist-Leninist", "Marxistin-Leninistin")
    assert is_counterpart("Schwiegersohn", "Schwiegertochter")
    assert not is_counterpart("Krankenpfleger", "Krankenschwester")
    assert not is_counterpart("Entbindungspfleger", "Hebamme")


@pytest.mark.parametrize(
    ("word", "column", "expected"),
    [
        ("Gleichstellungsbeauftragte", "male_form", "Gleichstellungsbeauftragter"),
        ("Hilfsarbeiter", "female_form", "Hilfsarbeiterin"),
    ],
)
def test_a_compound_keeps_its_counterpart(word, column, expected):
    # Wiktionary's counterpart of the whole word, where it is a form of the
    # same word.
    import asyncio

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app):
        forms = asyncio.run(app.state.context.nouns.german_noun_lookup(word))
    assert forms[column] == expected


@pytest.mark.parametrize("word", ["Programmierende", "Lehrende"])
def test_a_noun_made_from_a_participle_is_no_compound_of_ende(word):
    # "die Programmierenden" are people, not an "Ende" ("das Projektende").
    import asyncio

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app):
        forms = asyncio.run(app.state.context.nouns.german_noun_lookup(word))
    assert forms is None or forms["gender_1"] != "neuter"


def test_is_participle_noun():
    from app.german_forms import is_participle_noun

    assert is_participle_noun("Programmierende")
    assert is_participle_noun("Lehrender")
    # From a verb with a separable first part ("Auftrag geben", "Kunden
    # beraten").
    assert is_participle_noun("Auftraggebende")
    assert is_participle_noun("Kundenberatende")
    assert not is_participle_noun("Projektende")
    assert not is_participle_noun("Wochenende")
    assert not is_participle_noun("Lebensende")
    assert not is_participle_noun("Teamspende")
