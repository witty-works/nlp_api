"""Switching between the German gender formats.

A text written in one format and checked with another configured gets one
`gendered_denominations_ending_advanced` alert per form that differs, marked
`bulk: "gender_format"` and with exactly one alternative: the same form in the
configured format. Accepting all of them is the switch, so the round trips
below are the contract a client's "switch the gender format" relies on.
"""

import asyncio
import itertools
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.gender_format import (
    convert_french,
    render_french,
    convert_form,
    gendered_form_end,
    noun_ending,
    render_noun_ending,
    render_pair,
    render_word_ending,
    split_form,
    write_slash_forms,
)
from app.main import app
from app.models import Config, GermanGenderEndingType as Ending, RephraseRequestIn
from tests.test_api import set_redis  # noqa: F401  (fixture)

SUBCATEGORY = "gendered_denominations_ending_advanced"


# --- the module on its own ------------------------------------------------------


@pytest.mark.parametrize(
    "written,ending",
    [
        ("*innen", "innen"),
        ("/-in", "in"),
        ("(innen)", "innen"),
        ("(-in)", "in"),
        ("Innen", "innen"),
        (":r", "r"),
    ],
)
def test_noun_ending_reads_every_format(written, ending):
    assert noun_ending(written) == ending


@pytest.mark.parametrize(
    "target,innen,r",
    [
        (Ending.STAR, "*innen", "*r"),
        (Ending.UNDERSCORE, "_innen", "_r"),
        (Ending.COLON, ":innen", ":r"),
        (Ending.SLASH, "/innen", "/r"),
        (Ending.SLASH_DASH, "/-innen", "/-r"),
        # The capital marks every ending but `r`, which takes a slash.
        (Ending.CAPITAL_LETTER, "Innen", "/r"),
        (Ending.PARENTHESIS, "(innen)", "(r)"),
        (Ending.PARENTHESIS_DASH, "(-innen)", "(-r)"),
        (Ending.INKLUSIVUM, None, None),
    ],
)
def test_render_noun_ending(target, innen, r):
    assert render_noun_ending("innen", target) == innen
    assert render_noun_ending("r", target) == r


def test_render_the_sinti_and_rom_endings_with_a_capital():
    # The Binnen-I marks these endings with their own capital, which it reads
    # back (`RomNja`, `SintiZze`).
    assert render_noun_ending("nja", Ending.CAPITAL_LETTER) == "Nja"
    assert render_noun_ending("zzegruppe", Ending.CAPITAL_LETTER) == "Zzegruppe"
    assert render_noun_ending("ze", Ending.CAPITAL_LETTER) == "Ze"


def test_pairs_and_word_endings_by_format():
    assert render_pair("die", "der", Ending.COLON) == "die:der"
    # Formats without an infix write pairs with a slash, as the API's own
    # suggestions do (Die/der LehrerIn).
    assert render_pair("die", "der", Ending.PARENTHESIS) == "die/der"
    assert render_word_ending("jede", "r", Ending.PARENTHESIS) == "jede(r)"
    assert render_word_ending("jede", "r", Ending.CAPITAL_LETTER) == "jede/r"
    assert render_pair("die", "der", Ending.INKLUSIVUM) is None


@pytest.mark.parametrize(
    "text,parts",
    [
        ("die*der", ("die", "der")),
        ("der/die", ("der", "die")),
        ("jede/-r", ("jede", "r")),
        ("jede(r)", ("jede", "r")),
        ("ein(-e)", ("ein", "e")),
        ("die der", None),
    ],
)
def test_split_form(text, parts):
    assert split_form(text) == parts


def test_convert_form_only_knows_the_article_table():
    forms = {"die~der", "jede~r", "ein~e", "sie~er"}
    words = {"der", "die", "jede", "jeder", "ein", "eine", "sie", "er"}

    def convert(text, target=Ending.COLON):
        return convert_form(text, target, forms, words)

    # Either order of a pair, the writer's order kept.
    assert convert("die*der") == "die:der"
    assert convert("der*die") == "der:die"
    # Opening a sentence.
    assert convert("Der/die") == "Der:die"
    # A short ending, told from a pair by whether stem + ending is a word.
    assert convert("jede*r", Ending.PARENTHESIS) == "jede(r)"
    assert convert("sie*er", Ending.PARENTHESIS) == "sie/er"
    # Anything the table does not know is left alone.
    assert convert("und/oder") is None


