from app.english_forms import noun_plural
from app.models import (
    LangType,
    WordType,
    Alternative,
)
from app.model import Model
from app.helper import (
    upperfirst,
    check_word_case,
    get_target_declension_form,
    find_matching_form,
    remove_gender_ending,
)
from app.db import Db
from app.settings import Settings
from app.categories import is_sub_category_enabled, make_category_advanced

from spacy.tokens import Token, Doc
from logging import Logger
from app.french_forms import (
    FRENCH_ADVERBS,
    adjective_plural,
    plural_as_written,
    declension as french_declension,
    is_adjective,
)
from app.german_compounds import GermanNouns
from app.german_forms import is_participle_noun
from pluralizefr import pluralize


def agrees_with_the_noun(token: Token, agreeing: set[int]) -> bool:
    """Whether a word after the noun of a French alternative agrees with it:
    an adjective or past participle of the noun or of a word that does,
    spelled with letters only (not a placeholder such as "((votre))"), and
    not of another gender (a noun the parse calls an adjective, "service
    clientèle", "personne lambda")."""
    if token.head.i not in agreeing or not all(
        char.isalpha() or char in "-·" for char in token.text
    ):
        return False
    gender, head_gender = token.morph.get("Gender"), token.head.morph.get("Gender")
    if gender and head_gender and gender != head_gender:
        return False
    if token.pos_ == "ADJ":
        return token.dep_ in ("amod", "acl")
    return (
        token.pos_ == "VERB"
        and token.dep_ in ("amod", "acl")
        and (
            (token.morph.get("VerbForm") == ["Part"] and token.morph.get("Tense") == ["Past"])
            # An adjective the tagger reads as a finite verb ("présente",
            # "elle présente"); not a present participle ("vivant").
            or (token.morph.get("VerbForm") == ["Fin"] and is_adjective(token.text))
        )
    )


def french_plural_tail(tokens: Doc, noun_length: int) -> tuple[str, bool]:
    """The words after the noun (its first ``noun_length`` characters) of a
    French alternative, for the plural, and whether all of them agree with
    it. The adjectives and past participles that agree take the plural
    ("personnes participantes", "personnes très pratiquantes"); a complement
    from its preposition on keeps its number ("personnes en situation de
    handicap"). Any other word the rules cannot place, such as "et", a
    present participle, "non" or a noun ("valeurs vie client"), leaves the
    whole tail as it is rather than half in the plural."""
    agreeing = {token.i for token in tokens if token.idx < noun_length}
    tail = ""
    for token in tokens:
        if token.i in agreeing:
            continue
        if agrees_with_the_noun(token, agreeing):
            agreeing.add(token.i)
            tail += french_plural(token.text) + token.whitespace_
        elif (
            token.lower_ in FRENCH_ADVERBS
            and token.head.i > token.i
            and agrees_with_the_noun(token.head, agreeing)
        ):
            tail += token.text_with_ws
        elif token.pos_ == "ADP":
            return tail + tokens.text[token.idx :], False
        else:
            return tokens.text[noun_length:].lstrip(), False
    return tail, True


def french_plural(adjective: str) -> str:
    """The plural of the French adjective (or past participle) ``adjective``
    in its gender, from French Wiktionary ("actives"; "lambda", which does
    not change); by pluralizefr's rules for one Wiktionary has no forms of."""
    return adjective_plural(adjective) or pluralize(adjective)


def french_plural_as_written(text: str, lemma: str) -> str:
    """The masculine plural of the French adjective ``lemma`` as ``text``
    has it: a plural Wiktionary lists ("idéaux", where it lists "idéals"
    first) or the regular one ("trinationaux", where it lists only
    "trinationals"); otherwise as french_plural."""
    lower = text.lower()
    if lower != lemma and lower == pluralize(lemma):
        return lower
    return plural_as_written(lower, lemma) or pluralize(lemma)


def french_noun_plural(noun: str) -> str:
    """The plural of the French noun ``noun``, from French Wiktionary; by
    pluralizefr's rules for one Wiktionary has no plural of."""
    forms = french_declension(noun)
    return (forms or {}).get("plural") or pluralize(noun)


def join_french_words(words: list[str]) -> str:
    """French words as text, with no space after an elided word ("l'équipe")."""
    text = ""
    for word in words:
        if text and not text.endswith(("'", "’")):
            text += " "
        text += word
    return text


