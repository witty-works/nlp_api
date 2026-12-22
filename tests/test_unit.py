"""Unit tests for defects found in the spaCy usage review (docs/spacy-review.md).

These test app internals directly on blank spaCy pipelines, so they need
neither the large models nor LanguageTool.
"""

import asyncio
import logging
import re

import pytest
import spacy
from spacy.lang.de import German
from spacy.tokens import Token

from app.adjectives import Adjectives
from app.model import Model, _splits_colon_between_letters
from app.models import LangType, Rule, WordType
from app.rule_check import RuleCheck
from app.settings import Settings

# Registered by the spacymoji pipe in production; register here so
# _fetch_word_type can run on blank pipelines.
if not Token.has_extension("is_emoji"):
    Token.set_extension("is_emoji", default=False)


def fetch_model(lemma_plural_lookup=None):
    model = Model(
        Settings(models=[]),
        logging.getLogger("test"),
        {},
        lemma_plural_lookup if lemma_plural_lookup is not None else {},
    )
    model.db = None
    return model


def fetch_rule_check(static_rules=None):
    return RuleCheck(
        Settings(models=[]),
        logging.getLogger("test"),
        static_rules if static_rules is not None else {},
        None,
        None,
        None,
        None,
        None,
        None,
    )


def test_english_plural_fallback_without_morphology():
    # token.pos was compared against the string "NOUN"; the fallback for
    # nouns the morphology cannot decide never fired.
    model = fetch_model({LangType.EN: set()})
    doc = spacy.blank("en")("cars")
    token = doc[0]
    token.pos_ = "NOUN"

    assert model.is_token_singular(LangType.EN, token) is False
    assert model.is_token_plural(LangType.EN, token) is True


@pytest.mark.asyncio
async def test_plain_adverb_is_not_an_adjective():
    # ADV sat in adj_tags, so every adverb was classified as an adjective.
    model = fetch_model()
    doc = spacy.blank("de")("oft")
    token = doc[0]
    token.pos_ = "ADV"
    token.tag_ = "ADV"

    assert await model._fetch_word_type(LangType.DE, token) == WordType.ADVERB


@pytest.mark.asyncio
async def test_adverb_still_matches_an_expected_adjective():
    # Rules may declare adjectives that appear in adverbial position; the
    # expectation keeps matching them.
    model = fetch_model()
    doc = spacy.blank("de")("oft")
    token = doc[0]
    token.pos_ = "ADV"
    token.tag_ = "ADV"

    word_type = await model._fetch_word_type(
        LangType.DE, token, WordType.ADJECTIVE
    )
    assert word_type == WordType.ADJECTIVE


@pytest.mark.asyncio
async def test_predicative_adjective_stays_an_adjective():
    # German tags predicative/adverbial adjectives ADJD with pos ADV.
    model = fetch_model()
    doc = spacy.blank("de")("agil")
    token = doc[0]
    token.pos_ = "ADV"
    token.tag_ = "ADJD"

    assert await model._fetch_word_type(LangType.DE, token) == WordType.ADJECTIVE


def test_substring_standard_words_without_false_positives():
    # standard_words was only assigned when the rule carried false positives,
    # leaving the loop below it to fail on rules without any.
    rule_check = fetch_rule_check(
        {LangType.DE: {"standard_words": ["arbeit"]}}
    )

    rule = Rule("1", "de", "beruf", None, None)
    assert rule_check.substring_standard_words(rule) == ["arbeit"]

    rule.false_positives = ["berufung"]
    assert rule_check.substring_standard_words(rule) == ["berufung", "arbeit"]


def test_gender_false_positive_finds_pair_across_doc():
    rule_check = fetch_rule_check()
    nlp = spacy.blank("de")

    doc = nlp("Kunden und Kundinnen")
    doc[0].lemma_ = "Kunde"
    doc[0].set_morph("Gender=Masc")
    doc[2].lemma_ = "Kunde"
    doc[2].set_morph("Gender=Fem")

    assert rule_check.is_gender_false_positive(doc[0]) is True
    # The probed token itself keeps its own reading.
    assert rule_check.is_gender_false_positive(doc[2]) is True