def test_gendered_form_end():
    """Where a form the tokenizer split ends, if the token starts one."""

    def tokens(*texts, spaced=()):
        return [
            SimpleNamespace(text=text, whitespace_=" " if i in spaced else "")
            for i, text in enumerate(texts)
        ]

    assert gendered_form_end(tokens("Lehrer", "/", "innen"), 0) == 2
    assert gendered_form_end(tokens("Lehrer", "(", "innen", ")"), 0) == 3
    assert gendered_form_end(tokens("ihre", "/", "n"), 0) == 2
    # Every gender ending, from the one list (`nja` was missing here once).
    assert gendered_form_end(tokens("Rom", "/", "nja"), 0) == 2
    assert gendered_form_end(tokens("Lehrer", "/", "innen", spaced=(0,)), 0) is None
    assert gendered_form_end(tokens("Montag", "/", "Dienstag"), 0) is None
    assert gendered_form_end(tokens("Lehrer"), 0) is None


# --- through the API ----------------------------------------------------------


def sentence(noun, pair, word):
    """Nouns, also with a non-"in" ending; article pairs in both orders and
    opening a sentence; determiners with a separated ending."""
    return (
        f"{pair('Der', 'die')} Lehrer{noun('innen')} und {pair('der', 'die')} "
        f"Schüler{noun('in')} sprechen mit {word('jede', 'r')} Kolleg{noun('in')}. "
        f"{word('Ein', 'e')} Angestellte{noun('r')} fragt {pair('die', 'den')} "
        f"Chef{noun('in')}."
    )


def infix(separator):
    return (
        lambda ending: separator + ending,
        lambda first, second: f"{first}{separator}{second}",
        lambda stem, ending: f"{stem}{separator}{ending}",
    )


def slash_pairs(noun, word):
    return (noun, lambda first, second: f"{first}/{second}", word)


FORMATS = {
    "*in": sentence(*infix("*")),
    "_in": sentence(*infix("_")),
    ":in": sentence(*infix(":")),
    "/in": sentence(*infix("/")),
    "/-in": sentence(*slash_pairs(lambda e: "/-" + e, lambda s, e: f"{s}/-{e}")),
    "In": sentence(
        *slash_pairs(
            lambda e: e[:1].upper() + e[1:] if e.startswith("in") else "/" + e,
            lambda s, e: f"{s}/{e}",
        )
    ),
    "()": sentence(*slash_pairs(lambda e: f"({e})", lambda s, e: f"{s}({e})")),
    "(-)": sentence(*slash_pairs(lambda e: f"(-{e})", lambda s, e: f"{s}(-{e})")),
}


def mismatches(client, text, ending):
    response = client.post(
        "/v2.4/check",
        json={"text": text, "lang": "de", "config": {"german_gender_ending": ending}},
        headers={"X-TESTING-AUTH": "default@gmail.com"},
    )
    assert response.status_code == 200

    return [
        result
        for result in response.json()["results"]
        if result.get("subcategory") == SUBCATEGORY
    ]


def accept_all(text, alerts):
    """What a client's bulk accept does: apply each alert's bulk alternative."""
    chars = list(text)
    for alert in sorted(alerts, key=lambda alert: -alert["start"]):
        replacement = alert["alternatives"][alert["bulk_alternative"]]["text"]
        chars[alert["start"] : alert["end"]] = list(replacement)

    return "".join(chars)


@pytest.mark.parametrize(
    "source,target", list(itertools.permutations(FORMATS, 2)), ids=lambda f: f
)
def test_switching_formats_round_trips(set_redis, source, target):  # noqa: F811
    with TestClient(app) as client:
        alerts = mismatches(client, FORMATS[source], target)

        # The bulk contract: marked, pointing at an alternative, no overlaps.
        assert all(alert.get("bulk") == "gender_format" for alert in alerts)
        assert all(alert["bulk_alternative"] == 0 for alert in alerts)
        spans = sorted((alert["start"], alert["end"]) for alert in alerts)
        assert all(end <= start for (_, end), (start, _) in zip(spans, spans[1:]))

        converted = accept_all(FORMATS[source], alerts)
        assert converted == FORMATS[target]

        # And back again, to the text as it was written.
        assert accept_all(converted, mismatches(client, converted, source)) == (
            FORMATS[source]
        )


def test_the_stem_of_a_gendered_form_is_not_masculine(set_redis):  # noqa: F811
    """`Lehrer` in `Lehrer/innen` or `Lehrer(innen)` is part of a gendered
    form, not a masculine noun to gender."""
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={
                "text": "Die Lehrer/innen und die Schüler(innen) fragen ihre/n Chef/in.",
                "lang": "de",
                "config": {"german_gender_ending": "/in"},
            },
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )

    flagged = {result["text"] for result in response.json()["results"]}
    assert not flagged & {"Lehrer", "Schüler", "ihre", "Chef"}, flagged