def _synthesized_noun_forms(
    base: str, gender: str, singular: dict, plural: dict, male: str, female: str
) -> dict:
    return {
        "gender_1": gender,
        "sg_nom": singular["nom"],
        "sg_acc": singular["acc"],
        "sg_dat": singular["dat"],
        "sg_gen": singular["gen"],
        "pl_nom": plural["nom"],
        "pl_acc": plural["acc"],
        "pl_dat": plural["dat"],
        "pl_gen": plural["gen"],
        "collective_noun": None,
        "collective_noun_2": None,
        "sg_dat_2": None,
        "sg_gen_2": None,
        "base_form": base,
        "female_form": female,
        "male_form": male,
    }


# Masculines in -er whose plural is weak (-n) rather than identical to the
# singular. The gendered pair cannot distinguish them from the agent nouns,
# because both take a plain -in: Bayer/Bayerin looks exactly like
# Wiener/Wienerin. Matched as a suffix so compounds are covered.
_WEAK_ER_NOUNS = ("bayer", "pommer")


def synthesize_gendered_pair(
    male_form: str, female_form: str
) -> tuple[dict, dict] | None:
    """Declensions derived from a regular gendered pair "X~Xin".

    Only for the gendered-pair path: there the pair itself is the evidence
    that the derivation is regular. Never use this on arbitrary tokens -
    synthesizing e.g. a gender for any -er/-e word would corrupt article
    logic ("die Butter"). Returns (masculine, feminine) form dicts in the
    shape fetch_declensions returns, or None when the pair matches no
    known-regular pattern - never guess.
    """
    if male_form.lower().endswith(_WEAK_ER_NOUNS):
        # The -er rule below would give these the wrong plural, and the pair
        # does not reveal it: "der Bayer" pluralises weakly to "die Bayern"
        # where "der Wiener" gives "die Wiener", yet both form the feminine
        # with a plain -in. Refuse rather than guess.
        return None

    if male_form.endswith("er") and female_form == male_form + "in":
        # Agent nouns, and the demonyms that decline like them:
        # Wiener/Wienerin, Temposünder ...
        masculine = _synthesized_noun_forms(
            male_form,
            "masculine",
            {"nom": male_form, "acc": male_form, "dat": male_form,
             "gen": male_form + "s"},
            {"nom": male_form, "acc": male_form, "dat": male_form + "n",
             "gen": male_form},
            male_form,
            female_form,
        )
    else:
        if male_form.endswith("e") and female_form == male_form[:-1] + "in":
            # Weak masculine, n-declension: Kopte/Koptin, Guatemalteke ...
            oblique = male_form + "n"
        elif male_form.endswith(("ist", "ent", "ant")) and (
            female_form == male_form + "in"
        ):
            # Weak masculine, en-declension: Hacktivist/Hacktivistin ...
            oblique = male_form + "en"
        else:
            return None

        masculine = _synthesized_noun_forms(
            male_form,
            "masculine",
            {"nom": male_form, "acc": oblique, "dat": oblique, "gen": oblique},
            {"nom": oblique, "acc": oblique, "dat": oblique, "gen": oblique},
            male_form,
            female_form,
        )

    feminine = _synthesized_noun_forms(
        female_form,
        "feminine",
        {"nom": female_form, "acc": female_form, "dat": female_form,
         "gen": female_form},
        {"nom": female_form + "nen", "acc": female_form + "nen",
         "dat": female_form + "nen", "gen": female_form + "nen"},
        male_form,
        female_form,
    )
    return masculine, feminine


# German suffixes that German Wiktionary also has as nouns of their own,
# with another gender: "-schaft" (die Kundschaft, der Schaft), "-ei" (die
# Bäckerei, das Ei), "-lein" (das Fräulein, der Lein), "-ion", "-ist", "-ur",
# "-ade", "-ismus", "-loge" (der Psychologe, die Loge), and the feminine
# plural "-innen" read as "Rinne". A word the data lacks that ends in one is
# a derivation, not a compound with that noun, so its forms are not taken
# from it.
SUFFIX_NOUNS = {"Schaft", "Ei", "Lein", "Ion", "Ist", "Ur", "Ade", "Ismus", "Loge", "Rinne"}


