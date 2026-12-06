"""English word forms for words missing from the rule data's tables
(app/english_forms.py): from Wiktionary's data, and nothing where it does
not have the word."""

import pytest

from app.english_forms import (
    adjective_form,
    adjective_form_of,
    noun_number,
    noun_plural,
    verb_form,
    verb_form_of,
)


@pytest.mark.parametrize(
    "word, plural",
    [
        ("colleague", "colleagues"),
        ("child", "children"),
        ("chairman", "chairmen"),
        ("businessperson", "businesspeople"),
        ("salesperson", "salespeople"),
        ("gun-man", "gun-men"),
        # Mixed-case acronyms keep their case.
        ("HoD", "HoDs"),
        ("Chairman", "Chairmen"),
        ("gentleman", "gentlemen"),
        ("grandchild", "grandchildren"),
        ("thief", "thieves"),
        ("blitz", "blitzes"),
        ("hero", "heroes"),
        ("human", "humans"),
        # Acronyms take a lower-case "s"; a word in capitals is a word.
        ("CEO", "CEOs"),
        ("CHAIRMAN", "CHAIRMEN"),
        ("MUSLIM", "MUSLIMS"),
        ("CHILD", "CHILDREN"),
        # Wiktionary has it capitalised.
        ("Muslim", "Muslims"),
        ("muslim", "muslims"),
        # Already plural, or the same in both.
        ("children", "children"),
        ("proceeds", "proceeds"),
        ("madmen", "madmen"),
        # Singulars in "-is" and "-us".
        ("analysis", "analyses"),
        ("bias", "biases"),
        ("alumnus", "alumni"),
        # Wiktionary also lists the word itself as a plural, in a less
        # common sense or another entry ("head" of cattle, "stone" as a
        # weight); the entry with the most senses gives the first listed.
        ("head", "heads"),
        ("mark", "marks"),
        ("stone", "stones"),
        ("sun", "suns"),
        ("status", "statuses"),
        # A hyphenated word Wiktionary has is not split ("plug-in" is not
        # "plugs-in").
        ("plug-in", "plug-ins"),
        ("add-on", "add-ons"),
        ("runner-up", "runners-up"),
        ("runners-up", "runners-up"),
        # Plurals in capitals are words, not acronyms.
        ("NURSES", "NURSES"),
        # "-people" is plural already ("peoples" is the plural of "a
        # people").
        ("people", "people"),
        ("salespeople", "salespeople"),
        # Corrected locally until Wiktionary changes the entry (#1374):
        # "usually uncountable", though "lives" is the usual plural; and
        # "advices", though uncountable in ordinary use.
        ("life", "lives"),
        ("advice", "advice"),
    ],
)
def test_noun_plural(word, plural):
    assert noun_plural(word) == plural


@pytest.mark.parametrize(
    "word",
    [
        "zzyzzxer",
        "",
        " ",
        # A singular of its own and the plural of another ("criteria" of
        # "criterion", "agenda" of "agendum"): unknown.
        "criteria",
        # A compound Wiktionary does not have, with a preposition: its head
        # may be the first part ("man-in-the-middle") or the last
        # ("stay-at-home-parent").
        "man-in-the-middle",
        "stay-at-home-parent",
        "go-to-person",
        "person-to-person",
        # A wrong plural ("fathers-to-be") or text that is not a form ("-s")
        # is left out of the data, and with it the entry.
        "parent-to-be",
        "belah",
        # Not an acronym of letters only.
        "LGBTQ+",
        # "Usually uncountable", says Wiktionary, of nouns with a usual
        # plural ("lives") and of nouns without ("informations").
        "information",
        # Entries of as many senses with different plurals ("scarves or
        # scarfs" for the garment, "scarfs" for the joint).
        "scarf",
    ],
)
def test_no_plural_where_wiktionary_does_not_decide_one(word):
    # The caller keeps the word as it is; the rule data's tables are where
    # such words belong.
    assert noun_plural(word) is None