def check(client, text, ending=":in"):
    response = client.post(
        "/v2.4/check",
        json={"text": text, "lang": "de", "config": {"german_gender_ending": ending}},
        headers={"X-TESTING-AUTH": "default@gmail.com"},
    )
    assert response.status_code == 200

    return response.json()["results"]


def test_switching_leaves_look_alikes_alone(set_redis):  # noqa: F811
    """Only person nouns and forms the article table knows are converted: a
    plural hint, a unit, a pair of words, a URL path stay as written."""
    with TestClient(app) as client:
        results = check(
            client,
            "Bitte und/oder km/h, der Ein/Ausgang, Montag/Dienstag, die Klasse/n, "
            "unsere Podcasts/in Englisch, der Check:In, das Plug:In, das Login/In, "
            "LinkedIn, das PlugIn, das CheckIn, die Frei*zeit, die Arbeits:zeit, PowerR "
            "und BlaZe.",
        )

    assert [result for result in results if result.get("bulk")] == []


def test_title_case_pairs_and_compounds_switch_too(set_redis):  # noqa: F811
    text = (
        "Der*Die Lehrer*in und die Schüler*innenvertretung beim "
        "Mitarbeiter*innengespräch im Lehrer*innen-Team."
    )
    with TestClient(app) as client:
        converted = accept_all(text, mismatches(client, text, ":in"))
        assert converted == (
            "Der:Die Lehrer:in und die Schüler:innenvertretung beim "
            "Mitarbeiter:innengespräch im Lehrer:innen-Team."
        )

        # Into a bracket format only the gender part goes in brackets.
        bracketed = accept_all(text, mismatches(client, text, "()"))
        assert "Schüler(innen)vertretung" in bracketed
        assert "Lehrer(innen)-Team" in bracketed


@pytest.mark.parametrize(
    "source,target",
    [
        (
            "Wir unterstützen Sinti:zze und Rom:nja, auch Sinti:ze.",
            "Wir unterstützen Sinti*zze und Rom*nja, auch Sinti*ze.",
        ),
        (
            "Wir unterstützen Sinti*zze und Rom*nja, auch Sinti*ze.",
            "Wir unterstützen Sinti:zze und Rom:nja, auch Sinti:ze.",
        ),
    ],
)
def test_sinti_and_rom_forms_switch(set_redis, source, target):  # noqa: F811
    """`Sinti*zze` and `Sinti*ze` switch like `Rom*nja`, although the lookup
    knows only the singular `Sintiza`."""
    ending = "*in" if "*" in target else ":in"
    with TestClient(app) as client:
        assert accept_all(source, mismatches(client, source, ending)) == target


@pytest.mark.parametrize(
    "text,ending,target",
    [
        ("Die Kund:Innen warten.", "*in", "Die Kund*innen warten."),
        ("Die Kund:Innen warten.", ":in", "Die Kund:innen warten."),
        ("Die Kund/Innen warten.", "/in", "Die Kund/innen warten."),
        ("Die Kund:Innen warten.", "de-e", "Die Kunderne warten."),
        # Also in a compound, which the Inklusivum cannot form.
        (
            "Das Kund*Innengespräch und das Lehrer*Innen-Team.",
            ":in",
            "Das Kund:innengespräch und das Lehrer:innen-Team.",
        ),
        ("Das Kund*Innengespräch.", "de-e", "Das Kund*Innengespräch."),
    ],
)
def test_capital_i_after_separator(set_redis, text, ending, target):  # noqa: F811
    """`Kund:Innen` mixes a separator with the Binnen-I: switched into the
    configured format, also where that format uses the same separator."""
    with TestClient(app) as client:
        assert accept_all(text, mismatches(client, text, ending)) == target


@pytest.mark.parametrize(
    "text,target",
    [
        # The Sinti and Rom endings in a compound, as `innen` already is.
        (
            "Die Sinti*zzegruppe, der Rom*nja-Verband und die Sinti*ze-Initiative.",
            "Die Sinti:zzegruppe, der Rom:nja-Verband und die Sinti:ze-Initiative.",
        ),
        # The Binnen-I with the Sinti and Rom endings, and with `R`.
        (
            "Die SintiZze, SintiZe, RomNja und die AngestellteR.",
            "Die Sinti:zze, Sinti:ze, Rom:nja und die Angestellte:r.",
        ),
    ],
)
def test_sinti_rom_compounds_and_capitals_switch(set_redis, text, target):  # noqa: F811
    with TestClient(app) as client:
        assert accept_all(text, mismatches(client, text, ":in")) == target


