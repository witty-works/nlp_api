"""German nouns made from adjectives ("Angestellte", "Mitarbeitende",
"Beamter") take the ending of an adjective, which depends on what stands
before them: "Angestellter" with no article, "der Angestellte", "ein
Angestellter", "dem Angestellten". One stored form per case cannot fit
every article, so the API puts in the noun's stem with the ending for the
article in the sentence (#1380).
"""

import re

from spacy.tokens import Doc, Token

from app.german_forms import adjectival_gender, is_adjectival, is_participle_noun
from app.helper import get_target_declension_form

ARTICLE_TYPES = ("none", "definite", "indefinite")
CASES = ("nom", "acc", "dat", "gen")

# Adjective endings by article type and gender (or the plural), in the
# order nominative, accusative, dative, genitive.
ENDINGS = {
    "none": {
        "masculine": ("er", "en", "em", "en"),
        "feminine": ("e", "e", "er", "er"),
        "neuter": ("es", "es", "em", "en"),
        "plural": ("e", "e", "en", "er"),
    },
    "definite": {
        "masculine": ("e", "en", "en", "en"),
        "feminine": ("e", "e", "en", "en"),
        "neuter": ("e", "e", "en", "en"),
        "plural": ("en", "en", "en", "en"),
    },
    "indefinite": {
        "masculine": ("er", "en", "en", "en"),
        "feminine": ("e", "e", "en", "en"),
        "neuter": ("es", "es", "en", "en"),
        "plural": ("en", "en", "en", "en"),
    },
}

_ENDING = "(?:e|en|em|er|es)"
DEFINITE = re.compile(
    rf"(?:der|die|das|des|dem|den|"
    rf"(?:dies|jen|jed|welch|manch|solch|jeglich|all|beid|sämtlich){_ENDING})"
)
# A preposition joined with the definite article ("beim", "zur").
CONTRACTIONS = frozenset(
    "am an's ans aufs beim durchs fürs hinterm im ins überm ums unterm vom vorm zum zur".split()
)
INDEFINITE = re.compile(rf"(?:ein|kein|mein|dein|sein|ihr|unser|euer|eur){_ENDING}?")
STEM_ENDINGS = ("er", "es", "en", "e")


def _type_of(token: Token) -> str | None:
    text = token.text.lower()
    if text in CONTRACTIONS or DEFINITE.fullmatch(text):
        return "definite"
    if INDEFINITE.fullmatch(text):
        return "indefinite"
    return None


def _opens_relative_clause(candidate: Token, noun: Token) -> bool:
    """Whether ``candidate`` is the relative pronoun that opens the
    relative clause the noun is in ("Firmen, die Mitarbeiter suchen"),
    which the parse may attach to the noun as its article."""
    verb = noun.head
    if verb.dep_ != "rc":
        return False
    first = min(token.i for token in verb.subtree if not token.is_punct)
    return candidate.i == first


def article_type(tokens: Doc, token_index: int) -> str:
    """The type of the article before the noun at ``token_index``:
    ``"definite"`` (der, dieser, alle, beim, …), ``"indefinite"`` (ein,
    kein, mein, …) or ``"none"`` (no article, a number, "viele"). Only a
    determiner the parse attaches to the noun counts, so an adjective in
    between does not hide it and a pronoun before the noun is no article;
    a contraction counts where the noun hangs on it ("beim")."""
    token = tokens[token_index]
    candidates = [
        child
        for child in token.lefts
        if child.pos_ == "DET" and child.dep_ == "nk" and not _opens_relative_clause(child, token)
    ]
    if token.head.i < token.i and token.head.text.lower() in CONTRACTIONS:
        candidates.append(token.head)
    for candidate in candidates:
        found = _type_of(candidate)
        if found:
            return found
    return "none"


def ending(article: str, gender: str | None, case: str, number: str) -> str:
    """The adjective ending for ``article`` (one of ARTICLE_TYPES), the
    noun's ``gender`` (feminine where unknown), ``case`` (nom, acc, dat,
    gen) and ``number`` (sg, pl)."""
    if number == "pl":
        column = "plural"
    elif gender in ("masculine", "neuter"):
        column = gender
    else:
        column = "feminine"
    return ENDINGS[article][column][CASES.index(case)]


def adjectival_stem(forms: dict) -> str | None:
    """The stem of a noun made from an adjective: its dative plural without
    "-en", else its base form without its ending."""
    plural = forms.get("pl_dat") or ""
    if plural.endswith("en"):
        return plural[:-2]
    base = forms.get("base_form") or ""
    for suffix in STEM_ENDINGS:
        if base.endswith(suffix) and len(base) > len(suffix):
            return base[: -len(suffix)]
    return None


def adjectival_form(forms: dict, column: str, article: str, gender: str | None) -> str | None:
    """The form of a noun made from an adjective for a column of the noun
    table (``sg_dat``, ``pl_nom``, ``sg_gen_2``, ``base_form``) after an
    article of type ``article``."""
    if column == "base_form":
        return forms.get("base_form")
    parts = column.split("_")
    if len(parts) < 2 or parts[0] not in ("sg", "pl") or parts[1] not in CASES:
        return forms.get(column)
    stem = adjectival_stem(forms)
    if stem is None:
        return forms.get(column)
    return stem + ending(article, gender, parts[1], parts[0])


def noun_form(
    forms: dict | None, column: str, article: str, word: str | None = None
) -> str | None:
    """The form of a German noun row (app/db.py fetch_declensions) for a
    table ``column`` after an article of type ``article``: a noun made from
    an adjective gets its stem and the ending for the article, any other
    noun its stored form. Without a row, a noun ``word`` made from a
    participle ("Programmierende") takes its stem from itself."""
    if not forms and word and is_participle_noun(word):
        forms = {"base_form": word[:1].upper() + word[1:]}
    if not forms:
        return None
    base_form = forms.get("base_form") or ""
    if base_form and is_adjectival(base_form):
        gender = adjectival_gender(base_form) or forms.get("gender_1")
        form = adjectival_form(forms, column, article, gender)
        if form:
            return form
    return get_target_declension_form(forms, column)