class Nouns:
    settings: Settings
    logger: Logger
    static_rules: dict
    model: Model
    db: Db

    def __init__(
        self,
        settings: Settings,
        logger: Logger,
        static_rules: dict,
        model: Model,
        db: Db,
    ):
        self.settings = settings
        self.logger = logger
        self.static_rules = static_rules
        self.model = model
        self.db = db
        self.nouns = GermanNouns()

        self.noun_form_map = {
            "nominativ singular": "sg_nom",
            "dativ singular": "sg_dat",
            "akkusativ singular": "sg_acc",
            "genitiv singular": "sg_gen",
            "nominativ plural": "pl_nom",
            "dativ plural": "pl_dat",
            "akkusativ plural": "pl_acc",
            "genitiv plural": "pl_gen",
        }

    async def german_noun_lookup(
        self, text: str, token: Token | None = None, prefix: str | None = None
    ) -> dict:
        word = text
        forms = await self.db.fetch_declensions(LangType.DE, WordType.NOUN, word, token)
        if forms is not None:
            return forms

        if word.endswith("-"):
            if word.endswith("s-"):
                postfix = "s-"
            else:
                # Handle cases like: Kunde---
                postfix = "-" * (len(word) - len(word.rstrip("-")))

            word = word[0 : -1 * len(postfix)]
            forms = await self.db.fetch_declensions(
                LangType.DE, WordType.NOUN, word, token
            )
        else:
            postfix = ""

        lower = False
        if prefix is None:
            prefix = ""

        if forms is None:
            if prefix != "":
                word = upperfirst(word.removeprefix(prefix))
                lower = not prefix.endswith("-")
                forms = await self.db.fetch_declensions(
                    LangType.DE, WordType.NOUN, word, token
                )

            if forms is None:
                if "-" in word:
                    words = word.rstrip("-").split("-")
                    word = words[-1]
                    forms = await self.db.fetch_declensions(
                        LangType.DE, WordType.NOUN, word, token
                    )
                    if len(words) > 1:
                        prefix = "-".join(words[0:-1]) + "-"
                else:
                    lower = True
                    prefix = ""

                while len(word) > 3 and forms is None:
                    # Each pass has to shorten the word, or the loop never
                    # ends: parse_compound may return a word it cannot split
                    # as it is.
                    before = word
                    words = self.nouns.parse_compound(word)
                    if len(words) == 0:
                        for substring in self.static_rules[LangType.DE][
                            "german_nouns_postfix"
                        ]:
                            position = text.find(substring)
                            if position >= 0:
                                words = [text[0:position], upperfirst(text[position:])]
                                break

                        if len(words) == 0:
                            break

                    # A suffix that is also a noun of another gender is not
                    # the head ("Studierendenschaft" is no "Schaft").
                    if words[-1] in SUFFIX_NOUNS:
                        break
                    # A noun made from a participle is no compound of "Ende"
                    # ("Programmierende" is no "Ende").
                    if words[-1] == "Ende" and is_participle_noun(word):
                        break

                    # Konzernverantwortlicher gets split into 'Konzern' + 'Verantwortliche'
                    if len(words[-1]) > 3 and word[-1] != words[-1][-1]:
                        forms = await self.db.fetch_declensions(
                            LangType.DE, WordType.NOUN, words[-1] + word[-1], token
                        )

                    if forms is None:
                        word = words[-1]
                        forms = await self.db.fetch_declensions(
                            LangType.DE, WordType.NOUN, word, token
                        )
                        if forms is None and len(words) > 2:
                            word = words[-2] + words[-1].lower()
                            forms = await self.db.fetch_declensions(
                                LangType.DE, WordType.NOUN, word, token
                            )

                    if forms is not None:
                        for form in forms:
                            if forms[form] is None:
                                continue

                            ending_lower = forms[form].lower()
                            if text.endswith(ending_lower + postfix):
                                lower = True
                                prefix += text.removesuffix(ending_lower + postfix)
                                break
                    elif len(word) >= len(before):
                        break

        if forms is not None and (prefix != "" or postfix != ""):
            for form in forms:
                if not form.startswith("gender") and forms[form] is not None:
                    forms[form] = (
                        prefix
                        + (forms[form].lower() if lower else forms[form])
                        + postfix
                    )

        return forms

    async def german_noun_gender_lookup(self, word: str) -> str:
        if word.endswith("leute") or word.endswith("kraft") or word.endswith("person"):
            return "feminine"

        result = await self.german_noun_lookup(word)
        if result is None:
            gender = self.german_determine_gender_from_ending(
                word, self.static_rules[LangType.DE]["primary_german_gender_endings"]
            )

            if gender is None:
                gender = self.german_determine_gender_from_ending(
                    word,
                    self.static_rules[LangType.DE]["secondary_german_gender_endings"],
                )

            return gender

        return result["gender_1"]

    def german_determine_gender_from_ending(
        self, word: str, german_gender_endings: list
    ) -> str | None:
        for gender in german_gender_endings:
            for ending in german_gender_endings[gender]:
                if word.endswith(ending):
                    return gender

        return None

    async def find_form_noun_german(
        self, token_index: int, tokens: Doc, is_singular: bool | None = None
    ):
        token = tokens[token_index]

        if await self.model.check_word_type(
            LangType.DE, token, WordType.PRONOUN, True, True
        ):
            return "no_change"

        return await self.find_form_noun_german_text(token.text, token, is_singular)

    def fetch_german_flexion(self, token: Token) -> str | None:
        flexion = self.fetch_case(token)
        if flexion is None:
            return None

        flexion += " singular" if token.morph.get("Number") == ["Sing"] else " plural"

        return flexion

    def fetch_case(self, token: Token) -> str | None:
        match token.morph.get("Case"):
            case ["Dat"]:
                return "dativ"
            case ["Gen"]:
                return "genitiv"
            case ["Nom"]:
                return "nominativ"
            case ["Acc"]:
                return "akkusativ"

        return None

    async def find_form_noun_german_text(
        self, text: str, token: Token, is_singular: bool
    ):
        case = self.fetch_case(token)
        if case:
            flexion = case + " " + ("plural" if is_singular is False else "singular")
            return self.noun_form_map[flexion]

        stripped_text = remove_gender_ending(text)
        forms = await self.german_noun_lookup(stripped_text, token)
        if forms is None:
            if (
                self.settings.log_missing_declension
                and token.ent_type_ == ""
                and len(text) > 2
                and check_word_case(text, True)
                and not await self.model.check_word_type(
                    LangType.DE, token, WordType.PRONOUN, True, True
                )
            ):
                self.logger.debug(
                    "German noun declension not found",
                )

            return None

        target_form = find_matching_form(forms, stripped_text, is_singular)
        if (
            target_form is None
            and self.settings.log_missing_declension
            and check_word_case(text, True)
        ):
            self.logger.debug(
                "German noun target form could not be determined",
            )

        return target_form

    def is_gender_neutral(self, result: dict | None):
        if result is None:
            return False

        return (
            result["gender_1"] is not None
            and result["gender_2"] is not None
            and result["gender_1"] == "masculine"
            and result["gender_2"] == "feminine"
        )

    async def french_noun_lookup(
        self,
        disabled_categories,
        subcategory: str,
        text: str,
        token: Token,
        alternative: Alternative,
        postfix: list | None = None,
    ) -> dict:
        if text is None:
            return None

        result = await self.db.fetch_declensions(LangType.FR, WordType.NOUN, text)
        if result is None:
            if (
                not text[0].isupper()
                and WordType.NOUN == alternative.get_first_word_type()
            ):
                self.logger.debug("French noun missing")

            return None

        if (
            result["female_form"]
            and self.is_gender_neutral(result)
            and not is_sub_category_enabled(
                disabled_categories,
                make_category_advanced(subcategory),
            )
        ):
            result["female_form"] = None

        if postfix:
            singular = " " + join_french_words(postfix)
            plural, result["plural_agrees"] = french_plural_tail(
                self.model.fetch_tokens(LangType.FR, text + singular), len(text)
            )
            for key in ["base_form", "plural", "male_form", "female_form"]:
                if result[key] is None:
                    continue

                result[key] = result[key] + (
                    " " + plural if key == "plural" else singular
                )

        return result

    async def find_form_noun_english(self, is_singular: bool):
        if is_singular:
            return "no_change"

        return "plural"

    async def align_form_noun_german(
        self, target_form: str, target_token: Token, prefix: str | None = None
    ) -> str:
        # TODO determine correct form
        if target_token.text.islower() or await self.model.check_word_type(
            LangType.DE, target_token, WordType.PRONOUN, True, True
        ):
            return target_token.text

        target_result = await self.german_noun_lookup(
            target_token.text, target_token, prefix
        )

        text = get_target_declension_form(target_result, target_form)
        if text is None:
            if self.settings.log_missing_declension and check_word_case(
                target_token.text, True
            ):
                self.logger.debug(
                    "German noun target form %s missing (declensions found: %s)",
                    target_form,
                    target_result is not None,
                )

            return target_token.text

        return text

    async def align_form_noun_english(
        self, target_form: str, target_token: Token
    ) -> str:
        if target_token.text == "they":
            return target_token.text

        target_result = await self.db.fetch_declensions(
            LangType.EN, WordType.NOUN, target_token.text, target_token
        )

        text = get_target_declension_form(target_result, target_form)
        if text is None:
            if self.settings.log_missing_declension and check_word_case(
                target_token.text
            ):
                self.logger.debug(
                    "English noun plural missing (declensions found: %s)",
                    target_result is not None,
                )

            return noun_plural(target_token.text) or target_token.text

        return text

    async def align_form_noun(
        self,
        lang: LangType,
        target_form: str,
        target_token: Token,
        prefix: str | None = None,
    ) -> str:
        if target_form == "no_change" or target_form is None or lang == LangType.FR:
            return target_token.text

        if lang == LangType.DE:
            return await self.align_form_noun_german(target_form, target_token, prefix)

        return await self.align_form_noun_english(target_form, target_token)
