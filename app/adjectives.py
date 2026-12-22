from spacy.tokens import Token, Doc
from inflex import Adjective

from app.settings import Settings
from app.models import LangType, WordType
from app.logger import Logger
from app.helper import check_word_case, get_target_declension_form, find_matching_form
from app.db import Db

# Determiner forms without an ending of their own. After them the adjective
# carries the ending instead ("ein höflicher Mensch", "ein kleines Team"),
# after any other form it takes the weak ending ("der höfliche Mensch").
GERMAN_DETERMINERS_WITHOUT_ENDING = {
    "ein",
    "kein",
    "mein",
    "dein",
    "sein",
    "ihr",
    "unser",
    "euer",
}
# "einzelne", the plural of "ein" in the article table, is an adjective itself,
# so one after it takes the same strong ending ("einzelne höfliche Menschen").
GERMAN_STRONG_PLURAL_DETERMINERS = {"einzelne"}
GERMAN_STRONG_PLURAL_ENDINGS = {
    "nominativ": "e",
    "akkusativ": "e",
    "dativ": "en",
    "genitiv": "er",
}
GERMAN_ADJECTIVE_ENDINGS = ("en", "em", "er", "es", "e")


def german_adjective_ending(
    article: str, case: str, gender: str | None, plural: bool
) -> str:
    """The ending of an adjective between ``article`` and its noun.

    ``case`` is a case name as used in the article table (``nominativ``,
    ``akkusativ``, ``dativ``, ``genitiv``) and ``gender`` the noun's gender
    (``masculine``, ``feminine``, ``neuter``).
    """
    article = article.lower()

    if plural:
        if article in GERMAN_STRONG_PLURAL_DETERMINERS:
            return GERMAN_STRONG_PLURAL_ENDINGS.get(case, "e")
        return "en"

    if article in GERMAN_DETERMINERS_WITHOUT_ENDING:
        if gender == "masculine" and case == "nominativ":
            return "er"
        if gender == "neuter" and case in ("nominativ", "akkusativ"):
            return "es"

    if case == "nominativ" or (
        case == "akkusativ" and gender in ("feminine", "neuter")
    ):
        return "e"

    return "en"


def german_adjective_stem(text: str, lemma: str) -> str:
    """The adjective without its ending: the lemma where it is a prefix of
    the word, otherwise the word with a known ending removed."""
    if lemma and text.lower().startswith(lemma.lower()):
        return text[: len(lemma)]

    for ending in GERMAN_ADJECTIVE_ENDINGS:
        if text.endswith(ending) and len(text) > len(ending) + 2:
            return text[: -len(ending)]

    return text


def decline_german_adjective(stem: str, ending: str) -> str:
    # "leise" + "en" is "leisen", not "leiseen".
    if stem.endswith("e") and ending.startswith("e"):
        ending = ending[1:]

    return stem + ending


def french_feminine(word: str) -> str:
    """The feminine of the French adjective ``word``, by its ending."""
    # https://www.wikifunctions.org/view/pcm/Z11591
    # See also:
    # https://vitrinelinguistique.oqlf.gouv.qc.ca/25840/banque-de-depannage-linguistique/la-grammaire/ladjectif/formation-de-ladjectif-au-feminin
    # https://la-conjugaison.nouvelobs.com/fle/les-adjectifs-qualificatifs-24.php

    # TODO expand list
    if word in [
        "antichoc",
        "cajun",
        "chic",
        "kaki",
        "standard",
        "tout-terrain",
        "zen",
    ]:
        return word

    if word.endswith("f"):
        return word[:-1] + "ve"

    if word.endswith("teur"):
        return word[:-4] + "trice"

    if word.endswith("er"):
        return word[:-2] + "ère"

    if word.endswith("x"):
        if word.endswith(("roux", "faux")):
            return word[:-1] + "sse"

        if word.endswith(("doux")):
            return word[:-1] + "ce"

        if word.endswith(("vieux")):
            return word[:-2] + "ille"

        return word[:-1] + "se"

    if word.endswith("eur"):
        if word.endswith(("érieur", "majeur", "mineur", "meilleur")):
            return word + "e"

        return word[:-1] + "se"

    if word.endswith("et"):
        if word.endswith(("inquiet", "complet", "désuet", "replet", "cret")):
            return word[:-2] + "ète"

        return word + "te"

    if word.endswith("gu"):
        return word + "ë"

    if (
        word.endswith("el")
        or word.endswith("en")
        or word.endswith("on")
        or word.endswith("eil")
        or word.endswith("ul")
    ):
        return word + word[-1] + "e"

    if word.endswith("eau"):
        return word[:-2] + "lle"

    if word.endswith("anc"):
        return word + "he"

    if word.endswith("e") or word.endswith("a"):
        return word

    return word + "e"


