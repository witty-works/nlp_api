"""An alternative that fits once the rules change words outside the finding
gets `sentence_fit: "edit"` and the change to the sentence in `edit`
(app/sentence_fit.py, app/agreement/)."""

import asyncio

from fastapi.testclient import TestClient

from app.main import app
from app.models import Alternative, LangType, ResultAlternative, ResultEdit, ResultOut
from tests.test_api import set_redis  # noqa: F401  (fixture)

AUTH = {"X-TESTING-AUTH": "default@gmail.com"}


def result_for(text: str, flagged: str) -> dict:
    with TestClient(app) as client:
        response = client.post("/v2.4/check", json={"text": text}, headers=AUTH)
    assert response.status_code == 200
    for result in response.json()["results"]:
        if text[result["start"] : result["end"]] == flagged:
            return result
    raise AssertionError(f"{flagged!r} not flagged in {text!r}")


def alternatives_for(text: str, flagged: str) -> dict[str, dict]:
    return {
        alternative["text"]: alternative
        for alternative in result_for(text, flagged)["alternatives"]
    }


def judge(text: str, flagged: str, lemmas: list[str]):
    from app.sentence_fit import judge_alternatives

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
                [Alternative(lemma, lemma.split()) for lemma in lemmas],
                context.rule_check.alternative_features,
                context.rule_check.inflectors[LangType.DE],
            )
        )


def test_an_article_and_adjective_outside_the_span_are_repaired(
    set_redis,
):  # noqa: F811
    text = "Wir suchen einen erfahrenen Fachmann."
    fachkraft = alternatives_for(text, "Fachmann")["Fachkraft"]
    assert fachkraft["sentence_fit"] == "edit"
    assert fachkraft["edit"] == {
        "start": text.index("einen"),
        "end": text.index("."),
        "text": "eine erfahrene Fachkraft",
    }


