"""`/v2.4/check` gives each checked alternative a `sentence_fit`: "fits" when
it fits the sentence as it is, "rewrite" when a word outside the finding no
longer agrees with it and only a rewrite can fix that (app/sentence_fit.py)."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app, context
from app.models import Alternative, LangType, LlmAccessType
from tests.test_api import (  # noqa: F401  (fixtures)
    llm_access,
    set_redis,
    standalone_settings,
)


def check(text: str, client: TestClient | None = None) -> list[dict]:
    if client is None:
        with TestClient(app) as client:
            return check(text, client)
    response = client.post(
        "/v2.4/check",
        json={"text": text},
        headers={"X-TESTING-AUTH": "default@gmail.com"},
    )
    assert response.status_code == 200
    return response.json()["results"]


def result_for(text: str, flagged: str, client: TestClient | None = None) -> dict:
    for result in check(text, client):
        if text[result["start"] : result["end"]] == flagged:
            return result
    raise AssertionError(f"{flagged!r} not flagged in {text!r}")


def alternatives_for(
    text: str, flagged: str, client: TestClient | None = None
) -> dict[str, dict]:
    return {
        alternative["text"]: alternative
        for alternative in result_for(text, flagged, client)["alternatives"]
    }


def needing_rephrase(alternatives: dict[str, dict]) -> set[str]:
    return {
        text
        for text, alternative in alternatives.items()
        if alternative.get("sentence_fit") == "rewrite"
    }


def unchecked(result: dict) -> bool:
    return not any(
        "sentence_fit" in alternative for alternative in result["alternatives"]
    )


def checked(result: dict) -> list[dict]:
    """The alternatives the check judges: all but removals and inspirations."""
    judged = [
        alternative
        for alternative in result["alternatives"]
        if not alternative.get("inspiration") and not alternative.get("remove")
    ]
    assert judged and all("sentence_fit" in alternative for alternative in judged)
    return judged


def judge(text: str, flagged: str, lemmas: list[str]):
    from app.sentence_fit import judge_alternatives

    alternatives = [Alternative(lemma, lemma.split()) for lemma in lemmas]
    start = text.index(flagged)
    with TestClient(app):
        context = app.state.context
        doc = context.model.fetch_tokens(LangType.DE, text)
        return asyncio.run(
            judge_alternatives(
                LangType.DE,
                doc,
                start,
                start + len(flagged),
                alternatives,
                context.rule_check.alternative_features,
            )
        )


def sites_of(verdict) -> list[tuple[str, str]]:
    return [(site.token.text, str(site.role)) for site in verdict.sites]


def test_a_plural_alternative_for_a_subject_needs_a_rewrite(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    plural, singular = judge(
        "Der Herr des Hauses entscheidet.", "Der Herr", ["Alle", "Der höfliche Mensch"]
    )
    assert plural.fit == Fit.REWRITE
    assert sites_of(plural) == [("entscheidet", "verb")]
    assert singular.fit == Fit.FITS


def test_a_feminine_alternative_disagrees_with_the_article_and_adjective(
    set_redis,
):  # noqa: F811
    # The rules repair both (tests/test_sentence_fit_edit.py).
    alternatives = alternatives_for("Wir suchen einen erfahrenen Fachmann.", "Fachmann")
    assert alternatives["Fachkraft"]["sentence_fit"] == "edit"
    assert alternatives["Fachperson"]["sentence_fit"] == "edit"


def test_a_feminine_alternative_before_a_relative_clause_needs_a_rewrite(
    set_redis,
):  # noqa: F811
    from app.sentence_fit import Fit

    [verdict] = judge(
        "Wir suchen einen Herrn, der das Projekt leitet.",
        "einen Herrn",
        ["eine Erwachsene"],
    )
    assert verdict.fit == Fit.REWRITE
    assert sites_of(verdict) == [("der", "relative_pronoun")]


def test_a_pair_disagrees_with_the_relative_pronoun_only(set_redis):  # noqa: F811
    alternatives = alternatives_for(
        "Wir suchen einen Herrn, der das Projekt leitet.", "einen Herrn"
    )
    assert alternatives["eine*n Erwachsene*n"]["sentence_fit"] == "rewrite"
    assert all(
        alternatives[text]["sentence_fit"] == "fits"
        for text in alternatives
        if "Menschen" in text
    )


def test_a_collective_noun_for_a_plural_takes_a_singular_verb(
    set_redis,
):  # noqa: F811
    alternatives = alternatives_for("Die Mitarbeiter entscheiden heute.", "Mitarbeiter")
    # "Die Mitarbeiterschaft entscheidet" (app/agreement/german.py).
    assert alternatives["Mitarbeiterschaft"]["sentence_fit"] == "edit"
    assert alternatives["Mitarbeiterschaft"]["edit"]["text"] == (
        "Mitarbeiterschaft entscheidet"
    )
    assert alternatives["Mitarbeiter*innen"]["sentence_fit"] == "fits"


def test_a_noun_declined_like_an_adjective_takes_the_ending_for_the_article(
    set_redis,
):  # noqa: F811
    # After "die" the plural is "Mitarbeitenden", without an article
    # "Mitarbeitende" (#1380).
    after_article = alternatives_for("Die Mitarbeiter entscheiden heute.", "Mitarbeiter")
    assert after_article["Mitarbeitenden"]["sentence_fit"] == "fits"
    without_article = alternatives_for("Wir suchen Mitarbeiter.", "Mitarbeiter")
    assert without_article["Mitarbeitende"]["sentence_fit"] == "fits"


def test_an_english_collective_noun_has_no_number_of_its_own(set_redis):  # noqa: F811
    from app.sentence_fit import Features

    # The English noun table lists "police" as a singular, but "The police is
    # here" is wrong. The rule data does not mark "police" as collective yet
    # (witty-works/rule-editor#198), so the flag is set here.
    police = Alternative("police", ["police"])
    police.is_collective_noun = True
    with TestClient(app):
        features = app.state.context.rule_check.alternative_features
        result = asyncio.run(features.of(LangType.EN, police, Features(None, "Sing")))
    assert result.number is None


def test_a_finding_without_agreeing_words_fits(set_redis):  # noqa: F811
    result = result_for("Wir danken dem Herrn.", "dem Herrn")
    assert all(alternative["sentence_fit"] == "fits" for alternative in checked(result))
    assert "fit_checked" not in result


def test_a_pronoun_alternative_takes_the_case_of_the_noun(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    # "Wir danken Alle": the dative is "allen".
    [dative] = judge("Wir danken dem Herrn.", "dem Herrn", ["Alle"])
    assert dative.fit == Fit.REWRITE
    assert sites_of(dative) == [("Herrn", "case")]
    # "We hired they": the object form is "them".
    alternatives = alternatives_for(
        "We hired a businessman yesterday.", "a businessman"
    )
    assert alternatives["they"]["sentence_fit"] == "rewrite"
    assert alternatives["an entrepreneur"]["sentence_fit"] == "fits"


def test_equal_unknown_features_do_not_fit(set_redis):  # noqa: F811
    from app.sentence_fit import Features, Fit, Role, Site, assess

    with TestClient(app):
        doc = app.state.context.model.fetch_tokens(LangType.DE, "Der Herr kommt.")
    unknown = Features(None, None)
    verdict = asyncio.run(
        assess(LangType.DE, [Site(doc[2], Role.VERB)], unknown, unknown)
    )
    assert verdict.fit == Fit.REWRITE


def test_a_duplicate_keeps_rewrite(set_redis):  # noqa: F811
    from types import SimpleNamespace

    from app.models import ResultOut
    from app.sentence_fit import Fit, Verdict

    alternatives = [Alternative("Alle", ["Alle"]), Alternative("Alle", ["Alle"])]
    _, _, cleaned, _ = ResultOut.clean_alternatives(
        SimpleNamespace(lang=LangType.DE),
        "Der Herr",
        "gender-orientation",
        0,
        False,
        alternatives,
        5,
        [Verdict(Fit.REWRITE), Verdict(Fit.FITS)],
    )
    assert [alternative.sentence_fit for alternative in cleaned] == ["rewrite"]


def test_a_french_plural_article_makes_the_alternative_plural(set_redis):  # noqa: F811
    alternatives = alternatives_for("Le directeur a décidé.", "Le directeur")
    # The verb follows the plural (app/agreement/french.py).
    assert alternatives["Les responsables"]["sentence_fit"] == "edit"
    assert alternatives["Les responsables"]["edit"]["text"] == "Les responsables ont"
    assert alternatives["La direction"]["sentence_fit"] == "fits"


def test_a_french_predicate_follows_the_gender(set_redis):  # noqa: F811
    alternatives = alternatives_for("Le directeur est content.", "Le directeur")
    assert alternatives["La direction"]["sentence_fit"] == "edit"
    assert alternatives["La direction"]["edit"]["text"] == "La direction est contente"
    # A plural that names no gender: the predicate takes both, in the
    # user's format (the default here).
    assert alternatives["Les responsables"]["sentence_fit"] == "edit"
    assert (
        alternatives["Les responsables"]["edit"]["text"]
        == "Les responsables sont content·es"
    )


def test_english_they_takes_a_plural_verb(set_redis):  # noqa: F811
    alternatives = alternatives_for(
        "The chairman decides, and he signs the letters.", "chairman"
    )
    # The rules could make both verbs plural (app/agreement/english.py), but
    # "he signs" is a finding of its own ("they sign"), which the edit would
    # reach into.
    assert alternatives["they"]["sentence_fit"] == "rewrite"


def test_an_extended_span_still_finds_its_head(set_redis):  # noqa: F811
    # The finding is "Herrn", the span grows to take in its article.
    result = result_for(
        "Wir suchen einen Herrn, der das Projekt leitet.", "einen Herrn"
    )
    assert checked(result)


def test_findings_from_other_checks_are_not_checked(set_redis):  # noqa: F811
    # French doublets come from their own check, which judges no alternatives.
    result = result_for(
        "Le directeur ou la directrice décide.", "Le directeur ou la directrice"
    )
    assert unchecked(result)


def test_a_verb_finding_is_not_checked(set_redis):  # noqa: F811
    result = result_for("Wir suchen einen Herrn, der das Projekt leitet.", "leitet")
    assert unchecked(result)


def test_the_check_can_be_switched_off(set_redis, monkeypatch):  # noqa: F811
    text = "Le directeur est content."
    with TestClient(app) as client:
        assert needing_rephrase(alternatives_for(text, "Le directeur", client))
        monkeypatch.setattr(app.state.context.settings, "sentence_fit_check", False)
        result = result_for(text, "Le directeur", client)
    assert unchecked(result)


@pytest.mark.parametrize(
    "lang, lemma, expected",
    [
        ("de", "Alle", "Plur"),
        ("de", "Der alle", "Plur"),
        ("de", "Mitarbeiterinnen und Mitarbeiter", "Plur"),
        ("de", "Mitarbeiterschaft", "Sing"),
        ("fr", "Les responsables", "Plur"),
        ("en", "they", "Plur"),
        ("en", "team members", "Plur"),
        ("en", "chairperson", "Sing"),
    ],
)
def test_the_number_of_an_alternative(set_redis, lang, lemma, expected):  # noqa: F811
    from app.sentence_fit import Features

    with TestClient(app):
        features = app.state.context.rule_check.alternative_features
        result = asyncio.run(
            features.of(
                LangType(lang),
                Alternative(lemma, lemma.split()),
                Features(None, "Sing"),
            )
        )
    assert result.number == expected


def lehrer_alternatives(config: dict | None = None) -> dict[str, dict]:
    body: dict = {"text": "Er ist ein guter Lehrer."}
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
        if result["text"] == "Lehrer":
            return {
                alternative["text"]: alternative
                for alternative in result["alternatives"]
            }
    raise AssertionError("Lehrer not flagged")


@pytest.fixture
def unfixed_as_inspiration(monkeypatch):
    monkeypatch.setattr(context.settings, "unfixed_alternatives_as_inspiration", True)


def test_without_llm_an_unfixable_alternative_is_an_inspiration(
    set_redis, unfixed_as_inspiration  # noqa: F811
):
    # "ein guter Lehrer*in": only a rewrite makes it fit, and without LLM
    # alternatives nothing will rewrite it.
    alternative = lehrer_alternatives()["Lehrer*in"]
    assert alternative["inspiration"] is True
    assert alternative["context"].startswith("💡")
    # Kept, so a client can tell it from an inspiration in the rule data.
    assert alternative["sentence_fit"] == "rewrite"


def test_with_llm_alternatives_it_stays_a_suggestion(
    set_redis, unfixed_as_inspiration, llm_access, standalone_settings  # noqa: F811
):
    llm_access(LlmAccessType.EVERYONE)
    alternative = lehrer_alternatives({"llm_alternatives": True})["Lehrer*in"]
    assert alternative["sentence_fit"] == "rewrite"
    assert "inspiration" not in alternative


def test_an_alternative_that_fits_or_is_edited_stays_a_suggestion(
    set_redis, unfixed_as_inspiration  # noqa: F811
):
    alternative = lehrer_alternatives()["Lehrkraft"]
    assert alternative["sentence_fit"] == "edit"
    assert "inspiration" not in alternative


def test_unfixed_alternatives_stay_suggestions_by_default(set_redis):  # noqa: F811
    alternative = lehrer_alternatives()["Lehrer*in"]
    assert alternative["sentence_fit"] == "rewrite"
    assert "inspiration" not in alternative


def test_an_inspiration_is_not_applied_by_the_gender_format_switch(
    set_redis, unfixed_as_inspiration  # noqa: F811
):
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={"text": "Er ist ein guter Lehrer."},
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
    [lehrer] = [r for r in response.json()["results"] if r["text"] == "Lehrer"]
    # Its only inclusive alternative is now an inspiration.
    assert lehrer["alternatives"][0]["inspiration"] is True
    assert lehrer.get("bulk") is None


def test_as_inspirations_leaves_the_rules_alternatives_alone():
    # A rule's alternatives may be shared between requests.
    from app.rule_check import as_inspirations
    from app.sentence_fit import Fit, Verdict

    fits, rewrite = Alternative("Lehrkraft"), Alternative("Lehrer*in")
    converted, verdicts = as_inspirations(
        [fits, rewrite], [Verdict(Fit.FITS), Verdict(Fit.REWRITE)]
    )
    assert converted[0] is fits
    assert converted[1].is_inspiration and converted[1] is not rewrite
    assert not rewrite.is_inspiration
    assert [verdict.fit for verdict in verdicts] == [Fit.FITS, Fit.REWRITE]


def test_a_duplicate_does_not_give_an_inspiration_a_verdict():
    from types import SimpleNamespace

    from app.models import ResultOut
    from app.sentence_fit import Fit, Verdict

    suggestion = Alternative("Lehrkraft")
    inspiration = Alternative("Lehrkraft")
    inspiration.is_inspiration = True
    _, _, cleaned, _ = ResultOut.clean_alternatives(
        SimpleNamespace(lang=LangType.DE),
        "Lehrer",
        "gender-orientation",
        0,
        False,
        [suggestion, inspiration],
        None,
        [Verdict(Fit.FITS), None],
        full_text="Der Lehrer kam.",
    )
    [lehrkraft] = cleaned
    assert lehrkraft.inspiration is None
    assert lehrkraft.sentence_fit == "fits"


def test_an_english_alternative_of_unknown_number_is_not_a_fit():
    # "techies" is in neither the noun table nor the lexicon, so its number
    # is unknown: "The techies is here" must not pass as fitting.
    from app.sentence_fit import Fit, judge_alternatives

    text = "The guy is here."
    start = text.index("guy")
    with TestClient(app):
        context = app.state.context
        doc = context.model.fetch_tokens(LangType.EN, text)
        verdicts = asyncio.run(
            judge_alternatives(
                LangType.EN,
                doc,
                start,
                start + len("guy"),
                [Alternative("techies", ["techies"])],
                context.rule_check.alternative_features,
            )
        )
    assert verdicts[0].fit == Fit.REWRITE


def test_an_english_acronym_alternative_has_its_number():
    # "MVP" is singular: "You are our minimum viable product (MVP)" fits.
    from app.sentence_fit import Fit, judge_alternatives

    text = "You are our MVP."
    start = text.index("MVP")
    with TestClient(app):
        context = app.state.context
        doc = context.model.fetch_tokens(LangType.EN, text)
        verdicts = asyncio.run(
            judge_alternatives(
                LangType.EN,
                doc,
                start,
                start + len("MVP"),
                [
                    Alternative(
                        "minimum viable product (MVP)",
                        ["minimum", "viable", "product", "(MVP)"],
                    )
                ],
                context.rule_check.alternative_features,
            )
        )
    assert verdicts[0].fit == Fit.FITS


def test_an_english_table_noun_of_either_number_keeps_its_verdict():
    # "personnel" is in the noun table with the same form for both numbers;
    # like before, it takes the number of the noun it replaces.
    from app.sentence_fit import Fit, judge_alternatives

    text = "The workmen are here."
    start = text.index("workmen")
    with TestClient(app):
        context = app.state.context
        doc = context.model.fetch_tokens(LangType.EN, text)
        verdicts = asyncio.run(
            judge_alternatives(
                LangType.EN,
                doc,
                start,
                start + len("workmen"),
                [Alternative("personnel", ["personnel"])],
                context.rule_check.alternative_features,
            )
        )
    assert verdicts[0].fit == Fit.FITS


def test_an_alternative_that_cannot_take_the_comparison_is_an_inspiration(
    set_redis,  # noqa: F811
):
    # "the queerest person": the data has no superlative of "LGBTIQA+", and
    # "the LGBTIQA+ person" is no superlative; only a rewrite fits.
    alternatives = alternatives_for("She is the queerest person I know.", "queerest")
    uninflected = [a for text, a in alternatives.items() if text.lower() == "lgbtiqa+"]
    assert uninflected, alternatives
    assert all(a.get("inspiration") is True for a in uninflected)