@pytest.mark.parametrize(
    "word, number",
    [
        ("colleague", "Sing"),
        ("colleagues", "Plur"),
        ("children", "Plur"),
        ("chairmen", "Plur"),
        ("chairman", "Sing"),
        ("grandchildren", "Plur"),
        ("CEOs", "Plur"),
        ("CEO", "Sing"),
        ("people", "Plur"),
        ("salespeople", "Plur"),
        ("virus", "Sing"),
        ("bias", "Sing"),
        ("man-in-the-middle", "Sing"),
        # The possible heads agree ("man", "middle"), or not.
        ("men-in-the-middle", None),
        ("stay-at-home-parents", None),
        ("stay-at-home-parent", "Sing"),
        ("runners-up", "Plur"),
        ("courts-martial", "Plur"),
        ("NURSES", "Plur"),
        ("CHAIRPERSONS", "Plur"),
        # Both, so neither.
        ("sheep", None),
        # Senses of both numbers ("stamina" is also the plural of "stamen").
        ("stamina", None),
        # Uncountable: a singular verb.
        ("courage", "Sing"),
        ("advice", "Sing"),
        # Plural only in one sense, and countable in another: unknown.
        ("elderly", None),
        ("information", "Sing"),
        # A word with a plural of its own is singular.
        ("analysis", "Sing"),
        ("development", "Sing"),
        ("engineering", "Sing"),
        # Plural only.
        ("police", "Plur"),
        ("anchorwomen", "Plur"),
        # Not in Wiktionary, or not a word.
        ("zzyzzxers", None),
        ("", None),
    ],
)
def test_noun_number(word, number):
    assert noun_number(word) == number


def test_a_capitalised_word_is_the_common_noun():
    # At the start of a sentence; "Staff" is also a proper noun.
    assert noun_plural("Staff") == "Staffs"
    assert noun_number("Staff") == noun_number("staff")


@pytest.mark.parametrize(
    "lemma, form, expected",
    [
        ("lead", "third_person_singular", "leads"),
        ("choose", "past_tense", "chose"),
        ("choose", "past_participle", "chosen"),
        ("freeze", "past_participle", "frozen"),
        ("stick", "past_tense", "stuck"),
        # Homonyms ("lead" the metal, "break" in another sense) list rare
        # forms; the common one is used.
        ("lead", "past_tense", "led"),
        ("lead", "past_participle", "led"),
        ("break", "past_participle", "broken"),
        ("fly", "past_participle", "flown"),
        ("swear", "past_tense", "swore"),
        ("wear", "past_tense", "wore"),
        ("ring", "past_tense", "rang"),
        # A regional form ("drunk", Southern US) and a US spelling come
        # after the plain one.
        ("drink", "past_tense", "drank"),
        ("counsel", "past_tense", "counselled"),
        # Standard forms that are also archaic in another use.
        ("forget", "past_tense", "forgot"),
        ("hide", "past_tense", "hid"),
        ("strike", "past_tense", "struck"),
        ("be", "past_participle", "been"),
        ("lead", "present_participle", "leading"),
        # Wiktionary lists a less usual form too ("bit" as a participle,
        # "creeped"), or another entry has its own ("list" as a past,
        # "sticked"); the entry with the most senses gives the first listed.
        ("bite", "past_tense", "bit"),
        ("bite", "past_participle", "bitten"),
        ("list", "past_tense", "listed"),
        ("wear", "past_participle", "worn"),
        ("creep", "past_tense", "crept"),
        ("shine", "past_tense", "shone"),
        ("spring", "past_tense", "sprang"),
        ("spring", "past_participle", "sprung"),
        ("bear", "past_tense", "bore"),
        ("bear", "past_participle", "borne"),
        ("prefer", "past_tense", "preferred"),
        ("interpret", "past_tense", "interpreted"),
        ("equip", "present_participle", "equipping"),
        ("veto", "third_person_singular", "vetoes"),
        ("go", "past_participle", "gone"),
        # Wiktionary lists one form for the past and the participle.
        ("chair", "past_participle", "chaired"),
        ("staff", "past_participle", "staffed"),
        ("be", "third_person_singular", "is"),
        ("have", "third_person_singular", "has"),
        # Modals have one form.
        ("should", "third_person_singular", "should"),
        ("can", "past_tense", "can"),
        # A form given instead of the base form.
        ("is", "past_tense", "was"),
        ("choosing", "past_tense", "chose"),
        # A form that is not asked for leaves the word as it is.
        ("lead", "base_form", "lead"),
    ],
)
def test_verb_form(lemma, form, expected):
    assert verb_form(lemma, form) == expected


@pytest.mark.parametrize(
    "word, form",
    [
        ("leads", "third_person_singular"),
        ("led", "past_tense"),
        ("leading", "present_participle"),
        ("gone", "past_participle"),
        ("preferred", "past_tense"),
        ("forgot", "past_tense"),
        ("lead", None),
        # Base forms that are also the past of another verb ("found" of
        # "find", "saw" of "see"): unknown, the parse decides.
        ("found", None),
        ("saw", None),
        ("prove", None),
        ("felt", None),
        ("synergized", "past_tense"),
        # Not in Wiktionary: the caller takes the parse's tag.
        ("zzyzzxed", None),
    ],
)
def test_verb_form_of(word, form):
    assert verb_form_of(word) == form


