"""The words that have to agree with a flagged noun, found by following named
dependency relations from it (app/sentence_fit.py)."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import LangType


@pytest.fixture(scope="module")
def model():
    with TestClient(app):
        yield app.state.context.model


def sites(model, lang: str, sentence: str, flagged: str) -> list[tuple[str, str]]:
    from app.sentence_fit import collect_sites, span_head

    doc = model.fetch_tokens(LangType(lang), sentence)
    start = sentence.index(flagged)
    head = span_head(doc, start, start + len(flagged))
    assert head is not None, f"no noun head for {flagged!r}"
    span = doc.char_span(start, start + len(flagged), alignment_mode="expand")
    return [
        (site.token.text, str(site.role))
        for site in collect_sites(LangType(lang), head, range(span.start, span.end))
    ]


@pytest.mark.parametrize(
    "lang, sentence, flagged, expected",
    [
        (
            "de",
            "Der Herr des Hauses entscheidet.",
            "Der Herr",
            [("entscheidet", "verb")],
        ),
        (
            "de",
            "Der Herr kommt und bleibt.",
            "Der Herr",
            [("kommt", "verb"), ("bleibt", "verb")],
        ),
        (
            "de",
            "Wir suchen einen erfahrenen Fachmann.",
            "Fachmann",
            [("einen", "determiner"), ("erfahrenen", "adjective")],
        ),
        (
            "de",
            "Wir suchen einen Herrn, der das Projekt leitet.",
            "einen Herrn",
            [("der", "relative_pronoun"), ("leitet", "relative_verb")],
        ),
        # "lieber" hangs off "Kollege" as a modifier (mo), not as nk.
        (
            "de",
            "Liebe Kollegin, lieber Kollege.",
            "Kollege",
            [("lieber", "adjective")],
        ),
        # "der" is tagged PDS here, but carries PronType=Rel.
        (
            "de",
            "Ich sehe den Herrn, der kommt.",
            "den Herrn",
            [("der", "relative_pronoun"), ("kommt", "relative_verb")],
        ),
        # "dessen" hangs off "Firma", one level below the clause verb.
        (
            "de",
            "Wir kennen einen Herrn, dessen Firma wächst.",
            "einen Herrn",
            [("dessen", "relative_pronoun")],
        ),
        (
            "de",
            "Der Herr kommt, und er bleibt.",
            "Der Herr",
            [("kommt", "verb"), ("er", "pronoun"), ("bleibt", "pronoun_verb")],
        ),
        (
            "en",
            "The chairman decides, and he signs the letters.",
            "The chairman",
            [("decides", "verb"), ("he", "pronoun"), ("signs", "pronoun_verb")],
        ),
        (
            "en",
            "We need a salesman who knows the clients.",
            "a salesman",
            [("who", "relative_pronoun"), ("knows", "relative_verb")],
        ),
        # The French model parses "est content" as a passive.
        (
            "fr",
            "Le directeur est content.",
            "Le directeur",
            [("est", "verb"), ("content", "predicate")],
        ),
        ("fr", "Le directeur a décidé.", "Le directeur", [("a", "verb")]),
        # A participle after "être" agrees, whatever the auxiliary's relation.
        (
            "fr",
            "Le directeur s'est trompé.",
            "Le directeur",
            [("est", "verb"), ("trompé", "predicate")],
        ),
        (
            "fr",
            "Les directeurs, qui sont venus, partent.",
            "Les directeurs",
            [
                ("qui", "relative_pronoun"),
                ("sont", "relative_verb"),
                ("venus", "predicate"),
                ("partent", "verb"),
            ],
        ),
        (
            "fr",
            "Le directeur, qui est content, part.",
            "Le directeur",
            [
                ("qui", "relative_pronoun"),
                ("est", "relative_verb"),
                ("content", "predicate"),
            ],
        ),
        # The model parses these predicates as nouns.
        (
            "fr",
            "Les directeurs sont partis hier.",
            "Les directeurs",
            [("sont", "verb"), ("partis", "predicate")],
        ),
        (
            "fr",
            "Les directeurs sont tous contents.",
            "Les directeurs",
            [("sont", "verb"), ("tous", "predicate"), ("contents", "predicate")],
        ),
        (
            "fr",
            "Les directeurs sont tous là.",
            "Les directeurs",
            [("sont", "verb"), ("tous", "predicate")],
        ),
        # A participle after "avoir" agrees with the object "que" before it.
        (
            "fr",
            "Les directeurs que nous avons vus arrivent.",
            "Les directeurs",
            [("que", "relative_pronoun"), ("vus", "predicate"), ("arrivent", "verb")],
        ),
        (
            "fr",
            "Le directeur semble content.",
            "Le directeur",
            [("semble", "verb"), ("content", "predicate")],
        ),
        (
            "fr",
            "Nous cherchons un directeur motivé.",
            "directeur",
            [("un", "determiner"), ("motivé", "adjective")],
        ),
    ],
)
def test_sites(model, lang, sentence, flagged, expected):
    assert sites(model, lang, sentence, flagged) == expected


def test_a_coordinated_subject_collects_no_verb(model):
    assert ("entscheiden", "verb") not in sites(
        model, "de", "Der Herr und die Dame entscheiden.", "Herr"
    )


def test_a_pronoun_in_a_nested_clause_is_a_reference(model):
    # Whether "er" is the man is not known: an alternative of another gender
    # keeps a rewrite.
    assert sites(
        model,
        "de",
        "Der Herr entscheidet, weil die Frau sagt, dass er kommt.",
        "Der Herr",
    ) == [("entscheidet", "verb"), ("er", "reference")]


def test_span_head_is_none_for_a_verb(model):
    from app.sentence_fit import span_head

    sentence = "Wir entscheiden morgen."
    doc = model.fetch_tokens(LangType.DE, sentence)
    assert span_head(doc, 4, 15) is None


def test_token_features_reads_the_morphology(model):
    from app.sentence_fit import Features, token_features

    doc = model.fetch_tokens(LangType.DE, "Der Herr kommt.")
    assert token_features(doc[1]) == Features("Masc", "Sing")