def test_binnen_i_reads_and_writes_the_sinti_and_rom_endings(set_redis):  # noqa: F811
    with TestClient(app) as client:
        # Written the configured way: no switch.
        text = "Die SintiZze, RomNja und die AngestellteR."
        assert mismatches(client, text, "In") == []

        # Into the Binnen-I and back.
        text = "Die Sinti*zze und Rom*nja."
        capital = accept_all(text, mismatches(client, text, "In"))
        assert capital == "Die SintiZze und RomNja."
        assert accept_all(capital, mismatches(client, capital, "*in")) == text


def test_the_inklusivum_skips_sinti_compounds(set_redis):  # noqa: F811
    text = "Die Sinti*zzegruppe."
    with TestClient(app) as client:
        assert accept_all(text, mismatches(client, text, "de-e")) == text


def test_nouns_with_sharp_s_switch(set_redis):  # noqa: F811
    text = "Die Großhändler*innen, Fußballspieler(innen) und GroßhändlerInnen."
    with TestClient(app) as client:
        converted = accept_all(text, mismatches(client, text, ":in"))

    assert (
        converted
        == "Die Großhändler:innen, Fußballspieler:innen und Großhändler:innen."
    )


@pytest.mark.parametrize(
    "ending",
    [ending for ending in Ending if ending != Ending.INKLUSIVUM],
)
def test_suggestions_are_written_as_the_switch_writes_them(
    set_redis, ending  # noqa: F811
):
    """A generic masculine gets its inclusive form written exactly as the
    switch writes the same form, in every separator format: the noun ending,
    a pair or two whole words, an article with a short ending."""
    text = "Der Lehrer und jeder Angestellte treffen einen Arzt."
    with TestClient(app) as client:
        results = check(client, text, ending.value)

    suggested = {
        result["text"]: result["alternatives"][0]["text"] for result in results
    }
    assert suggested == {
        "Der Lehrer": render_pair("Die", "der", ending)
        + " Lehrer"
        + render_noun_ending("in", ending),
        "Angestellte": "Angestellte" + render_noun_ending("r", ending),
        "einen Arzt": render_word_ending("eine", "n", ending)
        + " "
        + render_pair("Ärztin", "Arzt", ending),
    }


@pytest.mark.parametrize(
    "ending,expected",
    [
        ("()", "Die/der Lehrer(in) grüßt. Ein(e) Angestellte(r) kommt."),
        ("(-)", "Die/der Lehrer(-in) grüßt. Ein(-e) Angestellte(-r) kommt."),
        ("In", "Die/der LehrerIn grüßt. Ein/e Angestellte/r kommt."),
    ],
)
def test_switched_text_written_by_suggestions_reads_as_the_format(
    set_redis, ending, expected  # noqa: F811
):
    """Accepting the switch on a generic masculine gives a text in the
    configured format, which a second check leaves alone."""
    text = "Der Lehrer grüßt. Ein Angestellter kommt."
    with TestClient(app) as client:
        switched = accept_all(
            text, [r for r in check(client, text, ending) if r.get("bulk")]
        )
        assert switched == expected
        assert mismatches(client, switched, ending) == []


def test_feedback_on_a_gendered_stem_covers_the_whole_form(set_redis):  # noqa: F811
    """`Chef/in` is still leadership language: kept, and widened so that
    accepting `Leitungsperson` replaces `Chef/in`, not only `Chef`."""
    with TestClient(app) as client:
        results = check(client, "Die Chef/in entscheidet.", "/in")

    leadership = [result for result in results if result["subcategory"] == "leadership"]
    assert [result["text"] for result in leadership] == ["Chef/in"]


def test_what_an_account_forces_is_visible_to_the_client(set_redis):  # noqa: F811
    """test@gmail.com forces Binnen-I and its organisation binary roles
    ("Lehrerinnen und Lehrer"). The format asked for is overruled, and the
    response says which applied; with binary roles there is no format to
    switch between, so no bulk alerts. A client has to tell the user either
    way rather than report "nothing to switch"."""
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={
                "text": "Die Lehrer:innen kommen.",
                "lang": "de",
                "config": {"german_gender_ending": ":in"},
            },
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )

    body = response.json()
    assert body["gender_separator"] == "In"
    assert [result for result in body["results"] if result.get("bulk")] == []


