import spacy
from spacy.lang.en import English
from spacy.lang.de import German
from spacy.lang.fr import French

from spacy.lang.char_classes import HYPHENS

from spacy.util import compile_infix_regex, compile_suffix_regex
from spacy.lookups import Lookups
from spacy.tokens import Token, Doc
from spacy.matcher import Matcher

import asyncio
import re
from contextlib import asynccontextmanager
from logging import Logger
import json


from app.models import LangType, WordType
from app.helper import is_valid_text
from app.db import Db
from app.settings import Settings

# French subject pronouns, which stand before a verb, an object pronoun or
# "ne", never before a noun. "nous" and "vous" are left out: they can stand
# before a noun in apposition ("nous citoyens"). "elle" and "elles" are also
# stressed pronouns, which a noun can follow after a preposition ("avec elle
# chef de projet"); see FRENCH_STRESSED_PRONOUNS. app/sentence_fit.py keeps
# its own FRENCH_SUBJECT_PRONOUNS and FRENCH_STRESSED_PRONOUNS for agreement.
FRENCH_SUBJECT_CLITICS = {"je", "j'", "j’", "tu", "il", "elle", "on", "ils", "elles"}
FRENCH_STRESSED_PRONOUNS = {"elle", "elles"}


def is_after_french_subject_pronoun(token: Token) -> bool:
    """Whether the word before ``token`` is a subject pronoun: "elle" and
    "elles" after a preposition are stressed pronouns instead."""
    if token.i == 0:
        return False
    pronoun = token.doc[token.i - 1]
    lower = pronoun.text.lower()
    if lower not in FRENCH_SUBJECT_CLITICS:
        return False
    return not (
        lower in FRENCH_STRESSED_PRONOUNS
        and pronoun.i > 0
        and token.doc[pronoun.i - 1].pos_ == "ADP"
    )


Token.set_extension("word_type", default=None)
Token.set_extension("text", default=None)
Token.set_extension("start", default=None)
Token.set_extension("label", default=None)
Token.set_extension("form", default=None)
Token.set_extension("forms", default=None)
Token.set_extension("token_index_offset", default=1)
Token.set_extension("child_token", default=None)
Token.set_extension("connected_token", default=None)

with open("./training_data/lookup.json", "r") as fp:
    lemma_lookup = json.load(fp)


def _splits_colon_between_letters(infix: str) -> bool:
    """Whether a tokenizer infix pattern splits the colon in 'der:die'."""
    match = re.search(infix, "der:die")
    return match is not None and match.group() == ":"