def test_gender_false_positive_single_form():
    rule_check = fetch_rule_check()
    doc = spacy.blank("de")("Kunden sind wichtig")
    doc[0].lemma_ = "Kunde"
    doc[0].set_morph("Gender=Masc")

    assert rule_check.is_gender_false_positive(doc[0]) is False


def test_french_feminine_form_of_f_adjectives():
    adjectives = Adjectives(None, None, None)

    assert adjectives.get_feminine_form_french("sportif") == "sportive"
    assert adjectives.get_feminine_form_french("neuf") == "neuve"
    assert adjectives.get_feminine_form_french("naïf") == "naïve"


@pytest.mark.asyncio
async def test_upos_noun_wins_over_adjective_tag():
    # de 3.8.0 emits pos=NOUN with tag=ADJD for nouns like 'Ehrgeiz'.
    model = fetch_model()
    doc = spacy.blank("de")("Ehrgeiz")
    token = doc[0]
    token.pos_ = "NOUN"
    token.tag_ = "ADJD"

    assert await model._fetch_word_type(LangType.DE, token) == WordType.NOUN


def test_person_entities_suppress_non_person_rules():
    # Name evidence comes from ent_type_ alone; the entity_ruler pipe in
    # Model.load_nlp_model labels salutation-attached surnames ('Herr
    # Müller') that the de 3.8.0 statistical NER misses.
    from app.models import EntityType

    rule_check = fetch_rule_check(
        {"named_entity_labels": {EntityType.PERSON: ["PER", "PERSON"]}}
    )
    rule = Rule("1", "de", "Müller", None, None)
    rule.entity_type = EntityType.NON_PERSON

    doc = spacy.blank("de")("Hallo Herr Müller")
    token = doc[2]
    token.ent_type_ = "PER"
    assert rule_check.is_entity_type_mismatch(rule, token) is True

    doc = spacy.blank("de")("Bäcker-Confiseur-Konditor gesucht")
    token = doc[0]
    token.pos_ = "PROPN"
    assert rule_check.is_entity_type_mismatch(rule, token) is False


@pytest.mark.asyncio
async def test_lowercase_verb_flip_guarded_by_noun_forms():
    # A lowercase "noun" the verb table knows flips to verb ("das
    # abzocken"), except when the form is also a known noun ("zur sorge") -
    # and the membership sets keep the decision off the token._.forms
    # cache, which once got poisoned with verb forms on noun tokens.
    model = fetch_model()
    model.de_verb_surface_forms = frozenset({"abzocken", "sorge"})
    model.de_noun_surface_forms = frozenset({"sorge"})

    doc = spacy.blank("de")("abzocken sorge")
    for token in doc:
        token.pos_ = "NOUN"

    trace = []
    assert (
        await model._fetch_word_type(LangType.DE, doc[0], None, trace=trace)
        == WordType.VERB
    )
    assert trace[-1] == "de-lowercase-noun-is-verb"
    assert (
        await model._fetch_word_type(LangType.DE, doc[1], None) == WordType.NOUN
    )


@pytest.mark.asyncio
async def test_en_hyphen_compound_trusts_tagger_without_expectation():
    # The split exists for expectation-driven matching ("one-eyed"); in
    # auto-detect it misread "self-driven" as a noun via "self" (measured
    # in docs/spacy-review.md, word-type branch metrics).
    model = fetch_model()
    # blank() would split the hyphen; the app's custom tokenizer keeps
    # compounds whole, so build the Doc explicitly.
    from spacy.tokens import Doc

    doc = Doc(spacy.blank("en").vocab, words=["self-driven"], spaces=[False])
    token = doc[0]
    token.pos_ = "ADJ"
    token.tag_ = "JJ"

    trace = []
    word_type = await model._fetch_word_type(LangType.EN, token, None, trace=trace)
    assert word_type == WordType.ADJECTIVE
    assert trace[-1] == "adjective-tags"

    # With an adjective expectation the compound answers it directly.
    trace = []
    word_type = await model._fetch_word_type(
        LangType.EN, token, WordType.ADJECTIVE, trace=trace
    )
    assert word_type == WordType.ADJECTIVE
    assert trace[-1] == "hyphen-adjective"