def test_bulk_actions_say_what_a_client_can_offer(set_redis):  # noqa: F811
    """Sent on every check, so a client can tell an API without bulk actions
    from a text that happens to have none."""

    def bulk_actions(text, lang, config, user="default@gmail.com"):
        response = client.post(
            "/v2.4/check",
            json={"text": text, "lang": lang, "config": config},
            headers={"X-TESTING-AUTH": user},
        )
        return response.json()["bulk_actions"]

    with TestClient(app) as client:
        assert bulk_actions(
            "Die Lehrer*innen.", "de", {"german_gender_ending": ":in"}
        ) == ["gender_format"]
        # Nothing to switch in this text, still a switch the client can offer.
        assert bulk_actions("Das ist gut.", "de", {"german_gender_ending": ":in"}) == [
            "gender_format"
        ]
        # Into the Inklusivum too, and French; not English.
        assert bulk_actions(
            "Die Lehrer*innen.", "de", {"german_gender_ending": "de-e"}
        ) == ["gender_format"]
        assert bulk_actions("Les enseignant·e·s.", "fr", {}) == ["gender_format"]
        assert bulk_actions("The chairman.", "en", {}) == []
        # Nor where the account forces binary roles.
        assert bulk_actions("Die Lehrer:innen.", "de", {}, "test@gmail.com") == []


def test_the_switch_also_genders_generic_masculines(set_redis):  # noqa: F811
    """Roles in the generic masculine are part of the switch too, as is a pair
    formula the rules recognise, replaced as a whole. What names a particular
    person, or starts a pair formula the rules did not recognise, is not."""

    def bulk(text, roles="both"):
        with TestClient(app) as client:
            response = client.post(
                "/v2.4/check",
                json={
                    "text": text,
                    "lang": "de",
                    "config": {
                        "german_gender_ending": ":in",
                        "gendered_roles_format": roles,
                    },
                },
                headers={"X-TESTING-AUTH": "default@gmail.com"},
            )
        return text, [
            result for result in response.json()["results"] if result.get("bulk")
        ]

    text, alerts = bulk("Der Lehrer gibt den Schülern die Hefte.")
    assert (
        accept_all(text, alerts)
        == "Die:der Lehrer:in gibt den Schüler:innen die Hefte."
    )

    text, alerts = bulk("Willkommen liebe Schüler und Schülerinnen.")
    assert accept_all(text, alerts) == "Willkommen liebe Schüler:innen."

    # With inclusive roles only, as a client asks for the switch, the pair
    # comes without the `_advanced` suffix and belongs to the switch as well.
    text, alerts = bulk("Die Schüler und Schülerinnen warten.", "inclusive_gender")
    assert accept_all(text, alerts) == "Die Schüler:innen warten."

    # A particular woman, an address form, and a pair formula with a typo in
    # its second half (gendering the first half would leave a pair of forms).
    _, alerts = bulk("Die Lehrerin Frau Meier grüßt die Schüler und Schüllerinnen.")
    assert alerts == []


# --- French -------------------------------------------------------------------


FRENCH_FORMATS = ["·", "·s", ".", ".s", "/", "/s"]


def french_sentence(fmt):
    """An article pair, an article with an ending, singular nouns with a
    `rice` suffix, a plural noun and a plural adjective ending a sentence."""

    def n(stem, suffix, plural=False):
        return render_french(stem, suffix, plural, fmt)

    sep = fmt[0]
    return (
        f"La{sep}le {n('directeur', 'rice')} et un{sep}e {n('acteur', 'rice')} "
        f"disent que les {n('enseignant', 'e', True)} sont {n('prêt', 'e', True)}."
    )


def french_bulk(client, text, fmt):
    response = client.post(
        "/v2.4/check",
        json={"text": text, "lang": "fr", "config": {"french_gender_separator": fmt}},
        headers={"X-TESTING-AUTH": "default@gmail.com"},
    )
    assert response.status_code == 200

    return [r for r in response.json()["results"] if r.get("bulk") == "gender_format"]


@pytest.mark.parametrize(
    "source,target", list(itertools.permutations(FRENCH_FORMATS, 2)), ids=str
)
def test_switching_french_formats_round_trips(set_redis, source, target):  # noqa: F811
    with TestClient(app) as client:
        alerts = french_bulk(client, french_sentence(source), target)
        spans = sorted((alert["start"], alert["end"]) for alert in alerts)
        assert all(end <= start for (_, end), (start, _) in zip(spans, spans[1:]))

        converted = accept_all(french_sentence(source), alerts)
        assert converted == french_sentence(target)
        assert accept_all(converted, french_bulk(client, converted, source)) == (
            french_sentence(source)
        )


def test_convert_french_moves_the_plural():
    masculine, feminine = {"le", "un"}, {"la", "une"}

    def convert(text, target):
        return convert_french(text, target, masculine, feminine, lambda word: True)

    assert convert("chercheur.ses", "·s") == "chercheur·se·s"
    assert convert("enseignant/e/s", "·") == "enseignant·es"
    assert convert("un.e", "/") == "un/e"
    assert convert("Le·la", ".") == "Le.la"
    # Not a feminine suffix, too short a stem, mixed separators.
    assert convert("site.fr", "·") is None
    assert convert("p.ex", "·") is None
    assert convert("enseignant.e/s", "·") is None


