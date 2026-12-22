"""An alternative is declined as a whole, not only its article or its first
word (#1343): a German collective noun takes the case of the noun it
replaces, and a French plural carries over to the words that agree with the
noun."""

import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import LangType
from app.nouns import french_plural_tail
from tests.test_api import set_redis  # noqa: F401  (fixture)


def alternatives_for(text: str, flagged: str, config: dict | None = None) -> list[str]:
    body: dict = {"text": text}
    if config is not None:
        body["config"] = config
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json=body,
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
    assert response.status_code == 200
    for result in response.json()["results"]:
        if text[result["start"] : result["end"]] == flagged:
            return [alternative["text"] for alternative in result["alternatives"]]
    raise AssertionError(f"{flagged!r} not flagged in {text!r}")


@pytest.mark.parametrize(
    "text, flagged, expected, wrong",
    [
        # The genitive of a neuter collective noun ends in "-s".
        (
            "Dies ist das Ergebnis eines Mitarbeiters.",
            "eines Mitarbeiters",
            "eines Personals",
            "eines Personal",
        ),
        (
            "Das Ergebnis des Mitarbeiters ist gut.",
            "des Mitarbeiters",
            "des Personals",
            "des Personal",
        ),
    ],
)
def test_a_german_collective_noun_takes_the_case(
    set_redis, text, flagged, expected, wrong  # noqa: F811
):
    alternatives = alternatives_for(text, flagged)
    assert expected in alternatives
    assert wrong not in alternatives


def test_a_german_collective_noun_for_a_plural_stays_singular(
    set_redis,  # noqa: F811
):
    # "der Mitarbeiter" is a genitive plural; the collective noun is singular.
    alternatives = alternatives_for(
        "Die Arbeit der Mitarbeiter ist gut.", "Mitarbeiter"
    )
    assert "Personals" in alternatives
    assert "Personal" not in alternatives


@pytest.mark.parametrize(
    "text, flagged, expected, wrong",
    [
        # Adjectives and participles after the noun take the plural.
        (
            "Les participants sont malades.",
            "Les participants",
            "Les personnes participantes",
            "Les personnes participante",
        ),
        (
            "Les participants sont malades.",
            "Les participants",
            "Les personnes invitées",
            "Les personnes invitée",
        ),
        (
            "Les handicapés sont venus.",
            "Les handicapés",
            "Les personnes handicapées",
            "Les personnes handicapée",
        ),
        (
            "Les acteurs sont là.",
            "Les acteurs",
            "Les parties prenantes",
            "Les parties prenante",
        ),
        (
            "Les techniciens sont là.",
            "Les techniciens",
            "Les spécialistes techniques",
            "Les spécialistes technique",
        ),
        # An adverb before the adjective stays as it is.
        (
            "Les fanatiques sont là.",
            "Les fanatiques",
            "Les personnes très pratiquantes",
            "Les personnes très pratiquante",
        ),
    ],
)
def test_a_french_plural_reaches_the_words_that_agree(
    set_redis, text, flagged, expected, wrong  # noqa: F811
):
    alternatives = alternatives_for(text, flagged)
    assert expected in alternatives
    assert wrong not in alternatives


@pytest.mark.parametrize(
    "expected",
    [
        # A complement with a preposition or a present participle does not
        # agree with the noun.
        "Les personnes en situation de handicap",
        "Les personnes ayant un handicap",
    ],
)
def test_a_french_complement_keeps_its_number(set_redis, expected):  # noqa: F811
    assert expected in alternatives_for("Les handicapés sont venus.", "Les handicapés")


def test_a_french_collective_noun_agrees_in_the_plural(set_redis):  # noqa: F811
    # Kept in the plural with the article it replaces: a singular collective
    # would leave the verb to the sentence-fit check, which misses verbs the
    # parse does not attach ("La vice-présidence sont là").
    alternatives = alternatives_for(
        "Les professeurs sont bons.",
        "Les professeurs",
        {"gendered_roles_format": "inclusive_gender"},
    )
    assert "Les corps enseignants" in alternatives
    assert "Les corps enseignant" not in alternatives
    assert "Les vice-présidences" in alternatives_for(
        "Les vice-présidents sont là.", "Les vice-présidents"
    )


