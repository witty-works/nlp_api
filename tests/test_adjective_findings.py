"""Alternatives for a flagged adjective: they take the form the adjective
has in the sentence, and the sentence-fit check judges them."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.test_api import set_redis  # noqa: F401  (fixture)

# Most adjective rules belong to the HR add-on.
HR = {"addons": ["hr"]}


def alternatives_for(text: str, flagged: str, lang: str) -> list[dict]:
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={"text": text, "lang": lang, "config": HR},
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
    assert response.status_code == 200
    for result in response.json()["results"]:
        if text[result["start"] : result["end"]] == flagged:
            return [
                alternative
                for alternative in result["alternatives"]
                if not alternative.get("remove")
            ]
    raise AssertionError(f"{flagged!r} not flagged in {text!r}")


def texts(alternatives: list[dict]) -> list[str]:
    return [alternative["text"] for alternative in alternatives]


def fit_of(alternatives: list[dict], text: str) -> str | None:
    for alternative in alternatives:
        if alternative["text"] == text:
            return alternative.get("sentence_fit")
    raise AssertionError(f"{text!r} not among {texts(alternatives)}")


@pytest.mark.parametrize(
    "text, flagged, expected, wrong",
    [
        # An adjective that cannot be compared still takes an ending.
        (
            "Sie ist eine sehr zielorientierte Mitarbeiterin.",
            "zielorientierte",
            "fokussierte",
            "fokussiert",
        ),
        # "selbstständiger" is also the comparative's spelling; the parse
        # says it is not one here.
        (
            "Als selbstständiger Projektleiter leisten Sie viel.",
            "selbstständiger",
            "verantwortungsbewusster",
            "verantwortungsbewusst",
        ),
    ],
)
def test_a_german_adjective_takes_the_ending(
    set_redis, text, flagged, expected, wrong  # noqa: F811
):
    alternatives = texts(alternatives_for(text, flagged, "de"))
    assert expected in alternatives
    assert wrong not in alternatives


def test_a_german_predicative_adjective_keeps_its_form(set_redis):  # noqa: F811
    alternatives = texts(
        alternatives_for("Das Team ist zielorientiert.", "zielorientiert", "de")
    )
    assert "fokussiert" in alternatives
    assert "fokussierte" not in alternatives


@pytest.mark.parametrize(
    "text, flagged, expected, wrong",
    [
        ("Les candidats sont confiants.", "confiants", "optimistes", "optimiste"),
        (
            "Nous avons besoin de personnes performantes.",
            "performantes",
            "efficaces",
            "efficace",
        ),
        ("Les tâches sont importantes.", "importantes", "urgentes", "urgent"),
        ("Une tâche importante arrive.", "importante", "urgente", "urgent"),
        ("Les tâches sont importantes.", "importantes", "nécessaires", "nécessaire"),
    ],
)
def test_a_french_adjective_takes_gender_and_number(
    set_redis, text, flagged, expected, wrong  # noqa: F811
):
    alternatives = texts(alternatives_for(text, flagged, "fr"))
    assert expected in alternatives
    assert wrong not in alternatives


def test_a_french_phrase_keeps_its_words(set_redis):  # noqa: F811
    # Only the alternative's own adjective agrees, not one inside a phrase.
    alternatives = texts(
        alternatives_for("Les patients sont invalides.", "invalides", "fr")
    )
    assert "à mobilité réduite" in alternatives
    assert "handicapés" in alternatives


@pytest.mark.parametrize(
    "lang, text, flagged, alternative, fit",
    [
        # A declined adjective fits; a phrase before a German noun does not.
        (
            "de",
            "Sie ist eine sehr zielorientierte Mitarbeiterin.",
            "zielorientierte",
            "pragmatische",
            "fits",
        ),
        (
            "de",
            "Sie ist die sportlichste Person im Team.",
            "sportlichste",
            "fairste",
            "fits",
        ),
        ("de", "Das Team ist zielorientiert.", "zielorientiert", "fokussiert", "fits"),
        ("en", "He is fiercer than his brother.", "fiercer", "more focused", "fits"),
        ("en", "He is fiercer than his brother.", "fiercer", "livelier", "fits"),
        ("fr", "Les candidats sont confiants.", "confiants", "optimistes", "fits"),
        ("fr", "Les candidats sont confiants.", "confiants", "à l'aise", "fits"),
        (
            "fr",
            "Nous avons besoin de personnes très performantes.",
            "performantes",
            "efficaces",
            "fits",
        ),
    ],
)
def test_an_adjective_alternative_is_judged(
    set_redis, lang, text, flagged, alternative, fit  # noqa: F811
):
    assert fit_of(alternatives_for(text, flagged, lang), alternative) == fit


@pytest.mark.parametrize(
    "lang, text, flagged, lemmas, expected",
    [
        # A German attributive adjective needs every adjective declined.
        (
            "de",
            "Sie ist eine sehr zielorientierte Mitarbeiterin.",
            "zielorientierte",
            [
                "fokussierte und lösungsorientierte",
                "fokussiert und lösungsorientiert",
                "komplex",
            ],
            ["fits", "rewrite", "rewrite"],
        ),
        # A comparative or superlative needs one in the alternative too.
        (
            "de",
            "Sie ist die sportlichste Person im Team.",
            "sportlichste",
            ["fairste", "faire", "fokussiert"],
            ["fits", "fits", "rewrite"],
        ),
        (
            "en",
            "He is fiercer than his brother.",
            "fiercer",
            ["more focused", "livelier", "focused", "best available"],
            ["fits", "fits", "rewrite", "rewrite"],
        ),
        # Without "than" or "als" a plain adjective reads right.
        (
            "en",
            "She is the fiercest competitor.",
            "fiercest",
            ["most focused", "liveliest", "focused"],
            ["fits", "fits", "fits"],
        ),
        ("en", "She is the fiercest.", "fiercest", ["focused"], ["rewrite"]),
        (
            "de",
            "Er ist fairer als sie.",
            "fairer",
            ["offener", "offen"],
            ["fits", "rewrite"],
        ),
        (
            "de",
            "Sie ist am sportlichsten.",
            "sportlichsten",
            ["fairsten", "fair"],
            ["fits", "rewrite"],
        ),
        # An article of the alternative's own is skipped.
        (
            "fr",
            "Elles sont très performantes.",
            "performantes",
            ["les plus efficaces", "les plus efficace"],
            ["fits", "rewrite"],
        ),
        # After "être" a relative clause or a participle does not read right;
        # a phrase with a preposition does.
        (
            "fr",
            "Elle est ambitieuse.",
            "ambitieuse",
            ["qui a envie de progresser", "gardant la tête froide", "à l'écoute"],
            ["rewrite", "rewrite", "fits"],
        ),
        # A masculine needs a masculine form, a plural a plural.
        (
            "fr",
            "Il est courageux.",
            "courageux",
            ["ouverte aux opportunités", "ouvert aux opportunités", "pleine d'énergie"],
            ["rewrite", "fits", "rewrite"],
        ),
        (
            "fr",
            "Ils sont courageux.",
            "courageux",
            [
                "ouvert·e aux opportunités",
                "ouvert·es aux opportunités",
                "curieux et curieuse",
                "curieux et curieuses",
            ],
            ["rewrite", "fits", "rewrite", "fits"],
        ),
        # A feminine noun needs no masculine form beside the feminine.
        (
            "fr",
            "Nous avons besoin de personnes très performantes.",
            "performantes",
            ["compétentes", "compétents et compétentes", "compétent·es"],
            ["fits", "rewrite", "rewrite"],
        ),
        # A word that never changes fits as it is.
        ("fr", "Elle est transsexuelle.", "transsexuelle", ["trans"], ["fits"]),
        (
            "de",
            "Sie ist eine transsexuelle Frau.",
            "transsexuelle",
            ["trans", "transgender"],
            ["fits", "fits"],
        ),
        # A comparison need not hang off the adjective in the parse.
        (
            "de",
            "Er arbeitet selbstständiger als früher.",
            "selbstständiger",
            ["verantwortungsbewusst", "eigenständiger"],
            ["rewrite", "fits"],
        ),
        (
            "en",
            "He is a fiercer competitor than his brother.",
            "fiercer",
            ["focused", "more focused"],
            ["rewrite", "fits"],
        ),
        # A German adjective ending in a vowel still declines ("neue").
        (
            "de",
            "Wir bauen eine behindertengerechte Toilette.",
            "behindertengerechte",
            ["barrierefrei", "barrierefreie", "rosa"],
            ["rewrite", "fits", "fits"],
        ),
        # The noun's number and gender count, not the adjective's tags
        # ("homos" is tagged singular).
        (
            "fr",
            "Les hommes homos arrivent.",
            "homos",
            ["gays", "gay", "homosexuel·le", "homosexuels"],
            ["fits", "rewrite", "rewrite", "fits"],
        ),
        (
            "fr",
            "Elle est homo.",
            "homo",
            ["lesbienne", "homosexuelle"],
            ["fits", "fits"],
        ),
        # "vous" may address one person; the adjective's own form tells.
        (
            "fr",
            "Indiquez les dates auxquelles vous serez absent de votre domicile.",
            "absent",
            ["absent·e"],
            ["fits"],
        ),
        # A coordinated adjective agrees like the first one; an unknown
        # gender is not judged.
        (
            "fr",
            "Elles sont jeunes et dynamiques.",
            "dynamiques",
            ["innovantes", "innovants", "innovante"],
            ["fits", "rewrite", "rewrite"],
        ),
        # Adjectives in "-ant" agree; a participle with "se" or "ne" is a
        # participle.
        (
            "fr",
            "Nous sommes une équipe jeune.",
            "jeune",
            ["débutant et débutante", "débutante"],
            ["rewrite", "fits"],
        ),
        (
            "fr",
            "Elle est boiteuse.",
            "boiteuse",
            ["se déplaçant avec une canne", "ne prêtant pas attention"],
            ["rewrite", "rewrite"],
        ),
        # An article starts a noun phrase, not a complement.
        (
            "fr",
            "Les hommes homos arrivent.",
            "homos",
            ["des personnes de même genre", "de même genre"],
            ["rewrite", "fits"],
        ),
        # An adverb takes no ending but cannot stand before a noun.
        (
            "de",
            "Wir suchen einen direkten Menschen.",
            "direkten",
            ["geradeheraus", "klaren"],
            ["rewrite", "fits"],
        ),
        # The finding includes its article; the adjective comes before the
        # noun.
        (
            "fr",
            "Une jeune femme arrive.",
            "Une jeune",
            ["Une novice", "Une qui a peu d'expérience"],
            ["fits", "rewrite"],
        ),
        # An English phrase before a noun does not read right; adverbs do.
        (
            "en",
            "We hire autonomous engineers.",
            "autonomous",
            ["free of external control", "highly independent", "independent"],
            ["rewrite", "fits", "fits"],
        ),
        # A comma joins adjectives too.
        (
            "de",
            "Sie ist eine sehr zielorientierte Mitarbeiterin.",
            "zielorientierte",
            ["fokussiert, lösungsorientierte", "fokussierte, lösungsorientierte"],
            ["rewrite", "fits"],
        ),
        # An alternative without words is not judged.
        ("de", "Das Team ist zielorientiert.", "zielorientiert", [""], [None]),
        # A finding of more than the adjective is replaced as a phrase.
        ("de", "Sehr geehrte Kollegen", "Sehr geehrte", ["Guten Tag"], [None]),
        # A French adjective in the plural needs a plural alternative, and a
        # relative clause or a phrase before the noun does not fit.
        (
            "fr",
            "Les candidats sont confiants.",
            "confiants",
            ["calmes", "calme", "à l'aise", "ayant confiance", "qui a confiance"],
            ["fits", "rewrite", "fits", "rewrite", "rewrite"],
        ),
        (
            "fr",
            "Elle est une jeune femme.",
            "jeune",
            ["novice", "qui a peu d'expérience"],
            ["fits", "rewrite"],
        ),
    ],
)
def test_the_verdict_of_an_adjective_alternative(lang, text, flagged, lemmas, expected):
    import asyncio

    from app.models import Alternative, LangType
    from app.sentence_fit import judge_alternatives

    alternatives = [Alternative(lemma, lemma.split()) for lemma in lemmas]
    start = text.index(flagged)
    with TestClient(app):
        context = app.state.context
        doc = context.model.fetch_tokens(LangType(lang), text)
        verdicts = asyncio.run(
            judge_alternatives(
                LangType(lang),
                doc,
                start,
                start + len(flagged),
                alternatives,
                context.rule_check.alternative_features,
            )
        )
    assert [verdict and str(verdict.fit) for verdict in verdicts] == expected


@pytest.mark.parametrize(
    "lang, text, flagged, expected, wrong",
    [
        # Words that never change, and must not become a slur ("transe").
        ("de", "Sie ist eine transsexuelle Frau.", "transsexuelle", "trans", "transe"),
        (
            "de",
            "Wir begrüßen transsexuelle Menschen.",
            "transsexuelle",
            "transgender",
            "transgendere",
        ),
        ("fr", "Elle est transsexuelle.", "transsexuelle", "trans", "transe"),
        (
            "fr",
            "Les femmes transsexuelles sont bienvenues.",
            "transsexuelles",
            "trans",
            "transes",
        ),
        # A German adjective ending in a vowel other than "e" declines.
        (
            "de",
            "Wir bauen eine behindertengerechte Toilette.",
            "behindertengerechte",
            "barrierefreie",
            "barrierefrei",
        ),
        # A capitalised adjective declines too ("Schwarze").
        ("de", "Wir begrüßen farbige Menschen.", "farbige", "Schwarze", "Schwarz"),
        # Verbs among the alternatives of a French adjective keep their form.
        (
            "fr",
            "Ils sont passionnés par le projet.",
            "passionnés",
            "engager",
            "engagers",
        ),
        # A finding of several words keeps its alternatives as they are.
        ("fr", "Chers Messieurs, merci.", "Chers Messieurs", "Bonjour", "Bonjours"),
    ],
)
def test_a_word_that_never_changes_keeps_its_form(
    set_redis, lang, text, flagged, expected, wrong  # noqa: F811
):
    alternatives = texts(alternatives_for(text, flagged, lang))
    assert expected in alternatives
    assert wrong not in alternatives


@pytest.mark.parametrize(
    "word, feminine, plural, expected",
    [
        ("urgent", True, False, "urgente"),
        ("handicapé", True, True, "handicapées"),
        ("positif", True, False, "positive"),
        ("central", False, True, "centraux"),
        # Only endings with a regular feminine change; the rest stay.
        ("trans", True, True, "trans"),
        ("gay", True, False, "gay"),
        ("enfant", True, False, "enfant"),
        ("oui", True, False, "oui"),
        ("précisément", True, True, "précisément"),
        ("très", True, False, "très"),
        ("long", True, False, "long"),
        ("public", True, False, "public"),
        ("gros", True, False, "gros"),
        ("fou", True, False, "fou"),
        ("gentil", True, False, "gentil"),
        ("leader", True, False, "leader"),
        # Verbs and nouns among the alternatives keep their form.
        ("engager", False, True, "engager"),
        ("étudier", True, False, "étudier"),
        ("soutien", True, False, "soutien"),
        # Irregular or invariable.
        ("vieux", True, False, "vieux"),
        ("malin", True, False, "malin"),
        ("bi", True, True, "bi"),
        ("inter", True, True, "inter"),
        ("", True, True, ""),
    ],
)
def test_agree_french_adjective(word, feminine, plural, expected):
    from app.adjectives import agree_french_adjective

    assert agree_french_adjective(word, feminine, plural) == expected