def test_french_look_alikes_are_left_alone(set_redis):  # noqa: F811
    with TestClient(app) as client:
        alerts = french_bulk(
            client,
            "Voir site.fr, p.ex. la page 3.5, etc. et le/la responsable.",
            "·",
        )

    assert [alert["text"] for alert in alerts] == ["le/la"]


def test_the_french_switch_also_genders_roles(set_redis):  # noqa: F811
    """As in German: a role in the generic masculine joins the switch with its
    inclusive alternative in the configured format; a pronoun does not."""
    with TestClient(app) as client:
        text = "Il est acteur."
        alerts = french_bulk(client, text, "·")

    assert accept_all(text, alerts) == "Il est acteur·rice."


@pytest.mark.parametrize(
    "text,fmt,expected",
    [
        (
            "Les enseignantes et les enseignants sont prêts.",
            "·",
            "Les enseignant·es sont prêts.",
        ),
        (
            "Bonjour aux enseignants et enseignantes.",
            "·s",
            "Bonjour aux enseignant·e·s.",
        ),
        ("Le directeur ou la directrice signe.", "/", "La/le directeur/rice signe."),
        ("Un acteur et une actrice.", ".", "Un.e acteur.rice."),
        ("L'étudiant ou l'étudiante.", "·", "L'étudiant·e."),
    ],
)
def test_the_french_switch_joins_doublets(set_redis, text, fmt, expected):  # noqa: F811
    """The French counterpart of a German pair formula: both genders of one
    role, written out, become one inclusive form."""
    with TestClient(app) as client:
        alerts = french_bulk(client, text, fmt)

    assert accept_all(text, alerts) == expected


def test_french_doublets_need_one_role_in_both_genders(set_redis):  # noqa: F811
    with TestClient(app) as client:
        alerts = french_bulk(
            client,
            "Les enseignants et les directrices. Le directeur et directrice.",
            "·",
        )

    # Two roles: only the masculine is gendered, as it would be on its own.
    # A singular article that isn't repeated leaves the doublet's shape open.
    assert [alert["text"] for alert in alerts] == ["Les enseignants"]


def test_french_doublets_are_left_alone_for_binary_forms(set_redis):  # noqa: F811
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={
                "text": "Les enseignantes et les enseignants sont prêts.",
                "lang": "fr",
                "config": {"gendered_roles_format": "binary_gender"},
            },
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )

    assert response.json()["results"] == []


SWITCH_TEXTS = {
    "de": (
        "german_gender_ending",
        [*FORMATS, "de-e"],
        "Willkommen liebe Schüler und Schülerinnen. "
        "Der Lehrer gibt den Schülern die Hefte, jede/-r Kolleg/in hilft.",
    ),
    "fr": (
        "french_gender_separator",
        FRENCH_FORMATS,
        "Les enseignantes et les enseignants saluent un.e acteur.rice. Il est acteur.",
    ),
}

# --- into the Inklusivum ---------------------------------------------------------


def inklusivum_source(noun, pair, word):
    """A nominative pair and singular noun, a dative plural after `den`, a
    genitive pair, a determiner, and two coordinated plurals."""
    return (
        f"{pair('Die', 'der')} Lehrer{noun('in')} gibt den Schüler{noun('innen')} "
        f"das Buch {pair('des', 'der')} Kolleg{noun('in')}. {word('Jede', 'r')} "
        f"Mitarbeiter{noun('in')} dankt den Lehrer{noun('innen')} und "
        f"Kolleg{noun('innen')}."
    )


INKLUSIVUM_TEXT = (
    "De Lehrere gibt den Schülernen das Buch ders Kollegeres. Jedey Mitarbeitere "
    "dankt den Lehrernen und Kollegernen."
)

INKLUSIVUM_SOURCES = {
    "*in": inklusivum_source(*infix("*")),
    ":in": inklusivum_source(*infix(":")),
    "_in": inklusivum_source(*infix("_")),
    "/in": inklusivum_source(*infix("/")),
    "/-in": inklusivum_source(
        *slash_pairs(lambda e: "/-" + e, lambda s, e: f"{s}/-{e}")
    ),
    "In": inklusivum_source(
        *slash_pairs(lambda e: e[:1].upper() + e[1:], lambda s, e: f"{s}/{e}")
    ),
    "()": inklusivum_source(*slash_pairs(lambda e: f"({e})", lambda s, e: f"{s}({e})")),
    "(-)": inklusivum_source(
        *slash_pairs(lambda e: f"(-{e})", lambda s, e: f"{s}(-{e})")
    ),
}