@pytest.mark.parametrize(
    "lemma, comparative, superlative",
    [
        ("fierce", "fiercer", "fiercest"),
        # "dryer" is listed second.
        ("dry", "drier", "driest"),
        ("little", "littler", "littlest"),
        # Wiktionary lists "further right" first: not compared with "-er".
        ("right", "more right", "most right"),
        ("big", "bigger", "biggest"),
        ("happy", "happier", "happiest"),
        ("lively", "livelier", "liveliest"),
        ("good", "better", "best"),
        ("true", "truer", "truest"),
        ("free", "freer", "freest"),
        ("grey", "greyer", "greyest"),
        ("bad", "worse", "worst"),
        ("abnormal", "more abnormal", "most abnormal"),
        # Wiktionary also lists "ambitiouser" and "currenter".
        ("ambitious", "more ambitious", "most ambitious"),
        ("old", "older", "oldest"),
        ("common", "more common", "most common"),
        ("current", "more current", "most current"),
        ("unusual", "more unusual", "most unusual"),
        ("focused", "more focused", "most focused"),
        ("state-of-the-art", "more state-of-the-art", "most state-of-the-art"),
        # Corrected locally until Wiktionary changes the entry (#1374): US
        # spellings listed without a label, and only "tranquiler".
        ("cruel", "crueller", "cruellest"),
        ("tranquil", "more tranquil", "most tranquil"),
    ],
)
def test_adjective_form(lemma, comparative, superlative):
    assert adjective_form(lemma, "comparative") == comparative
    assert adjective_form(lemma, "superlative") == superlative
    assert adjective_form(lemma, "singular") == lemma


@pytest.mark.parametrize(
    "lemma",
    [
        # Not comparable, says Wiktionary.
        "much",
        # Not an adjective in Wiktionary (a determiner).
        "few",
        "zzyzzxous",
    ],
)
def test_an_adjective_without_comparison_has_no_form(lemma):
    # The caller keeps the word as it is.
    assert adjective_form(lemma, "comparative") is None
    assert adjective_form(lemma, "superlative") is None
    assert adjective_form_of(lemma, lemma) == "singular"


@pytest.mark.parametrize(
    "word, lemma, form",
    [
        ("fiercer", "fierce", "comparative"),
        ("fiercest", "fierce", "superlative"),
        ("better", "good", "comparative"),
        ("fierce", "fierce", "singular"),
        ("clever", "clever", "singular"),
        ("other", "fierce", None),
    ],
)
def test_adjective_form_of(word, lemma, form):
    assert adjective_form_of(word, lemma) == form


@pytest.mark.parametrize(
    "text, index, form",
    [
        # A base form, though "lay" is also the past of "lie".
        ("They want to lay the groundwork.", 3, None),
        # A modal verb has no forms.
        ("They must come.", 1, None),
        ("He laid the groundwork.", 1, "past_tense"),
        # The parse's tag decides.
        ("She synergized the teams.", 1, "past_tense"),
    ],
)
def test_the_form_of_a_verb_in_a_sentence(text, index, form):
    import asyncio

    from fastapi.testclient import TestClient

    from app.main import app
    from app.models import LangType

    with TestClient(app):
        context = app.state.context
        tokens = context.model.fetch_tokens(LangType.EN, text)
        verbs = context.rule_check.alternatives.verbs
        assert asyncio.run(verbs.find_form_verb_english(index, tokens)) == form


@pytest.mark.parametrize(
    ("lemma", "form", "expected"),
    [
        # Two syllables ending in -le, -ow or -er take -er and -est where
        # Wiktionary lists those first.
        ("simple", "comparative", "simpler"),
        ("clever", "comparative", "cleverer"),
        ("humble", "superlative", "humblest"),
        ("shallow", "comparative", "shallower"),
        # Not -ile ("more fragile"), and not where "more" comes first.
        ("fragile", "comparative", "more fragile"),
        ("bitter", "comparative", "more bitter"),
        ("modern", "comparative", "more modern"),
        # A hyphenated adjective compares its first part where Wiktionary
        # lists that form.
        ("good-looking", "comparative", "better-looking"),
        ("long-standing", "superlative", "longest-standing"),
        # Not where "more" comes first and the first part is regular.
        ("old-fashioned", "comparative", "more old-fashioned"),
        ("kind-hearted", "comparative", "more kind-hearted"),
        # Not -able or -ible.
        ("stable", "comparative", "more stable"),
    ],
)
def test_comparison_of_longer_adjectives(lemma, form, expected):
    assert adjective_form(lemma, form) == expected


def test_a_comparative_a_correction_removed_is_still_read_as_one():
    # The corrections remove "crueler" (a US spelling) so that it is not
    # suggested; in a user's text it is still the comparative of "cruel".
    from app.english_forms import adjective_form_of

    assert adjective_form_of("crueler", "cruel") == "comparative"
    assert adjective_form_of("cruelest", "cruel") == "superlative"
    assert adjective_form_of("crueller", "cruel") == "comparative"
