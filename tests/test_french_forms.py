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
    assert forms["female_form"] is None
    assert forms["male_form"] is None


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


def fetch(word):
    import asyncio

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app):
        db = app.state.context.db
        return asyncio.run(db.fetch_declensions(LangType.FR, BasicWordType.NOUN, word))


def test_a_noun_the_table_has_keeps_the_table_row():
    # Only the table holds collective nouns.
    assert fetch("professeur")["collective_noun"] == "professorat"


def test_a_noun_missing_from_the_table_gets_wiktionary_forms():
    forms = fetch("pâtissier")
    assert (forms["plural"], forms["female_form"]) == ("pâtissiers", "pâtissière")


def test_a_noun_neither_has_stays_without_forms():
    assert fetch("xyzzyesque") is None


@pytest.mark.parametrize(
    ("adjective", "expected"),
    [
        ("seul", "seule"),
        ("public", "publique"),
        ("trans", "trans"),
        ("cis", "cis"),
        ("bi", "bi"),
        ("inter", "inter"),
        # Not in Wiktionary's data with forms: the ending rules answer.
        ("enseignant", "enseignante"),
        ("xyzzyif", "xyzzyive"),
    ],
)
def test_the_api_feminine_of_an_adjective(adjective, expected):
    from app.adjectives import Adjectives

    assert Adjectives(None, None, None).get_feminine_form_french(adjective) == expected


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("active", "actives"),
        ("lambda", "lambda"),
        ("trans", "trans"),
        ("bi", "bi"),
        ("tout", "tous"),
        # No forms in the extract: pluralizefr answers.
        ("disponible", "disponibles"),
    ],
)
def test_the_api_plural_of_an_adjective(word, expected):
    from app.nouns import french_plural

    assert french_plural(word) == expected


@pytest.mark.parametrize(
    ("function", "text", "expected"),
    [(feminine, "sûr", "sûre"), (adjective_plural, "sûr", "sûrs"), (adjective_plural, "sûre", "sûres")],
)
def test_the_form_spelled_like_the_word_wins(function, text, expected):
    # Wiktionary lists the reformed spelling of 1990 first ("sure", "surs").
    assert function(text) == expected


@pytest.mark.parametrize(
    ("alternative", "head"),
    [
        # An adjective after its noun is not the head, though Wiktionary
        # also lists it as a noun ("la présente", "la religieuse").
        ("personnes présente", "personnes"),
        ("communauté religieuse", "communauté"),
        ("conseillère municipale", "conseillère"),
        ("personne très âgée", "personne"),
        ("jeune personne", "personne"),
        # Nor a determiner ("la", a note) or adjective ("nouvelles", news)
        # that Wiktionary also lists as a noun.
        ("la responsable", "responsable"),
        ("les nouvelles responsables", "responsables"),
        # Nor a function word Wiktionary also lists as a noun ("le non").
        ("personne non blanche", "blanche"),
        ("démarches longues et compliquées", "compliquées"),
        ("être curieux", "curieux"),
        # Without a noun before it, the adjective stays the head.
        ("C'est absurde", "absurde"),
        ("équipe", "équipe"),
    ],
)
def test_the_head_of_a_french_alternative(alternative, head):
    from app.sentence_fit import head_word

    assert head_word(LangType.FR, alternative.split(" ")) == head


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("pâtissier", "pâtissière"),
        # Marked for both genders: a person, without a counterpart.
        ("libraire", None),
    ],
)
def test_a_person_noun_the_table_lacks_gets_a_row(word, expected):
    assert fetch(word)["female_form"] == expected


@pytest.mark.parametrize("word", ["démarche", "sérieux", "ouvert", "chasse"])
def test_a_noun_the_table_lacks_that_names_no_person_gets_no_row(word):
    # "le sérieux" would make "sérieux~sérieuse" lose its feminine, and
    # "démarches longues" become "La démarche longues".
    assert fetch(word) is None


def test_a_noun_is_found_in_its_own_case():
    # "européenne" is an adjective; "Européenne" is the person.
    forms = declension("européenne")
    assert forms is None or forms["base_form"][0].islower()


def test_the_first_feminine_listed_wins_for_adjectives():
    # "amatrice" before "amateure"; only a spelling variant ("sure") gives
    # way to the form spelled like the word.
    assert feminine("amateur") == "amatrice"


@pytest.mark.parametrize(
    ("text", "expected"),
    [("marine", "marines"), ("fumée", "fumées"), ("financière", "financières")],
)
def test_the_feminine_of_an_adjective_is_read_before_its_invariable_homograph(text, expected):
    # "marine" is the feminine of "marin" and an invariable colour ("bleu
    # marine"); after a noun, agreement is the reading that counts.
    # "financière" will be one too once the extract keeps fr-inv
    # (wiktextract #1753): "garniture financière".
    assert adjective_plural(text) == expected


def test_a_counterpart_is_a_form_of_the_same_word():
    from app.french_forms import is_counterpart

    for masculine, feminine_form in [
        ("directeur", "directrice"),
        ("acteur", "actrice"),
        ("vieux", "vieille"),
        ("beau", "belle"),
        ("fou", "folle"),
        ("sec", "sèche"),
        ("malin", "maligne"),
        ("sapeur-pompier", "sapeuse-pompière"),
    ]:
        assert is_counterpart(masculine, feminine_form), (masculine, feminine_form)
    # Wiktionary also names another word; short words need two letters in
    # common.
    for masculine, feminine_form in [
        ("transmasc", "transfem"),
        ("frère", "sœur"),
        ("cheval", "jument"),
        ("non-binaire", "femme"),
        ("gay", "lesbienne"),
        ("lord", "lady"),
    ]:
        assert not is_counterpart(masculine, feminine_form), (masculine, feminine_form)


def test_another_word_is_no_feminine_of_an_adjective():
    assert feminine("transmasc") != "transfem"
    assert adjective_plural("sœur") != "frères"


@pytest.mark.parametrize(
    ("noun", "counterpart"),
    [("neveu", "nièce"), ("serviteur", "servante"), ("empereur", "impératrice")],
)
def test_a_noun_keeps_its_first_listed_feminine_also_another_word(noun, counterpart):
    # A pair of nouns may be two words ("neveu", "nièce"); a rarer form of
    # the same word ("neveuse") is not preferred to it.
    assert declension(noun)["female_form"] == counterpart


def test_the_plural_the_text_has_is_kept():
    from app.french_forms import plural_as_written

    # "idéaux" is a plural of "idéal"; Wiktionary lists "idéals" first.
    assert plural_as_written("idéaux", "idéal") == "idéaux"
    # Not a plural of it: the adjective's own plural.
    assert plural_as_written("idéal", "idéal") == adjective_plural("idéal")


def test_a_regular_plural_the_text_has_is_kept():
    from app.nouns import french_plural_as_written

    # Wiktionary lists only "trinationals"; "trinationaux" is the regular
    # plural, and the one the text has.
    assert french_plural_as_written("trinationaux", "trinational") == "trinationaux"
    assert french_plural_as_written("idéaux", "idéal") == "idéaux"