@pytest.mark.parametrize(
    "lang,target",
    [(lang, target) for lang, (_, fmts, _) in SWITCH_TEXTS.items() for target in fmts],
    ids=str,
)
def test_a_switched_text_has_nothing_left_to_switch(
    set_redis, lang, target  # noqa: F811
):
    """What the switch writes (converted forms, gendered masculines, joined
    pairs) is what the target format reads back as its own, in both languages:
    a second switch changes nothing."""
    field, _, text = SWITCH_TEXTS[lang]

    def bulk(client, text):
        response = client.post(
            "/v2.4/check",
            json={"text": text, "lang": lang, "config": {field: target}},
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        return [
            r for r in response.json()["results"] if r.get("bulk") == "gender_format"
        ]

    with TestClient(app) as client:
        switched = accept_all(text, bulk(client, text))
        assert switched != text
        assert bulk(client, switched) == []


@pytest.mark.parametrize("source", list(INKLUSIVUM_SOURCES), ids=str)
def test_switching_into_the_inklusivum(set_redis, source):  # noqa: F811
    """Articles from the article table, nouns declined for number and case
    (genitive singular, dative plural, carried across a coordination)."""
    with TestClient(app) as client:
        alerts = mismatches(client, INKLUSIVUM_SOURCES[source], "de-e")

    spans = sorted((alert["start"], alert["end"]) for alert in alerts)
    assert all(end <= start for (_, end), (start, _) in zip(spans, spans[1:]))
    assert accept_all(INKLUSIVUM_SOURCES[source], alerts) == INKLUSIVUM_TEXT


def test_the_inklusivum_switch_leaves_what_it_cannot_decline(set_redis):  # noqa: F811
    """Compounds are not declined yet; they stay as written rather than being
    half converted."""
    with TestClient(app) as client:
        text = "Die Mitarbeiter*innenbefragung beginnt."
        alerts = mismatches(client, text, "de-e")

    assert alerts == []


def test_an_inklusivum_text_is_not_half_switched_out_of_it(set_redis):  # noqa: F811
    """Switching out of the Inklusivum is not supported. Its dative plurals
    read like masculines (`den Schülernen`), but converting only those would
    leave the rest of the text in the Inklusivum."""
    with TestClient(app) as client:
        for target in (":in", "/in", "()"):
            response = client.post(
                "/v2.4/check",
                json={
                    "text": INKLUSIVUM_TEXT,
                    "lang": "de",
                    "config": {"german_gender_ending": target},
                },
                headers={"X-TESTING-AUTH": "default@gmail.com"},
            )
            results = response.json()["results"]
            assert [r["text"] for r in results if r.get("bulk")] == []


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "Die Lehrer*innen und der Lehrer treffen die Schüler:innen.",
            "Die Lehrerne und de Lehrere treffen die Schülerne.",
        ),
        ("Die Eltern und der Lehrer sprechen.", "Die Eltern und de Lehrere sprechen."),
        # Genitive plurals stay plural.
        ("Das Buch der Lehrer liegt hier.", "Das Buch der Lehrerne liegt hier."),
        ("Wegen der Lehrer fällt es aus.", "Wegen der Lehrerne fällt es aus."),
        (
            "Die Meinung der Lehrer und der Schüler zählt.",
            "Die Meinung der Lehrerne und der Schülerne zählt.",
        ),
    ],
)
@pytest.mark.model_dependent
def test_der_before_a_masculine_is_singular_unless_genitive(
    set_redis, text, expected  # noqa: F811
):
    """`der Lehrer` after a coordination with a plural verb was read as a
    genitive plural, so the switch wrote `der Lehrerne`, leaving the article
    out of the alert."""
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={
                "text": text,
                "lang": "de",
                "config": {
                    "german_gender_ending": "de-e",
                    "gendered_roles_format": "inclusive_gender",
                },
            },
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        alerts = [r for r in response.json()["results"] if r.get("bulk")]

    assert accept_all(text, alerts) == expected