class Model:
    settings: Settings
    loggger: Logger
    static_rules: dict
    lemma_plural_lookup: set
    # Filled in at startup once the database is available.
    ambiguous_number_lookup: dict
    db: Db

    def __init__(
        self,
        settings: Settings,
        logger: Logger,
        static_rules: dict,
        lemma_plural_lookup: set,
    ):
        self.settings = settings
        self.logger = logger
        self.static_rules = static_rules
        self.lemma_plural_lookup = lemma_plural_lookup
        self.ambiguous_number_lookup = {}
        # Filled in at startup once the database is available.
        self.de_verb_surface_forms = frozenset()
        self.de_noun_surface_forms = frozenset()

        for model_name in self.settings.models:
            lang = model_name[0:2]
            self.load_nlp_model(lang, model_name)

    adj_tags = {
        "AFX",
        "ADJA",
        "ADJD",
        "ADJ",
        "JJ",
        "JJR",
        "JJS",
    }

    pronoun_tags = [
        "PDAT",
        "PDS",
        "PIAT",
        "PIDAT",
        "PIS",
        "PPER",
        "PPOSAT",
        "PPOSS",
        "PRELAT",
        "PRELS",
        "PRF",
        "PRP$",
        "PRON",
        "PDT",
        "WP$",
        "WDT",
    ]

    models = {}
    locks = {}

    @asynccontextmanager
    async def nlp_session(self, lang: LangType):
        """Bounds per-request Vocab/StringStore growth via memory zones.

        Serialized per language: zones are process-global on the vocab, so a
        zone exiting while another request's Doc is alive would evict strings
        that Doc still references. spaCy work is GIL-bound anyway; the slow
        awaits (LanguageTool, LLM) belong outside this block. Docs created
        inside must not be used after it - extract plain data before leaving.
        """
        if not self.settings.memory_zones:
            yield
            return

        async with self.locks[lang]:
            with self.models[lang].memory_zone():
                yield

    def token_is_conjunction(self, token: Token) -> bool:
        return token.text == "," or token.pos_ == "CCONJ"

    async def fetch_word_type(
        self,
        lang: LangType,
        token: Token,
        word_type: str | None = None,
        single_word: bool = False,
        strict: bool = False,
    ) -> str:
        if word_type is None and single_word == False and strict == False:
            cache = True
            if token._.word_type is not None:
                return token._.word_type
        else:
            cache = False

        word_type = await self._fetch_word_type(
            lang,
            token,
            word_type,
            single_word,
            strict,
        )

        if cache:
            token._.word_type = word_type

        if (
            word_type in self.db.word_type_lemmas[lang]
            and token.lemma_ in self.db.word_type_lemmas[lang][word_type]
        ):
            token.lemma_ = self.db.word_type_lemmas[lang][word_type][token.lemma_]
        elif (
            lang == LangType.FR
            and word_type == WordType.ADJECTIVE
            and token.lemma_.endswith("er")
            # A participle used as an adjective (`occupé`, lemma `occuper`),
            # not an adjective that ends in -er itself (`dernier`, `premier`).
            and token.text.lower().endswith(("é", "ée", "és", "ées"))
        ):
            token.lemma_ = token.lemma_[0:-2] + "é"

        return word_type

    @staticmethod
    def _traced(trace: list | None, tag: str, word_type: str) -> str:
        """Record which branch decided, for the word-type metrics runner."""
        if trace is not None:
            trace.append(tag)
        return word_type

    async def _fetch_word_type(
        self,
        lang: LangType,
        token: Token,
        expected_word_type: str | None = None,
        single_word: bool = False,
        strict: bool = False,
        trace: list | None = None,
    ) -> str:
        """Hacky approach to fix some issues in spaCy POS detection.
        It was optimized for spaCy large models for the current rule set.
        Fine tuning the spaCy models is probably the cleaner approach.

        Every return is tagged via _traced so bin/word_type_metrics.py can
        measure which branches still earn their keep per model version."""
        # https://machinelearningknowledge.ai/tutorial-on-spacy-part-of-speech-pos-tagging/
        # https://github.com/explosion/spaCy/blob/master/spacy/glossary.py

        if token._.is_emoji:
            return self._traced(trace, "emoji", WordType.EMOJI)

        if token.pos_ == "NUM":
            if WordType.NUMBER != expected_word_type and (
                token.tag_ in ["CARD", "CD"] or "Card" in token.morph.get("NumType")
            ):
                return self._traced(trace, "cardinal", WordType.CARDINAL)

            return self._traced(trace, "number", WordType.NUMBER)

        if not is_valid_text(lang, token.text):
            return self._traced(trace, "invalid-text", "")

        if expected_word_type is None:
            expected_word_type = ""
        elif (
            expected_word_type == WordType.ARTICLE
            and token.text.lower() in self.static_rules[lang]["articles"]
        ):
            return self._traced(trace, "article-list", WordType.ARTICLE)

        if token.pos_ == "ADV":
            if WordType.ADVERB == expected_word_type:
                return self._traced(trace, "adverb-expected", WordType.ADVERB)

            if WordType.ADJECTIVE == expected_word_type:
                if lang == LangType.FR and token.text.lower().endswith("ez"):
                    # Vous l’incarnez et l’**animez** auprès de notre clientèle.
                    return self._traced(trace, "fr-ez-verb", WordType.VERB)

                return self._traced(
                    trace, "adv-as-expected-adjective", WordType.ADJECTIVE
                )

        if (
            lang == LangType.EN
            and expected_word_type
            and "-" in token.text
            and not token.text.startswith("-")
            and not token.text.endswith("-")
        ):
            # Splitting exists so "one-eyed"-class rules can match their
            # parts, which only makes sense against an expectation. In
            # auto-detect the whole-token tag is the better reading: the
            # split turns "self-driven" into a noun via "self" (measured in
            # docs/spacy-review.md, word-type branch metrics).
            # The tagger's reading of the whole compound answers the
            # expectation directly; splitting loses it. en 3.7.1 hid this by
            # tagging compounds PROPN, which matched any expectation (case:
            # 'state-of-the-art' in tests/test_lemmatizers/test_english_lemmatizer).
            if expected_word_type == WordType.ADJECTIVE and (
                token.tag_ in self.adj_tags or token.pos_ in self.adj_tags
            ):
                return self._traced(trace, "hyphen-adjective", WordType.ADJECTIVE)

            tokens = self.fetch_tokens(lang, token.text.replace("-", " "))
            word_type = await self.fetch_word_type(
                lang, tokens[0], expected_word_type, single_word
            )
            # Case: "one-eyed" => "one eyed"
            if word_type in [
                WordType.CARDINAL,
                WordType.NUMBER,
            ] and expected_word_type not in [WordType.CARDINAL, WordType.NUMBER]:
                return self._traced(
                    trace,
                    "hyphen-split-last",
                    await self.fetch_word_type(
                        lang, tokens[-1], expected_word_type, single_word
                    ),
                )

            return self._traced(trace, "hyphen-split-first", word_type)

        # UPOS wins when the two taggers disagree: the de 3.8.0 pipeline
        # emits pos=NOUN with tag=ADJD for nouns like 'Ehrgeiz' (case:
        # tests/test_general_cases/test_api_capitalize_alternatives).
        if (
            token.tag_ in self.adj_tags or token.pos_ in self.adj_tags
        ) and token.pos_ not in ("NOUN", "PROPN"):
            if lang == LangType.FR and token.text.lower().endswith("ez"):
                # Vous l’incarnez et l’**animez** auprès de notre clientèle.
                return self._traced(trace, "fr-ez-verb", WordType.VERB)

            return self._traced(trace, "adjective-tags", WordType.ADJECTIVE)

        # Predicative/adverbial adjectives carry an adjective tag (ADJD, JJ)
        # and are handled above; what reaches this point is a plain adverb.
        if token.pos_ == "ADV":
            return self._traced(trace, "adverb", WordType.ADVERB)

        if (
            lang == LangType.FR
            and token.pos_ == "NOUN"
            and is_after_french_subject_pronoun(token)
        ):
            # No noun follows a subject pronoun directly: "Il analyse les
            # données." is a verb the model tags as a noun (#1365).
            return self._traced(trace, "fr-noun-after-subject-is-verb", WordType.VERB)

        if lang == LangType.FR and expected_word_type == WordType.NOUN:
            if token.pos_ == "NOUN" or token.tag_ == "NN":
                return self._traced(trace, "fr-noun-expected", WordType.NOUN)

        if token.pos_ == "VERB":
            if (
                not strict
                and lang == LangType.DE
                and WordType.ADJECTIVE in expected_word_type
            ):
                return self._traced(
                    trace, "de-verb-as-expected-adjective", WordType.ADJECTIVE
                )

            return self._traced(trace, "verb", WordType.VERB)

        if token.pos_ in self.pronoun_tags or token.tag_ in self.pronoun_tags:
            if expected_word_type == WordType.NOUN:
                return self._traced(trace, "pronoun-as-expected-noun", WordType.NOUN)

            return self._traced(trace, "pronoun", WordType.PRONOUN)

        if token.pos_ == "NOUN" or token.tag_ == "NN":
            if lang == LangType.DE and token.text[0].islower():
                # A lowercase "noun" that the verb table knows is usually a
                # misread infinitive ("Wir wollen das abzocken"). But only
                # when the form is not also a known noun: informal lowercase
                # German ("Anlaß zur sorge", "auf kosten des...") must stay
                # a noun (measured in docs/spacy-review.md, word-type branch
                # metrics). Membership sets built at startup: no per-token
                # queries, and nothing touches the token._.forms cache,
                # which must only ever hold forms of the type the token
                # ended up as.
                word = token.text.lower()
                if (
                    word in self.de_verb_surface_forms
                    and word not in self.de_noun_surface_forms
                ):
                    return self._traced(
                        trace, "de-lowercase-noun-is-verb", WordType.VERB
                    )

            return self._traced(trace, "noun", WordType.NOUN)

        if lang == LangType.DE and token.text[0].isupper() and token.text.endswith("-"):
            return self._traced(trace, "de-dash-noun", WordType.NOUN)

        if token.tag_ == "KON" or token.pos_ == "CCONJ":
            return self._traced(trace, "conjunction", WordType.CONJUNCTION)

        if token.pos_ == "PROPN":
            return self._traced(trace, "propn-as-expected", expected_word_type)

        return self._traced(trace, "no-match", "")

    async def check_word_type(
        self,
        lang: LangType,
        token: Token,
        word_type: str = "",
        single_word: bool | None = None,
        strict: bool = False,
    ) -> bool:
        if len(word_type) == 0:
            return True

        return word_type == await self.fetch_word_type(
            lang, token, word_type, single_word, strict
        )

    def tokenize(self, text: str, lang: LangType) -> tuple:
        return tuple([i.text for i in self.models[lang].tokenizer(text)])

    # matcher to false positives
    def is_false_positive_match(
        self, false_positive_matcher: list, token_index: int, tokens: Doc, lemma: str
    ) -> bool:
        index = tokens[token_index].idx
        for _, start, end in false_positive_matcher:
            span_false = tokens[start:end]
            if tokens[start:end].lemma_ != lemma and index in range(
                span_false.start_char, span_false.end_char
            ):
                return True

        return False

    def fetch_tokens(self, lang: LangType, text: str) -> Doc:
        return self.models[lang](text.rstrip())

    # create false positives patterns based on false positives column
    def fetch_false_positive_matcher(
        self, lang: LangType, tokens: Doc, false_positives: list
    ) -> list:
        if len(false_positives) == 0:
            return []

        matcher = Matcher(self.models[lang].vocab)

        for false_positive in false_positives:
            matcher.add("FalsePositivesList", false_positive)

        return matcher(tokens)

    def tune_tokenizer(self, lang, nlp):
        """Adjust the shipped tokenizer in place rather than rebuilding it.

        de: never split a colon between letters; en/fr: keep hyphen
        compounds whole; all: always split a trailing period
        (https://github.com/explosion/spaCy/discussions/12930)."""
        if lang == LangType.DE:
            # Since spaCy 3.8.20 German keeps a colon before a gender ending
            # ('Kund:innen', 'jede:r') but still splits other colons between
            # letters. The gender format switch reads article and pronoun
            # pairs ('der:die', 'die:den') as one form too, so the colon rule
            # goes entirely.
            infixes = [
                infix
                for infix in German.Defaults.infixes
                if not _splits_colon_between_letters(infix)
            ]
            suffixes = German.Defaults.suffixes
        elif lang == LangType.EN:
            # https://spacy.io/usage/linguistic-features#tokenization
            infixes = [i for i in English.Defaults.infixes if HYPHENS not in i]
            suffixes = English.Defaults.suffixes
        elif lang == LangType.FR:
            infixes = [i for i in French.Defaults.infixes if HYPHENS not in i]
            suffixes = French.Defaults.suffixes
        else:
            return

        nlp.tokenizer.infix_finditer = compile_infix_regex(infixes).finditer
        nlp.tokenizer.suffix_search = compile_suffix_regex(
            list(suffixes) + [r"\."]
        ).search

    # Case-sensitive on purpose: lowercased matching minted person spans out
    # of "HR" and the verb "miss". The union runs in every pipeline so names
    # keep their titles across language boundaries ("Mrs. Smith" in a German
    # text). Kept in step with static_rules[lang]["salutations"], which
    # drives the LanguageTool exemptions for the same words.
    salutation_titles = [
        "Herr",
        "Herrn",
        "Frau",
        "Fräulein",
        "Hr.",
        "Fr.",
        "Mr",
        "Mr.",
        "Mrs",
        "Mrs.",
        "Ms",
        "Ms.",
        "Miss",
        "Monsieur",
        "Madame",
        "Mademoiselle",
        "M.",
        "Mme",
        "Mme.",
        "Dr",
        "Dr.",
        "Prof",
        "Prof.",
    ]

    def load_nlp_model(self, lang, spacy_model):
        model = spacy.load(spacy_model, disable=["textcat"])
        model.add_pipe("emoji", first=True)
        self.tune_tokenizer(lang, model)

        if self.settings.lemmatizer == "lookup":
            # Switch to the non-trainable lemmatizer with its tables from
            # spacy-lookups-data.
            model.remove_pipe("lemmatizer")
            lemmatizer = model.add_pipe("lemmatizer")
            lemmatizer.initialize()

        if (
            self.settings.lemmatizer == "lookup"
            and model.get_pipe("lemmatizer").mode == "lookup"
        ):
            # Merge the product lemma pins into the lemmatizer's own lookup
            # table (de/fr) - last write wins, so the pins override shipped
            # entries.
            model.get_pipe("lemmatizer").lookups.get_table("lemma_lookup").update(
                lemma_lookup[lang]
            )
        else:
            # The rule-mode lemmatizer (en) and the trained one have no
            # surface-keyed table to merge into, so the pins run as a pipe.
            model.add_pipe("custom_lemmatizer_factory", after="lemmatizer")

        # A salutation followed by a name is a person reference even where
        # the statistical NER stays silent - the de 3.8.0 model dropped bare
        # surnames like 'Herr Müller' (case:
        # tests/test_general_cases/test_api_entity_de). The entity_ruler is
        # spaCy's layer for exactly this; the ner keeps every span the ruler
        # already claimed. The optional punctuation token covers dotted
        # titles the loaded tokenizer splits ("Mrs." in a German text), and
        # PROPN+ covers multi-token names ("Herr Peter Müller"). Guarded
        # because pipelines without a ner (de_dep_news_trf) must still load.
        if "ner" in model.pipe_names:
            entity_ruler = model.add_pipe("entity_ruler", before="ner")
            entity_ruler.add_patterns(
                [
                    {
                        "label": "PERSON" if lang == LangType.EN else "PER",
                        "pattern": [
                            {"TEXT": {"IN": self.salutation_titles}},
                            {"IS_PUNCT": True, "OP": "?"},
                            {"POS": "PROPN", "OP": "+"},
                        ],
                    }
                ]
            )

        if lang == LangType.DE:
            # Gender-symbol forms (Kund:innen, Kolleg*in) are nouns wherever
            # they appear, but the de 3.8.0 tagger reads some as adjectives
            # (case: tests/test_spacy_analysis/de_gender_colon). Retire this
            # pattern when a future model passes that case without it.
            ruler = model.get_pipe("attribute_ruler")
            ruler.add(
                patterns=[[{"TEXT": {"REGEX": r"^\w+[:*·](in|innen)$"}}]],
                attrs={"POS": "NOUN", "TAG": "NN"},
            )
            model.add_pipe("german_article_agreement", last=True)

        if lang == LangType.FR and not model.vocab.vectors.shape[0]:
            # French gender format conversion confirms a word by its vector.
            self.logger.warning(
                "%s has no word vectors: French gender formats will not be"
                " converted",
                model.meta.get("name", lang),
            )

        self.models[lang] = model
        self.locks[lang] = asyncio.Lock()

    def is_number_ambiguous(self, lang: LangType, token: Token) -> bool:
        """Whether the word list cannot decide this token's number.

        True for forms that are both a singular and a plural of the same lemma,
        where the list can only ever answer plural.
        """
        return token.text in self.ambiguous_number_lookup.get(lang, ())

    def number_from_determiner(self, lang: LangType, token: Token) -> bool | None:
        """Read the number off the determiner introducing this noun.

        Preferred over the tagger for ambiguous forms because it is a fixed
        lookup: it gives the same answer whichever model is loaded, which the
        morphology does not. Returns None when no determiner settles it.
        """
        rules = self.static_rules.get(lang, {})
        plural_only = rules.get("plural_only_determiners")
        singular_only = rules.get("singular_only_determiners")

        if not plural_only and not singular_only:
            return None

        # A determiner binds only the noun phrase it opens, so walk back over
        # adjectives and stop at the first word that is not one. Running past
        # that would pick up the determiner of an earlier phrase, reading
        # "eine Arbeitskraft für unsere Kunden" as a singular Kunden.
        for index in range(token.i - 1, max(token.i - 4, token.sent.start) - 1, -1):
            previous = token.doc[index]

            word = previous.text.lower()
            if word in plural_only:
                return False
            if word in singular_only:
                return True

            if previous.pos_ not in ("ADJ", "ADV"):
                return None

        return None

    def is_token_singular(self, lang: LangType, token: Token) -> bool | None:
        plural_lookup_first = (
            False if token.text.endswith("e") and token.lemma_.endswith("er") else True
        )
        # An ambiguous form is genuinely both, so the list is not evidence and
        # must not pre-empt the reading from the surrounding sentence.
        ambiguous = self.is_number_ambiguous(lang, token)

        if (
            not ambiguous
            and plural_lookup_first
            and token.text in self.lemma_plural_lookup[lang]
        ):
            return False

        if ambiguous:
            from_determiner = self.number_from_determiner(lang, token)
            if from_determiner is not None:
                return from_determiner

        number = token.morph.get("Number")
        if number:
            is_singular = "Sing" in number

            if (
                self.settings.log_metrics
                and ambiguous
                and is_singular
                and token.text in self.lemma_plural_lookup[lang]
            ):
                # Where the two sources disagree the model decides, so record it:
                # this is the only place a different spaCy model can change the
                # number, and without a count the trade-off is invisible.
                self.logger.info(
                    "Number from morphology over word list for '%s' (%s), model '%s'",
                    token.text,
                    lang,
                    self.models[lang].meta.get("name", "unknown"),
                )

            return is_singular

        # Nothing decided it, so fall back to the list even when ambiguous:
        # a guess from the lexicon beats no answer, and this keeps the previous
        # behaviour wherever the model has no morphological reading at all.
        if token.text in self.lemma_plural_lookup[lang]:
            return False

        if lang == LangType.EN and token.pos_ == "NOUN" and token.text.endswith("s"):
            return False

        if token.text.endswith("-"):
            return False

        # Likely to happen with nouns that are anglicisms, f.e. 'Store Manager Watch"
        return None

    def is_token_plural(self, lang: LangType, token: Token) -> bool | None:
        is_singular = self.is_token_singular(lang, token)
        if is_singular is None:
            return None

        return not is_singular

    def is_false_positive(
        self,
        full_text: str | None,
        token_index: int | None,
        tokens: Doc | None,
        false_positives: list,
        window_left: int | None = None,
        window_right: int | None = None,
        case_sensitive: bool = False,
    ) -> bool:
        if len(false_positives) == 0 or full_text is None:
            return False

        if window_left is None:
            # previous 5 tokens
            i_window_min = max(0, token_index - 5)
            window_left = tokens[i_window_min].idx
        else:
            window_left = max(tokens[token_index].idx - window_left, 0)

        if window_right is None:
            # following 5 tokens
            i_window_max = min(len(tokens) - 1, token_index + 5)
            window_right = tokens[i_window_max].idx + len(tokens[i_window_max].text)
        else:
            window_right += tokens[token_index].idx

        partial_text = full_text[window_left:window_right]
        if not case_sensitive:
            partial_text = partial_text.lower()
            false_positives = list(
                map(lambda false_positive: false_positive.lower(), false_positives)
            )

        start = tokens[token_index].idx - window_left
        end = start + len(tokens[token_index].text)

        for false_positive in false_positives:
            for m in re.finditer(re.escape(false_positive), partial_text):
                if m.start() <= start and m.end() >= end:
                    return True

        return False

    def fetch_false_positive_matchers(self, lang: LangType, tokens: Doc) -> list | None:
        if "pattern_false_positives" not in self.static_rules[lang]:
            return None

        return self.fetch_false_positive_matcher(
            lang, tokens, self.static_rules[lang]["pattern_false_positives"]
        )