def test_a_plural_alternative_drops_the_indefinite_article(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    text = "Wir suchen einen erfahrenen Fachmann."
    [verdict] = judge(text, "Fachmann", ["Fachkräfte"])
    assert verdict.fit == Fit.EDIT
    assert sorted(verdict.replacements.items()) == [
        ((11, 16), ""),
        ((17, 27), "erfahrene"),
    ]


def test_a_neuter_alternative_takes_the_neuter_article(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    [verdict] = judge(
        "Wir suchen einen erfahrenen Fachmann.", "Fachmann", ["Fachpersonal"]
    )
    assert verdict.fit == Fit.EDIT
    assert sorted(verdict.replacements.values()) == ["ein", "erfahrenes"]


def test_text_alone_fits_has_no_edit(set_redis):  # noqa: F811
    alternatives = alternatives_for("Der Herr des Hauses entscheidet.", "Der Herr")
    mensch = alternatives["Der höfliche Mensch"]
    assert mensch["sentence_fit"] == "fits"
    assert "edit" not in mensch


def test_a_pair_still_needs_a_rewrite(set_redis):  # noqa: F811
    # The article of a pair depends on the gender format; left to the LLM.
    alternatives = alternatives_for("Wir suchen einen erfahrenen Fachmann.", "Fachmann")
    assert alternatives["Fachfrau*Fachmann"]["sentence_fit"] == "rewrite"
    assert "edit" not in alternatives["Fachfrau*Fachmann"]


def test_the_edit_keeps_the_capital_of_the_first_word(set_redis):  # noqa: F811
    text = "Einen erfahrenen Fachmann suchen wir."
    fachkraft = alternatives_for(text, "Fachmann")["Fachkraft"]
    assert fachkraft["edit"]["text"] == "Eine erfahrene Fachkraft"


def test_edit_offsets_after_an_emoji(set_redis):  # noqa: F811
    # "🎉" is two UTF-16 code units, like the finding's offsets.
    text = "🎉 Wir suchen einen erfahrenen Fachmann."
    with TestClient(app) as client:
        response = client.post("/v2.4/check", json={"text": text}, headers=AUTH)
    [result] = [r for r in response.json()["results"] if r["text"] == "Fachmann"]
    edit = {a["text"]: a for a in result["alternatives"]}["Fachkraft"]["edit"]
    assert edit["start"] == 14
    assert result["start"] - edit["start"] == len("einen erfahrenen ")


def test_compose_edit_copies_the_text_in_between():
    from app.sentence_fit import compose_edit

    assert compose_edit(
        "Der Herr des Hauses entscheidet.",
        0,
        8,
        "Alle",
        {(20, 31): "entscheiden"},
    ) == (0, 31, "Alle des Hauses entscheiden")


def test_an_edit_keeps_the_rest_of_a_word():
    from app.sentence_fit import compose_edit

    # A finding inside a word ("Fachmann" in "Fachmannschaft") replaces only
    # its own characters; the edit ends there and "schaft" stays.
    assert compose_edit(
        "eine Fachmannschaft", 5, 13, "Fachpersonen", {(0, 4): "ein"}
    ) == (0, 13, "ein Fachpersonen")


def test_a_removed_word_takes_its_space_along():
    from app.sentence_fit import compose_edit

    assert compose_edit(
        "Wir suchen einen erfahrenen Fachmann.",
        28,
        36,
        "Fachkräfte",
        {(11, 16): "", (17, 27): "erfahrene"},
    ) == (11, 36, "erfahrene Fachkräfte")


def test_an_edit_over_another_finding_becomes_a_rewrite():
    from app.sentence_fit import drop_overlapping_edits

    def result(start, end, alternatives):
        return ResultOut(
            text="x", text_id="x", start=start, end=end, alternatives=alternatives
        )

    edited = ResultAlternative(
        text="Fachkraft",
        sentence_fit="edit",
        edit=ResultEdit(start=11, end=36, text="eine erfahrene Fachkraft"),
    )
    kept = ResultAlternative(
        text="Kollegin",
        sentence_fit="edit",
        edit=ResultEdit(start=40, end=50, text="die Kollegin"),
    )
    results = [
        result(28, 36, [edited]),
        result(17, 27, []),  # "erfahrenen", flagged on its own
        result(46, 50, [kept]),
    ]
    drop_overlapping_edits(results)
    assert edited.sentence_fit == "rewrite" and edited.edit is None
    assert kept.sentence_fit == "edit" and kept.edit is not None


def test_languagetool_match_widens_to_the_edit(set_redis):  # noqa: F811
    text = "Wir suchen einen erfahrenen Fachmann."
    with TestClient(app) as client:
        response = client.post(
            "/lt/v2/check", data={"text": text, "language": "de-DE"}, headers=AUTH
        )
    assert response.status_code == 200
    [match] = [
        match
        for match in response.json()["matches"]
        if "Fachmann" in text[match["offset"] : match["offset"] + match["length"]]
    ]
    covered = text[match["offset"] : match["offset"] + match["length"]]
    assert covered == "einen erfahrenen Fachmann"
    values = [replacement["value"] for replacement in match["replacements"]]
    assert "eine erfahrene Fachkraft" in values
    # An alternative without an edit keeps the words in between as they are.
    assert "einen erfahrenen Fachfrau*Fachmann" in values


def test_a_repair_needs_the_noun_in_the_right_case(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    # "der" would become "des", but the genitive is "des Menschen": the rules
    # change only the words outside the finding.
    [verdict] = judge("Die Meinung der Frau zählt.", "Frau", ["Mensch"])
    assert verdict.fit == Fit.REWRITE


def test_a_feminine_noun_takes_every_case(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    [verdict] = judge("Er half den Schülern.", "Schülern", ["Schülerschaft"])
    assert verdict.fit == Fit.EDIT
    assert list(verdict.replacements.values()) == ["der"]


def test_an_alternative_of_several_words_is_not_repaired(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    # "des medizinisches Team": its own adjective and noun stay undeclined.
    [verdict] = judge("Die Meinung der Ärzte zählt.", "Ärzte", ["medizinisches Team"])
    assert verdict.fit == Fit.REWRITE


def test_an_adjective_after_a_fused_article_is_not_repaired(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    # "vom" holds the article: "vom ethischer Regel" is wrong, the sentence
    # needs "von der ethischen Regel".
    [verdict] = judge(
        "Es geht um die Einhaltung vom ethischen Prinzip.", "Prinzip", ["Regel"]
    )
    assert verdict.fit == Fit.REWRITE


def test_coordinated_adjectives_are_not_repaired(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    # "eine erfahrene und motivierten Fachkraft": the second keeps its ending.
    [verdict] = judge(
        "Wir suchen einen erfahrenen und motivierten Fachmann.",
        "Fachmann",
        ["Fachkraft"],
    )
    assert verdict.fit == Fit.REWRITE


def test_a_singular_for_a_bare_plural_needs_an_article(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    # "Wir suchen erfahrene Fachkraft", "Wir suchen Fachkraft": a singular
    # needs an article the rules cannot add.
    [with_adjective] = judge(
        "Wir suchen erfahrene Mitarbeiter.", "Mitarbeiter", ["Fachkraft"]
    )
    [bare] = judge("Wir suchen Mitarbeiter.", "Mitarbeiter", ["Fachkraft"])
    assert with_adjective.fit == Fit.REWRITE
    assert bare.fit == Fit.REWRITE
    # One that brings its own article fits.
    [own] = judge("Wir suchen Mitarbeiter.", "Mitarbeiter", ["eine Fachkraft"])
    assert own.fit == Fit.FITS


def test_a_determiner_shared_by_coordinated_nouns_is_not_repaired(
    set_redis,
):  # noqa: F811
    from app.sentence_fit import Fit

    # "die Lehrkraft und Schüler": "Schüler" loses its article.
    [verdict] = judge("Wir loben die Lehrer und Schüler.", "Lehrer", ["Lehrkraft"])
    assert verdict.fit == Fit.REWRITE


def test_jeder_becomes_alle_only_where_the_forms_match(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    # The genitive plural is "aller", which the article table does not hold.
    [verdict] = judge(
        "Die Meinung jedes Mitarbeiters zählt.", "Mitarbeiters", ["Fachkräfte"]
    )
    assert verdict.fit == Fit.REWRITE


def test_a_genitive_plural_keeps_an_article_or_adjective(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    # "Die Meinung Fachkräfte zählt" is wrong.
    [verdict] = judge(
        "Die Meinung einer Krankenschwester zählt.", "Krankenschwester", ["Fachkräfte"]
    )
    assert verdict.fit == Fit.REWRITE


def test_a_possessive_is_not_confused_with_a_pronoun(set_redis):  # noqa: F811
    # "ihrer" is also a form of the pronoun "sie" in the article table.
    [verdict] = judge(
        "Die Meinung ihrer Krankenschwester zählt.", "Krankenschwester", ["Teams"]
    )
    assert "seiner" not in verdict.replacements.values()


def test_an_article_the_parse_does_not_attach_stops_the_repair(
    set_redis,
):  # noqa: F811
    from app.sentence_fit import Fit

    [verdict] = judge(
        "Wir suchen einen 😀 erfahrenen Fachmann.", "Fachmann", ["Fachkraft"]
    )
    assert verdict.fit == Fit.REWRITE or (16 - 5, 16) in verdict.replacements


def test_a_languagetool_match_is_not_widened_over_markup(set_redis):  # noqa: F811
    import json

    data = {
        "annotation": [
            {"text": "Wir suchen einen "},
            {"markup": "<b>"},
            {"text": "erfahrenen"},
            {"markup": "</b>"},
            {"text": " Fachmann."},
        ]
    }
    with TestClient(app) as client:
        response = client.post(
            "/lt/v2/check",
            data={"text": "", "data": json.dumps(data), "language": "de-DE"},
            headers=AUTH,
        )
    assert response.status_code == 200
    # "Wir suchen einen <b>erfahrenen</b> " is 35 characters.
    [match] = [m for m in response.json()["matches"] if m["offset"] == 35]
    assert match["length"] == len("Fachmann")
    assert "Fachkraft" in [r["value"] for r in match["replacements"]]


def test_the_guardrail_shifts_edits_with_their_finding():
    from app.guardrail import shift_finding

    finding = ResultOut(
        text="Fachmann",
        text_id="Fachmann",
        start=28,
        end=36,
        alternatives=[
            ResultAlternative(
                text="Fachkraft",
                sentence_fit="edit",
                edit=ResultEdit(start=11, end=36, text="eine erfahrene Fachkraft"),
            )
        ],
    )
    shift_finding(finding, 100)
    assert (finding.start, finding.end) == (128, 136)
    assert (finding.alternatives[0].edit.start, finding.alternatives[0].edit.end) == (
        111,
        136,
    )


def test_a_vocative_needs_no_article(set_redis):  # noqa: F811
    alternatives = {
        a["text"]: a
        for a in result_for("Hey guys, we are a team.", "guys")["alternatives"]
    }
    assert alternatives["team"]["sentence_fit"] == "fits"


def test_a_participle_noun_keeps_the_plural_of_a_bare_plural(set_redis):  # noqa: F811
    # "Programmierende" is not in the noun table; like "Mitarbeitende" it
    # takes the number of what it replaces.
    alternatives = alternatives_for(
        "Wir suchen Programmierer für unsere Kunden.", "Programmierer"
    )
    assert alternatives["Programmierende"]["sentence_fit"] == "fits"


def test_an_adjective_the_lemmatizer_does_not_know_is_declined_from_its_ending(
    set_redis,
):  # noqa: F811
    from app.sentence_fit import Fit

    # Its lemma is the word itself; the ending is taken off the word
    # ("teamfähigen" -> "teamfähig") instead of added to it.
    for text, flagged, lemma, adjective in [
        ("Wir suchen einen teamfähigen Lehrer.", "Lehrer", "Lehrkraft", "teamfähige"),
        ("Der neue Mitarbeiter traf die Ärztin.", "Mitarbeiter", "Belegschaft", "neue"),
        ("Wir suchen einen 40-jährigen Lehrer.", "Lehrer", "Lehrkraft", "40-jährige"),
    ]:
        [verdict] = judge(text, flagged, [lemma])
        assert verdict.fit == Fit.EDIT, text
        assert adjective in verdict.replacements.values() or adjective in text, text


def test_an_adjective_that_never_declines_is_not_repaired(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    [verdict] = judge("Wir suchen einen rosa Fachmann.", "Fachmann", ["Fachkraft"])
    assert verdict.fit == Fit.REWRITE


def test_adjectives_joined_by_a_comma_are_not_repaired(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    # "erfahrenen" hangs off "guten": "eine gute, erfahrenen Lehrkraft".
    [verdict] = judge(
        "Ich kenne einen guten, erfahrenen Lehrer.", "Lehrer", ["Lehrkraft"]
    )
    assert verdict.fit == Fit.REWRITE


def test_a_duplicate_keeps_the_more_cautious_verdict(set_redis):  # noqa: F811
    from types import SimpleNamespace

    from app.sentence_fit import Fit, Verdict

    _, _, cleaned, _ = ResultOut.clean_alternatives(
        SimpleNamespace(lang=LangType.DE),
        "Fachmann",
        "gender-orientation",
        28,
        False,
        [
            Alternative("Fachkraft", ["Fachkraft"]),
            Alternative("Fachkraft", ["Fachkraft"]),
        ],
        5,
        [Verdict(Fit.EDIT, [], {(11, 16): "eine"}), Verdict(Fit.FITS)],
        full_text="Wir suchen einen erfahrenen Fachmann.",
    )
    [alternative] = cleaned
    assert alternative.sentence_fit == "edit"
    assert alternative.edit is not None


def test_a_noun_alternative_in_the_wrong_case_needs_a_rewrite(set_redis):  # noqa: F811
    from app.sentence_fit import Fit

    # The dative plural is "Lehrkräften": "Wir danken allen Lehrkräfte" is
    # wrong. (The noun table has "Fachleute" as a dative plural, wrongly, so
    # the check cannot catch "allen Fachleute" until the data is fixed.)
    [wrong] = judge("Wir danken allen Lehrern.", "Lehrern", ["Lehrkräfte"])
    [right] = judge("Wir danken allen Lehrern.", "Lehrern", ["Lehrkräften"])
    assert wrong.fit == Fit.REWRITE
    assert right.fit == Fit.FITS


def test_a_noun_declined_like_an_adjective_keeps_its_strong_form(
    set_redis,
):  # noqa: F811
    alternatives = alternatives_for(
        "Wir unterstützen leistungsstarke Mitarbeiter.", "Mitarbeiter"
    )
    assert alternatives["Mitarbeitende"]["sentence_fit"] == "fits"