@pytest.mark.parametrize(
    "masculine,feminine,expected",
    [
        (
            "Der Lehrer gibt den Stift.",
            "Die Lehrerin gibt den Stift.",
            (
                "Die*der Lehrer*in gibt den Stift.",
                "Die/der Lehrerin/Lehrer gibt den Stift.",
            ),
        ),
        (
            "Heute gibt der Lehrer den Stift.",
            "Heute gibt die Lehrerin den Stift.",
            (
                "Heute gibt die*der Lehrer*in den Stift.",
                "Heute gibt die/der Lehrerin/Lehrer den Stift.",
            ),
        ),
    ],
)
def test_an_article_pair_opening_a_sentence_has_one_capital(
    masculine, feminine, expected
):
    """`Die*der`, not `Die*Der`: at a sentence start both articles come
    capitalised, and only the pair's first part keeps it."""
    with TestClient(app):
        variants = asyncio.run(
            app.state.context.alternatives.noun_alternatives(
                "de", Ending.STAR, False, masculine, feminine
            )
        )[2]

    assert (variants["inclusive_gender"], variants["binary_gender"]) == expected


@pytest.mark.parametrize(
    "gender_separator,expected",
    [
        (None, "Lehrer*in"),
        ("·", "Lehrer*in"),
        (":in", "Lehrer:in"),
        ("()", "Lehrer(in)"),
    ],
)
def test_a_german_rephrasing_is_written_in_a_german_format(gender_separator, expected):
    """A German rephrase request without a gender format, or with a French
    one, gets the German default instead of failing."""
    request = RephraseRequestIn(
        sentence="Der Lehrer kommt.",
        text="Lehrer",
        start=4,
        alternatives=[],
        gender_separator=gender_separator,
        lang="de",
    )
    with TestClient(app):
        variants = asyncio.run(
            app.state.context.alternatives.noun_alternatives(
                "de",
                *Config.get_gender_separators(request.gender_format()),
                "Lehrer",
                "Lehrerin",
            )
        )[2]

    assert variants["inclusive_gender"] == expected


@pytest.mark.parametrize(
    "ending,written",
    [
        ("*in", "Trans*gender,"),
        ("()", "Trans/gender,"),
        ("()", "Mitarbeiter(innen)gespräch"),
        ("()", "IT-Ansprechpartner(in)"),
        ("()", "eine(n) Kund(in)"),
        ("In", "IT-AnsprechpartnerIn"),
    ],
)
def test_slash_forms_are_written_inside_longer_text(ending, written):
    """A form with punctuation after it, a compound, a hyphenated stem: the
    slash is replaced wherever it joins two parts of one form."""
    with TestClient(app):
        rules = app.state.context.static_rules["de"]
    slashed = (
        written.replace("(in)", "/in")
        .replace("(innen)", "/innen")
        .replace("(n)", "/n")
        .replace("*", "/")
        .replace("AnsprechpartnerIn", "Ansprechpartner/in")
    )

    assert (
        write_slash_forms(
            slashed,
            Ending(ending),
            rules["inclusive_article_forms"],
            rules["articles"],
        )
        == written
    )


@pytest.mark.parametrize(
    "text", ["Price-to-Earnings (P/E)", "Trans/inter", "Theater/regie"]
)
@pytest.mark.parametrize("ending", ["()", "(-)", "In"])
def test_slash_words_that_are_no_gendered_form_stay_as_written(text, ending):
    """Capitals after the slash, or a word that only starts like an ending,
    are no gendered form: the bracket formats and the Binnen-I leave them."""
    with TestClient(app):
        rules = app.state.context.static_rules["de"]

    assert (
        write_slash_forms(
            text, Ending(ending), rules["inclusive_article_forms"], rules["articles"]
        )
        == text
    )


@pytest.mark.parametrize("gender_separator", [None, ":in", "()"])
def test_a_french_rephrasing_is_written_in_a_french_format(gender_separator):
    request = RephraseRequestIn(
        sentence="Le directeur vient.",
        text="directeur",
        start=3,
        alternatives=[],
        gender_separator=gender_separator,
        lang="fr",
    )

    assert request.gender_format() == "·"


def test_a_pronoun_alone_is_written_in_brackets(set_redis):  # noqa: F811
    with TestClient(app) as client:
        results = check(client, "Jeder kann kommen.", "()")

    texts = [a["text"] for r in results for a in r["alternatives"]]
    assert "Jede(r)" in texts


def bulk_of(text: str, flagged: str) -> tuple:
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={"text": text},
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
    for alert in response.json()["results"]:
        if alert["text"] == flagged:
            return alert.get("bulk"), alert.get("bulk_alternative")
    raise AssertionError(f"{flagged!r} not flagged in {text!r}")


def test_a_role_whose_inclusive_form_needs_a_rewrite_stays_out_of_the_switch(
    set_redis,  # noqa: F811
):
    # "ein guter Lehrer*in" would keep the masculine adjective (#1342).
    assert bulk_of("Er ist ein guter Lehrer.", "Lehrer") == (None, None)
    assert bulk_of("Der Lehrer kam.", "Der Lehrer") == ("gender_format", 0)