def custom_lemmatizer(lang):
    lemmatizer = TokenLemmatizer(lemma_lookup[lang])

    lookups = Lookups()
    lookups.add_table("lemma_lookup", lemma_lookup[lang])
    lemmatizer.lookups = lookups

    return lemmatizer


@German.factory("custom_lemmatizer_factory")
@English.factory("custom_lemmatizer_factory")
@French.factory("custom_lemmatizer_factory")
def custom_lemmatizer_factory(nlp, name):
    return custom_lemmatizer(nlp.lang)


def is_genitive_attachment(token: Token) -> bool:
    """Whether a German noun phrase is a genitive attribute, a genitive object
    or the object of a preposition, the places where `der` opens a genitive
    plural: `das Buch der Lehrer`, `wir gedenken der Lehrer`, `wegen der
    Lehrer`. A conjunct is where the phrase it is
    coordinated with is: `die Meinung der Lehrer und der Schüler`."""
    while token.dep_ == "cj" and token.head is not token:
        token = token.head
        if token.dep_ == "cd" and token.head is not token:
            token = token.head

    # A genitive attribute (`ag`), a genitive object (`og`: `wir gedenken der
    # Lehrer`), or under a preposition.
    return token.dep_ in ("ag", "og") or token.head.pos_ == "ADP"