def test_a_french_plural_without_its_article_stays_plural(set_redis):  # noqa: F811
    # "Des" is not part of the finding, so the alternative brings the plural
    # itself rather than turning the sentence into the singular.
    alternatives = alternatives_for("Des participants sont venus.", "participants")
    assert "personnes participantes" in alternatives
    assert "personne participante" not in alternatives


@pytest.mark.parametrize(
    "text, flagged, expected",
    [
        (
            "Les techniciens sont là.",
            "Les techniciens",
            "Les membres de l'équipe technique",
        ),
        # Without its article and with a complement the alternative stays
        # singular, as the plural would read as singular.
        ("Des techniciens sont là.", "techniciens", "membre de l'équipe technique"),
    ],
)
def test_an_elided_article_stays_attached(
    set_redis, text, flagged, expected  # noqa: F811
):
    assert expected in alternatives_for(text, flagged)


def results_for(text: str) -> list[dict]:
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={"text": text},
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
    assert response.status_code == 200
    return response.json()["results"]


@pytest.mark.parametrize(
    "text, wrong",
    [
        # A present participle, "non", a reflexive pronoun or a placeholder
        # takes no plural ending.
        ("Les enfants du numérique sont là.", "maîtrisants"),
        ("Des personnes de couleur sont venues.", "nons"),
        ("Les addictions sont graves.", "(s"),
        # A noun the parse calls an adjective ("personnes lambda").
        ("Les hommes du peuple sont là.", "lambdas"),
    ],
)
def test_words_that_do_not_agree_keep_their_form(set_redis, text, wrong):  # noqa: F811
    texts = [
        alternative["text"]
        for result in results_for(text)
        for alternative in result["alternatives"]
    ]
    assert texts
    assert not any(wrong in alternative for alternative in texts)


@pytest.mark.parametrize(
    "text, flagged, expected, wrong",
    [
        # A collective noun the rule data already gives in the plural.
        (
            "Les Eskimos vivent ici.",
            "Les Eskimos",
            "Les peuples inuits",
            "Le peuple inuits",
        ),
        (
            "Les policiers sont là.",
            "Les policiers",
            "Les forces de police",
            "La force de police",
        ),
    ],
)
def test_a_plural_collective_noun_keeps_its_plural(
    set_redis, text, flagged, expected, wrong  # noqa: F811
):
    alternatives = alternatives_for(text, flagged)
    assert expected in alternatives
    assert wrong not in alternatives


def test_a_plural_without_its_article_and_a_complement_stays_as_it_was(
    set_redis,  # noqa: F811
):
    # "personnes en situation de handicap" would be read as singular and get
    # "Une"; the singular alternative at least makes a sentence.
    edits = [
        alternative.get("edit", {}).get("text", "")
        for result in results_for("Des handicapés sont venus.")
        for alternative in result["alternatives"]
    ]
    assert not any(" personnes" in edit and edit.startswith("Un") for edit in edits)
    assert not any(edit.startswith(("Une personnes", "Un personnes")) for edit in edits)


@pytest.mark.parametrize(
    "alternative, plural, agrees",
    [
        ("personne âgée", "âgées", True),
        ("personne très pratiquante", "très pratiquantes", True),
        ("personne chargée de la surveillance", "chargées de la surveillance", False),
        # A word that never takes a plural ending.
        ("individu lambda", "lambda", True),
        ("personne seule", "seules", True),
        # The tagger reads "présente" as the verb ("elle présente").
        ("personne présente", "présentes", True),
        # A present participle does not agree ("personnes vivant").
        ("personne souffrant", "souffrant", False),
        # Half in the plural would be wrong: the tail stays as it is.
        ("personne âgée et malade", "âgée et malade", False),
        ("service clientèle", "clientèle", False),
        ("valeur vie client", "vie client", False),
    ],
)
def test_the_french_plural_tail(alternative, plural, agrees):
    from app.main import app as application

    with TestClient(application):
        model = application.state.context.model
        tokens = model.fetch_tokens(LangType.FR, alternative)
    noun = alternative.split(" ")[0]
    assert french_plural_tail(tokens, len(noun)) == (plural, agrees)


def test_the_feminine_plural_of_an_adjective_after_a_noun_of_both_genders(
    set_redis,  # noqa: F811
):
    # The feminine of the lemma in the plural, not of the plural
    # ("créatifses").
    texts = json.dumps(results_for("Nous cherchons des stagiaires créatifs."), ensure_ascii=False)
    assert "créatifs et créatives" in texts
    assert "créatifse" not in texts
