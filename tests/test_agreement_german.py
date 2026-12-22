"""German verbs and pronouns outside a finding that the rules change so that
they agree with the alternative (app/agreement/german.py)."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import Alternative, LangType
from app.sentence_fit import Fit
from tests.test_api import set_redis  # noqa: F401  (fixture)

# The verdicts rest on how the German model parses each sentence.
pytestmark = pytest.mark.model_dependent


def judge(text: str, flagged: str, alternative: str):
    """The verdict for ``alternative`` replacing ``flagged`` in ``text``,
    and its changes as {original word: new form}."""
    from app.sentence_fit import judge_alternatives

    start = text.index(flagged)
    with TestClient(app):
        context = app.state.context
        doc = context.model.fetch_tokens(LangType.DE, text)
        [verdict] = asyncio.run(
            judge_alternatives(
                LangType.DE,
                doc,
                start,
                start + len(flagged),
                [Alternative(alternative, alternative.split())],
                context.rule_check.alternative_features,
                context.rule_check.inflectors[LangType.DE],
            )
        )
    changes = {
        text[change_start:change_end]: form
        for (change_start, change_end), form in verdict.replacements.items()
    }
    return verdict.fit, changes


@pytest.mark.parametrize(
    "text, flagged, alternative, changes",
    [
        # A plural: the present takes the infinitive's form.
        (
            "Der Chef kommt heute.",
            "Chef",
            "Führungskräfte",
            {"Der": "Die", "kommt": "kommen"},
        ),
        (
            "Der Chef ist zufrieden.",
            "Chef",
            "Führungskräfte",
            {"Der": "Die", "ist": "sind"},
        ),
        # The past adds "-en" or "-n".
        (
            "Der Chef entschied schnell.",
            "Chef",
            "Führungskräfte",
            {"Der": "Die", "entschied": "entschieden"},
        ),
        # A singular: regular where the stem vowel cannot change.
        (
            "Die Mitarbeiter entscheiden heute.",
            "Mitarbeiter",
            "Belegschaft",
            {"entscheiden": "entscheidet"},
        ),
        (
            "Die Mitarbeiter haben entschieden.",
            "Mitarbeiter",
            "Belegschaft",
            {"haben": "hat"},
        ),
        # A weak past back to the singular.
        (
            "Die Mitarbeiter sagten nichts.",
            "Mitarbeiter",
            "Belegschaft",
            {"sagten": "sagte"},
        ),
        # A relative pronoun takes the alternative's gender.
        (
            "Wir suchen einen Lehrer, der das Team leitet.",
            "Lehrer",
            "Lehrkraft",
            {"einen": "eine", "der": "die"},
        ),
        # "-chn", "-eln" and "-ern" stems, "sind", the closed list and the
        # weak "-eten" past.
        (
            "Die Chefs zeichnen ein Bild.",
            "Chefs",
            "Leitung",
            {"zeichnen": "zeichnet"},
        ),
        (
            "Die Chefs sammeln Ideen.",
            "Chefs",
            "Leitung",
            {"sammeln": "sammelt"},
        ),
        (
            "Die Kunden sind zufrieden.",
            "Kunden",
            "Kundschaft",
            {"sind": "ist"},
        ),
        (
            "Die Chefs können kommen.",
            "Chefs",
            "Leitung",
            {"können": "kann"},
        ),
        (
            "Die Mitarbeiter arbeiteten viel.",
            "Mitarbeiter",
            "Belegschaft",
            {"arbeiteten": "arbeitete"},
        ),
        # The past from the verb table.
        (
            "Die Chefs leiteten das Team.",
            "Chefs",
            "Leitung",
            {"leiteten": "leitete"},
        ),
        # A relative pronoun in the dative.
        (
            "Wir danken dem Kunden, dem wir vertrauen.",
            "Kunden",
            "Kundschaft",
            {"dem": "der"},
        ),
        # "sein" suits a neuter as well as a masculine.
        (
            "Der Mitarbeiter kommt mit seinem Hund.",
            "Mitarbeiter",
            "Personal",
            {"Der": "Das"},
        ),
        # Pronouns that cannot be the noun: formal "Sie", an object in its
        # own clause, "es" for a masculine noun.
        (
            "Der Chef ruft Sie morgen an.",
            "Chef",
            "Leitung",
            {"Der": "Die"},
        ),
        ("Der Chef hilft ihm.", "Chef", "Leitung", {"Der": "Die"}),
        (
            "Der Chef findet es gut.",
            "Chef",
            "Leitung",
            {"Der": "Die"},
        ),
        # A predicate in another clause, an object pronoun of a perfect or a
        # modal, "-eien", an "h" that lengthens, formal "Sie" for a plural,
        # and the verb table for a stem vowel that changes ("nimmt").
        (
            "Der Chef sagt, das ist ein Problem.",
            "Chef",
            "Leitung",
            {"Der": "Die"},
        ),
        (
            "Der Chef hat ihn gestern getroffen.",
            "Chef",
            "Leitung",
            {"Der": "Die"},
        ),
        ("Die Chefs schreien laut.", "Chefs", "Leitung", {"schreien": "schreit"}),
        ("Die Chefs wohnen in Bern.", "Chefs", "Leitung", {"wohnen": "wohnt"}),
        (
            "Die Chefin ruft Sie morgen an.",
            "Chefin",
            "Führungskräfte",
            {"ruft": "rufen"},
        ),
        (
            "Die Chefs nehmen das Buch.",
            "Chefs",
            "Leitung",
            {"nehmen": "nimmt"},
        ),
        # A relative pronoun the parse hangs off the next noun: its verb
        # still follows.
        (
            "Wir suchen einen Mitarbeiter, der Erfahrung mitbringt.",
            "Mitarbeiter",
            "Fachkräfte",
            {"einen": "", "der": "die", "mitbringt": "mitbringen"},
        ),
        # Forms the rules cannot derive, from German Wiktionary: a stem
        # vowel that changes ("erhält"), a strong past ("kam"), and verbs
        # the rules get wrong ("knit", "erlöscht").
        (
            "Die Kunden erhalten eine Rechnung.",
            "Kunden",
            "Kundschaft",
            {"erhalten": "erhält"},
        ),
        (
            "Der Chef gibt nach.",
            "Chef",
            "Führungskräfte",
            {"Der": "Die", "gibt": "geben"},
        ),
        ("Die Mitarbeiter kamen spät.", "Mitarbeiter", "Belegschaft", {"kamen": "kam"}),
        ("Die Chefs knien nieder.", "Chefs", "Leitung", {"knien": "kniet"}),
        ("Die Chefs erlöschen.", "Chefs", "Leitung", {"erlöschen": "erlischt"}),
        # "er" in a coordinated clause.
        (
            "Der Chef kommt, und er bleibt.",
            "Chef",
            "Leitung",
            {"Der": "Die", "er": "sie"},
        ),
    ],
)
def test_german_edits(set_redis, text, flagged, alternative, changes):  # noqa: F811
    fit, made = judge(text, flagged, alternative)
    assert fit == Fit.EDIT
    assert made == changes


@pytest.mark.parametrize(
    "text, flagged, alternative",
    [
        # A noun predicate keeps the old number ("sind Ingenieur").
        ("Der Chef ist Ingenieur.", "Chef", "Führungskräfte"),
        # A pronoun or possessive the rules do not follow.
        ("Der Chef sagt, dass er kommt.", "Chef", "Leitung"),
        ("Der Chef kommt mit seinem Hund.", "Chef", "Leitung"),
        # A verb the model reads as a participle ("unterrichtet").
        (
            "Wir suchen einen Lehrer, der Mathematik unterrichtet.",
            "Lehrer",
            "Lehrkraft",
        ),
        # An alternative with a clause of its own would need a comma before
        # the verb.
        (
            "Die Frau schließt sich an.",
            "Frau",
            "Alle, die diskriminiert werden",
        ),
        # A complement after "als" or a pronoun predicate keeps the number.
        ("Der Chef arbeitet als Ingenieur.", "Chef", "Führungskräfte"),
        ("Der Bewerber arbeitet als Projektleiter.", "Bewerber", "Person"),
        ("Der Chef ist einer von uns.", "Chef", "Führungskräfte"),
        # The Konjunktiv is left alone.
        ("Die Chefs würden kommen.", "Chefs", "Leitung"),
        # A subject "sie" in another clause keeps its verb's number.
        ("Die Chefs kommen, und sie bleiben.", "Chefs", "Leitung"),
        ("Die Chefs sagen, dass sie kommen.", "Chefs", "Leitung"),
        ("Die Chefin sagt, dass sie kommt.", "Chefin", "Führungskräfte"),
        # A relative clause that belongs to the noun after the flagged one.
        ("Der Chef der Firmen, die wachsen, ist zufrieden.", "Chef", "Team"),
        ("Die Chefin der Firma, die wächst, ist zufrieden.", "Chefin", "Team"),
        # An object pronoun in a "dass" clause may be the noun.
        (
            "Die Kunden erwarten, dass wir ihnen schnell antworten.",
            "Kunden",
            "Kundschaft",
        ),
        ("Der Kunde erwartet, dass man ihn ernst nimmt.", "Kunde", "Kundschaft"),
        # A noun predicate in the relative or coordinated clause.
        (
            "Wir suchen einen Mitarbeiter, der ein Teamplayer ist.",
            "Mitarbeiter",
            "Fachkräfte",
        ),
        ("Der Chef kommt und er ist ein Vorbild.", "Chef", "Führungskräfte"),
        # Words that need a plural ("alle", "beide", "zusammen", "einander").
        ("Die Mitarbeiter sind alle gekommen.", "Mitarbeiter", "Belegschaft"),
        ("Die Lehrer arbeiten zusammen.", "Lehrer", "Lehrkraft"),
        ("Die Lehrer helfen einander.", "Lehrer", "Lehrkraft"),
        ("Die Lehrer lernen voneinander.", "Lehrer", "Person"),
        # Capitals.
        ("DER CHEF KOMMT MIT SEINEM HUND.", "CHEF", "Leitung"),
        # A pair needs both forms.
        ("Der Chef kommt, und er bleibt.", "Chef", "Chefin*Chef"),
    ],
)
def test_what_the_rules_leave_to_a_rewrite(
    set_redis, text, flagged, alternative  # noqa: F811
):
    fit, made = judge(text, flagged, alternative)
    assert fit == Fit.REWRITE
    assert made == {}


def test_a_pronoun_that_keeps_its_gender_needs_no_change(set_redis):  # noqa: F811
    # "seinem" still fits a masculine alternative.
    fit, made = judge("Der Chef kommt mit seinem Hund.", "Chef", "Leiter")
    assert fit == Fit.FITS
    assert made == {}


@pytest.mark.parametrize(
    "text, flagged, alternative",
    [
        # In the plural a pronoun does not change with the gender.
        ("Die Chefs lieben ihre Arbeit.", "Chefs", "Führungskräfte"),
    ],
)
def test_a_pronoun_whose_form_suits_the_alternative_fits(
    set_redis, text, flagged, alternative  # noqa: F811
):
    fit, made = judge(text, flagged, alternative)
    assert fit == Fit.FITS
    assert made == {}