@German.component("german_article_agreement")
def german_article_agreement(doc: Doc) -> Doc:
    """Give a masculine noun the case and number of the `der` before it.

    `der Lehrer` is a nominative singular or a genitive plural. After a
    coordination with a plural verb ("Die Lehrer*innen und der Lehrer treffen
    …") the tagger reads it as a genitive plural, sometimes even with the
    article tagged as a nominative singular. Everything downstream reads the noun, so the
    article went missing from the suggestion and the noun came out plural
    (`der Lehrerne`). Only where the noun phrase is not attached as a
    genitive does the article's reading win.
    """
    for token in doc:
        if token.pos_ != "NOUN" or token.i == 0:
            continue

        article = doc[token.i - 1]
        while article.pos_ == "ADJ" and article.i > 0:
            article = doc[article.i - 1]
        if article.lower_ != "der":
            continue

        # A masculine noun: after `der`, a feminine one is a dative singular
        # and a neuter one only ever a genitive plural.
        if (
            token.morph.get("Gender") == ["Masc"]
            and token.morph.get("Case") == ["Gen"]
            and token.morph.get("Number") == ["Plur"]
            and not is_genitive_attachment(token)
        ):
            features = token.morph.to_dict()
            features.update(Case="Nom", Number="Sing")
            token.set_morph(features)

    return doc


class TokenLemmatizer:
    def __init__(self, lemma_table):
        self.lemma_table = lemma_table

    def __call__(self, doc):
        for token in doc:
            # Overwrite the token.lemma_ if there's an entry in the data
            if token.text in self.lemma_table:
                token.lemma_ = self.lemma_table.get(token.text, token.lemma_)

        return doc