@pytest.mark.asyncio
async def test_nlp_session_evicts_transient_strings():
    model = fetch_model()
    nlp = spacy.blank("de")
    saved_model = Model.models.get(LangType.DE)
    saved_lock = Model.locks.get(LangType.DE)
    Model.models[LangType.DE] = nlp
    Model.locks[LangType.DE] = asyncio.Lock()

    try:
        baseline = len(nlp.vocab.strings)
        async with model.nlp_session(LangType.DE):
            model.fetch_tokens(LangType.DE, "Xylophonorchester quixotisch kzt9x")
            assert len(nlp.vocab.strings) > baseline

        # The request-transient entries are evicted at session exit.
        assert len(nlp.vocab.strings) == baseline
    finally:
        if saved_model is not None:
            Model.models[LangType.DE] = saved_model
            Model.locks[LangType.DE] = saved_lock
        else:
            Model.models.pop(LangType.DE, None)
            Model.locks.pop(LangType.DE, None)


def test_rule_dynamic_is_not_shared_between_rules():
    first = Rule("1", "de", "erste", None, None)
    second = Rule("2", "de", "zweite", None, None)

    assert first.dynamic is not second.dynamic

    first.dynamic.false_positives.append("x")
    first.dynamic.subcategory = "sub"

    assert second.dynamic.false_positives == []
    assert second.dynamic.subcategory is None


def test_synthesize_gendered_pair_er_class():
    from app.nouns import synthesize_gendered_pair

    masculine, feminine = synthesize_gendered_pair("Wiener", "Wienerin")
    assert masculine["sg_nom"] == "Wiener"
    assert masculine["sg_gen"] == "Wieners"
    assert masculine["pl_nom"] == "Wiener"
    assert masculine["pl_dat"] == "Wienern"
    assert masculine["gender_1"] == "masculine"
    assert feminine["sg_dat"] == "Wienerin"
    assert feminine["pl_nom"] == "Wienerinnen"
    assert feminine["collective_noun"] is None


def test_synthesize_gendered_pair_weak_masculines():
    from app.nouns import synthesize_gendered_pair

    masculine, feminine = synthesize_gendered_pair("Kopte", "Koptin")
    assert masculine["sg_nom"] == "Kopte"
    assert masculine["sg_acc"] == "Kopten"
    assert masculine["pl_nom"] == "Kopten"
    assert feminine["pl_nom"] == "Koptinnen"

    masculine, feminine = synthesize_gendered_pair("Hacktivist", "Hacktivistin")
    assert masculine["sg_dat"] == "Hacktivisten"
    assert masculine["pl_gen"] == "Hacktivisten"
    assert feminine["sg_nom"] == "Hacktivistin"


def test_synthesize_gendered_pair_never_guesses():
    from app.nouns import synthesize_gendered_pair

    # Umlaut and other irregular pairs are not derivable from the pair alone.
    assert synthesize_gendered_pair("Arzt", "Ärztin") is None
    assert synthesize_gendered_pair("Koch", "Köchin") is None
    assert synthesize_gendered_pair("Kunde", "Kundin") is not None
    assert synthesize_gendered_pair("Steuermann", "Steuerfrau") is None