class Adjectives:
    settings: Settings
    logger: Logger
    db: Db

    def __init__(
        self,
        settings: Settings,
        logger: Logger,
        db: Db,
    ):
        self.settings = settings
        self.logger = logger
        self.db = db

    def align_form_adjective_english(
        self,
        target_form: str | None,
        source_text: str,
        source_lemma: str,
        target_token: Token,
        target_result: dict | None,
    ) -> str:
        # use a_token.text to handle "consulting"
        source_text_lower = source_text.lower()

        if target_form is None:
            # Fallback code
            a_adjective_lemma = Adjective(source_lemma)
            if a_adjective_lemma.is_singular() == source_text_lower:
                target_form = "singular"
            elif a_adjective_lemma.comparative() == source_text_lower:
                target_form = "comparative"
            elif a_adjective_lemma.superlative() == source_text_lower:
                target_form = "superlative"
            else:
                target_form = None

        if target_form is None:
            if self.settings.log_missing_declension and len(source_text) > 2:
                self.logger.debug(
                    "English adjective target form could not be determined",
                )

            return target_token.text

        if target_result is None:
            b_adjective = Adjective(target_token.lemma_)

            if target_form == "singular":
                text = b_adjective.singular()
            elif target_form == "comparative":
                text = b_adjective.comparative()
            elif target_form == "superlative":
                text = b_adjective.superlative()
            else:
                text = target_token.text

            if self.settings.log_missing_declension and check_word_case(
                target_token.text, False
            ):
                self.logger.debug(
                    "English adjective data missing for target form %s",
                    target_form,
                )

            return text

        text = get_target_declension_form(target_result, target_form)
        if text is None:
            if self.settings.log_missing_declension and len(target_token.text) > 2:
                self.logger.debug(
                    "English adjective target form %s missing (declensions found: %s)",
                    target_form,
                    target_result is not None,
                )

            return target_token.text

        return text

    def align_form_adjective_german(
        self,
        target_form: str,
        target_token: Token,
        target_result: dict,
    ) -> str:
        text = target_token.text
        if target_result is not None and text != target_result["base_form"]:
            return text

        # German adjectives are written in lower case. A capitalised word the
        # adjective table does not know is no German adjective but a loanword
        # or a self-designation ("Deaf", "BIPoC"), and keeps its form, as
        # "trans" does: "eine Deaf Frau", not "eine Deafe Frau".
        if target_result is None and text[:1].isupper():
            return text

        if target_form is None:
            ending = ""
        elif target_form in [
            "base_form",
            "comparative",
            "superlative",
        ]:
            text_aligned = get_target_declension_form(target_result, target_form)
            if text_aligned is not None:
                return text_aligned

            ending = ""
        else:
            ending = target_form

        if target_result is not None:
            if ending != "ste":
                if target_result["is_absolute"] == True:
                    return text
            elif target_result is not None:
                text = target_result["superlative"].removesuffix("sten")

        if len(ending) and ending[0] != "e":
            if not ending.startswith("ste"):
                ending = ""
            elif text.endswith("t") or text.endswith("s"):
                ending = "e" + ending
        elif text.endswith("e"):
            ending = ending[1:]

        return text + ending

    def align_form_adjective_french(
        self,
        target_form: str,
        target_token: Token,
    ) -> str:
        text = target_token.text

        if target_form == "performantes":
            if text.endswith("l") or text.endswith("é"):
                text += "e"

            text += "s"
        elif target_form == "ambitieuse":
            if text.endswith("é"):
                text += "e"

        return text

    async def align_form_adjective(
        self,
        lang: LangType,
        target_form: str,
        source_text: str,
        source_lemma: str,
        target_token: Token,
    ) -> str:
        if target_form == "no_change" or target_form is None:
            return target_token.text

        if lang == LangType.FR:
            return self.align_form_adjective_french(target_form, target_token)

        target_result = await self.db.fetch_declensions(
            lang, WordType.ADJECTIVE, target_token.text, target_token
        )

        if lang == LangType.DE:
            return self.align_form_adjective_german(
                target_form, target_token, target_result
            )

        return self.align_form_adjective_english(
            target_form, source_text, source_lemma, target_token, target_result
        )

    async def find_form_adjective_german(self, token_index: int, tokens: Doc):
        token = tokens[token_index]
        forms = await self.db.fetch_declensions(
            LangType.DE, WordType.ADJECTIVE, token.text, token
        )

        if forms is not None and forms["is_absolute"] == False:
            target_form = find_matching_form(forms, token.text)

            # A positive form with a declension ending can be spelled as the
            # comparative ("ein selbstständiger Projektleiter"); the ending
            # below decides it then.
            if target_form in ("comparative", "superlative") and "Pos" in (
                token.morph.get("Degree")
            ):
                target_form = None

            if target_form is not None:
                return target_form

        if len(token.text) < 2:
            ending = ""
        elif token.text.endswith("sten"):
            ending = "sten"
        elif token.text.endswith("ste"):
            ending = "ste"
        else:
            ending = token.text[-2:]
            if ending[0] != "e":
                ending = ending[1:]

        return ending

    async def find_form_adjective_english(self, token_index: int, tokens: Doc):
        token = tokens[token_index]
        forms = await self.db.fetch_declensions(
            LangType.EN, WordType.ADJECTIVE, token.text, token
        )

        if forms is not None:
            if forms["is_absolute"]:
                return "no_change"

            target_form = find_matching_form(forms, token.text)
            if target_form is not None:
                return target_form

        # Fallback code
        text_lower = token.text.lower()
        if text_lower == token.lemma_:
            target_form = "no_change"
        else:
            adjective = Adjective(token.lemma_.lower())

            if adjective.is_singular() == text_lower:
                target_form = "singular"
            elif adjective.comparative() == text_lower:
                target_form = "comparative"
            elif adjective.superlative() == text_lower:
                target_form = "superlative"
            else:
                target_form = None

        if (
            target_form is None
            and self.settings.log_missing_declension
            and len(token.text) > 2
            and check_word_case(token.text, False)
        ):
            self.logger.debug(
                "English adjective target form could not be determined",
            )

        return target_form

    def get_feminine_form_french(self, word: str):
        return french_feminine(word)