def test_synthesize_gendered_pair_refuses_weak_er_plurals():
    """Bayer/Bayerin looks exactly like Wiener/Wienerin but pluralises weakly.

    "die Bayern" against "die Wiener", with nothing in the pair to tell them
    apart, so the -er rule would invent "die Bayer".
    """
    from app.nouns import synthesize_gendered_pair

    assert synthesize_gendered_pair("Bayer", "Bayerin") is None
    assert synthesize_gendered_pair("Pommer", "Pommerin") is None
    # Compounds inherit the refusal, and the agent nouns are unaffected.
    assert synthesize_gendered_pair("Altbayer", "Altbayerin") is None
    assert synthesize_gendered_pair("Wiener", "Wienerin") is not None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "subject", ["Il", "elle", "On", "ils", "Elles", "je", "j'", "j’", "tu"]
)
async def test_french_noun_after_a_subject_pronoun_is_a_verb(subject):
    # fr_core_news_lg tags "analyse" in "Il analyse les données." as a noun,
    # so the noun rule for "analyse" matched the verb (#1365). No noun follows
    # a subject clitic directly.
    model = fetch_model()
    space = "" if subject.endswith(("'", "’")) else " "
    doc = spacy.blank("fr")(f"{subject}{space}analyse")
    assert doc[0].text == subject
    doc[0].pos_ = "PRON"
    doc[1].pos_ = "NOUN"

    assert (
        await model._fetch_word_type(LangType.FR, doc[1], WordType.NOUN)
        == WordType.VERB
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("before", ["la", "une", "Nous", "vous"])
async def test_french_noun_after_an_article_or_other_pronoun_stays_a_noun(before):
    # "nous" and "vous" can stand before a noun in apposition ("nous citoyens").
    model = fetch_model()
    doc = spacy.blank("fr")(f"{before} analyse")
    doc[1].pos_ = "NOUN"

    assert (
        await model._fetch_word_type(LangType.FR, doc[1], WordType.NOUN)
        == WordType.NOUN
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("preposition", ["Avec", "selon"])
@pytest.mark.parametrize("pronoun", ["elle", "elles"])
async def test_french_noun_after_a_stressed_pronoun_stays_a_noun(preposition, pronoun):
    # After a preposition, "elle" and "elles" are stressed pronouns, and a noun
    # can follow them ("Avec elle chef de projet, ...").
    model = fetch_model()
    doc = spacy.blank("fr")(f"{preposition} {pronoun} chef")
    doc[0].pos_ = "ADP"
    doc[2].pos_ = "NOUN"

    assert (
        await model._fetch_word_type(LangType.FR, doc[2], WordType.NOUN)
        == WordType.NOUN
    )


@pytest.mark.parametrize(
    "text,tokens",
    [
        # Gender-colon nouns and declined forms stay one word.
        ("Kund:innen", ["Kund:innen"]),
        ("Ärzt:in", ["Ärzt:in"]),
        ("jede:r", ["jede:r"]),
        ("eine:n", ["eine:n"]),
        # So do article and pronoun pairs, which the gender format switch
        # reads as one form: spaCy keeps only colons before a gender ending.
        ("Der:die", ["Der:die"]),
        ("die:den", ["die:den"]),
        ("des:der", ["des:der"]),
        ("sie:er", ["sie:er"]),
        # Forms spaCy's list of gender endings misses: the gender part inside
        # a compound, a capitalised ending, other feminine plural endings.
        ("Lehrer:innenzimmer", ["Lehrer:innenzimmer"]),
        ("Bürger:innenmeister:innen", ["Bürger:innenmeister:innen"]),
        ("Kund:Innen", ["Kund:Innen"]),
        ("Lehrer:In", ["Lehrer:In"]),
        ("Sinti:zze", ["Sinti:zze"]),
        ("Sinti:ze", ["Sinti:ze"]),
        ("Rom:nja", ["Rom:nja"]),
        # Other colons between letters stay too, also before a capital.
        ("Achtung:Bitte", ["Achtung:Bitte"]),
        ("Ort:Berlin", ["Ort:Berlin"]),
        # The other infixes between letters still split.
        ("Kunde<Lieferant", ["Kunde", "<", "Lieferant"]),
        ("a=b", ["a", "=", "b"]),
        # A trailing period is always its own token.
        ("Chef:in.", ["Chef:in", "."]),
    ],
)
def test_german_tokenizer_keeps_gender_colon_forms_whole(text, tokens):
    nlp = spacy.blank("de")
    fetch_model().tune_tokenizer(LangType.DE, nlp)
    assert [token.text for token in nlp(text)] == tokens


def test_german_tokenizer_drops_only_the_colon_rule():
    # A default rule that also split other characters would lose them too.
    dropped = [i for i in German.Defaults.infixes if _splits_colon_between_letters(i)]
    assert len(dropped) == 1
    assert re.search(dropped[0], "a<b") is None
    assert re.search(dropped[0], "a=b") is None
