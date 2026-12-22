"""French words that agree with the noun an alternative brings: articles,
possessives, adjectives and participles, verbs and subject pronouns.

A wrong edit is worse than a rewrite, so a form is made only where a rule
gives it for certain, and anything else returns ``None`` and keeps the
rewrite: a feminine outside the endings whose rule is regular, a verb
outside the regular "-er" verbs and the known irregular ones, a word next to
an elision ("s'est", "n'est"), an inverted subject ("a-t-il"), a pronominal
participle ("s'est lavé les mains"), and a sentence the parse found no verb
in. A word that agrees with an alternative that names no gender ("les
responsables") or both ("la·le responsable") takes both genders in the
user's format (``GenderFormat``)."""

import re

from spacy.tokens import Token

from app.adjectives import french_feminine
from app.gender_format import french_suffix_form
from app.models import LangType

VOWELS = "aeiouyéèêëàâîïôûùh"
# A pair written with a separator ("la·le responsable", "expert·e·s"), as
# app/sentence_fit.py recognises pairs.
WRITTEN_PAIR = re.compile(r"\w([*·:/.])\w")

# Adjective endings whose feminine french_feminine forms by a regular rule:
# "content" -> "contente", "général" -> "générale", "actif" -> "active". Any
# other ending ("seul", "sot", "malin", "favori", "long", "public") is left
# to a rewrite.
REGULAR_FEMININE_ENDINGS = (
    "é",
    "ant",
    "ent",
    "and",
    "ard",
    "al",
    "el",
    "eil",
    "ien",
    "éen",
    "on",
    "if",
    "eux",
    "et",
    "ier",
    "er",
    "eau",
    "ain",
    "ert",
    "ort",
    "ond",
    "ourd",
    "u",
)
# Adjectives with those endings whose feminine is not regular, or that do
# not change: "menteur" is "menteuse", "canon" and "marron" do not change.
IRREGULAR_FEMININES = {"canon", "marron", "bon enfant", "grognon", "chic"}
# Words ending in "-e" that do not take the plural either.
INVARIABLE = {"orange", "cerise", "olive", "kaki", "standard", "super", "sympa"}
# Participles: the feminine adds "-e" to these endings; "-s" only for the
# verbs listed, whose plural is the same word ("pris", "mis", "acquis").
PARTICIPLE_ENDINGS = ("é", "i", "u", "t")
S_PARTICIPLE_LEMMAS = ("prendre", "mettre", "quérir", "seoir")
# Participles whose ending the text does not show: "inclus" and "exclu",
# "dissous" and "résolu".
IRREGULAR_PARTICIPLE_LEMMAS = ("clure", "soudre")

# Third person present, singular and plural, of verbs outside the "-er"
# rule: the whole word.
IRREGULAR_PRESENT = {
    "est": "sont",
    "a": "ont",
    "va": "vont",
    "fait": "font",
    "peut": "peuvent",
    "veut": "veulent",
    "doit": "doivent",
    "sait": "savent",
    "dit": "disent",
    "voit": "voient",
    "croit": "croient",
}
# The same by ending, for a verb whose infinitive ends as given: (singular
# ending, plural ending, infinitive ending). "devient", "comprend",
# "permet", "inscrit".
IRREGULAR_PRESENT_ENDINGS = (
    ("vient", "viennent", "venir"),
    ("tient", "tiennent", "tenir"),
    ("prend", "prennent", "prendre"),
    ("met", "mettent", "mettre"),
    ("crit", "crivent", "crire"),
    ("connaît", "connaissent", "connaître"),
    ("paraît", "paraissent", "paraître"),
    ("part", "partent", "partir"),
    ("sort", "sortent", "sortir"),
    ("sert", "servent", "servir"),
)
# Verbs whose present the model tags as an imperfect ("défait", "tait").
PRESENT_LIKE_IMPERFECT = ("faire", "taire", "plaire")
# Words before a verb that elide before a vowel ("n'est", "s'est").
ELIDING = {"ne", "se", "me", "te", "le", "la", "que", "je", "de", "ce"}

# Articles and determiners by the noun they go with: masculine singular,
# feminine singular, plural.
DETERMINERS = (
    ("le", "la", "les"),
    ("un", "une", "des"),
    ("ce", "cette", "ces"),
    ("mon", "ma", "mes"),
    ("ton", "ta", "tes"),
    ("son", "sa", "ses"),
    ("notre", "notre", "nos"),
    ("votre", "votre", "vos"),
    ("leur", "leur", "leurs"),
)
DETERMINER_COLUMN = {"Masc": 0, "Fem": 1}
SUBJECT_PRONOUNS = {
    ("Masc", "Sing"): "il",
    ("Fem", "Sing"): "elle",
    ("Masc", "Plur"): "ils",
    ("Fem", "Plur"): "elles",
}


def single(token: Token, name: str) -> str | None:
    values = token.morph.get(name)
    return values[0] if len(values) == 1 else None


def with_case_of(word: str, original: str) -> str | None:
    """``word`` capitalised as ``original``; ``None`` for a word in capitals,
    whose new form would have to be too."""
    if len(original) > 1 and original.isupper():
        return None
    if word and original[:1].isupper():
        return word[0].upper() + word[1:]
    return word


def is_participle(token: Token) -> bool:
    return token.pos_ == "VERB" and "Part" in token.morph.get("VerbForm")


def is_pronominal(token: Token) -> bool:
    """A participle of a verb with "se" ("s'est lavé"), which agrees only
    with a direct object before it, if any."""
    return any(
        "Yes" in child.morph.get("Reflex") or child.lower_ in ("se", "s'", "s’")
        for child in token.children
    )


def feminine(base: str, token: Token) -> str | None:
    """The feminine singular of the masculine singular ``base``."""
    if base in IRREGULAR_FEMININES or base in INVARIABLE:
        return None
    if base.endswith("e"):
        return base
    if is_participle(token):
        if base.endswith(PARTICIPLE_ENDINGS):
            return base + "e"
        if base.endswith("s") and token.lemma_.endswith(S_PARTICIPLE_LEMMAS):
            return base + "e"
        return None
    if not base.endswith(REGULAR_FEMININE_ENDINGS) or base.endswith(("teur", "ou")):
        return None
    return french_feminine(base)


def masculine_plural(base: str) -> str | None:
    if base in INVARIABLE:
        return None
    if base.endswith(("s", "x")):
        return base
    # "-aux" for most, "-als" for some ("finals", "banals").
    if base.endswith("al"):
        return None
    if base.endswith("eau"):
        return base + "x"
    return base + "s"


def masculine_singular(token: Token) -> str | None:
    """The masculine singular of an adjective or participle in the
    masculine (or without a gender of its own), from its text: a
    participle's lemma is the infinitive."""
    if single(token, "Gender") == "Fem":
        return None
    text = token.text
    if single(token, "Number") != "Plur":
        return text
    if text.endswith("aux"):
        return None
    if is_participle(token):
        if text.endswith("s") and token.lemma_.endswith(S_PARTICIPLE_LEMMAS):
            return text
        return text[:-1] if text.endswith("s") else None
    if token.lemma_.lower() == text.lower():
        return text
    if text.endswith("eaux"):
        return text[:-1]
    return text[:-1] if text.endswith("s") else None


def both_genders(gender_format, base: str, female: str, plural: bool) -> str | None:
    """The masculine ``base`` and its feminine ``female`` in the user's
    ``gender_format``: "content·e", "fier·ères", "né·e·s", "contents et
    contentes"."""
    if gender_format.inclusive:
        common = 0
        while common < min(len(base), len(female)) and base[common] == female[common]:
            common += 1
        # The masculine stays whole and the separator adds what the
        # feminine changes ("fier·ère", "discret·ète"); a feminine that
        # differs more ("vieux", "vieille") has no settled form.
        if len(base) - common > 2 or (
            len(base) - common == 2 and not base.endswith(("er", "et", "f"))
        ):
            return None
        if plural and masculine_plural(base) not in (base, base + "s"):
            return None
        mark = gender_format.separator
        form = base + mark + female[common:]
        if plural:
            form += (mark if gender_format.separate_plural else "") + "s"
        return french_suffix_form(form, gender_format.suffix, mark)
    if gender_format.binary and plural:
        masculine = masculine_plural(base)
        return f"{masculine} et {female}s" if masculine else None
    return None


def names_no_gender(words: list[str], forms: dict | None) -> bool:
    """Whether the alternative ``words`` name no gender: the noun table
    lists its noun with both genders ("responsable", "collègue", "membre"),
    and only determiners that do not name one come before it ("les",
    "chaque"), as opposed to a noun whose gender is just not known to the
    rules ("l'équipe" has no row) or is named by other words ("la plupart
    des", "les nouvelles")."""
    from app.sentence_fit import french_determiners, head_word

    genders = {(forms or {}).get("gender_1"), (forms or {}).get("gender_2")}
    if not {"masculine", "feminine"} <= genders:
        return False
    head = head_word(LangType.FR, words)
    if head not in words:
        return False
    only_determiners, named = french_determiners(words[: words.index(head)], head)
    return only_determiners and named is None


def agreeing_form(
    token: Token, alternative, words: list[str], forms: dict | None, gender_format
) -> str | None:
    """The form of the adjective or participle ``token`` that agrees with
    ``alternative``: for one that names no gender ("les responsables") or
    both ("la·le responsable"), in the user's ``gender_format``."""
    # An adjective with an object is a verb the parse misread ("Les
    # directeurs président la séance").
    if any(child.dep_ in ("obj", "iobj") for child in token.children):
        return None
    if is_pronominal(token):
        return None
    # "eux-mêmes", "nouveau-né": the parts change on their own; "tout" has
    # forms of its own ("toute", "tous").
    if "-" in token.text or token.lower_ in ("tout", "tous", "toute", "toutes"):
        return None
    if is_participle(token) and token.lemma_.endswith(IRREGULAR_PARTICIPLE_LEMMAS):
        return None
    base = masculine_singular(token)
    if base is None or alternative.number is None:
        return None
    plural = alternative.number == "Plur"
    female = feminine(base, token)

    # A word that does not change with the gender ("malade", "rapide").
    if female == base:
        return masculine_plural(base) if plural else base
    if not token.morph.get("Gender"):
        return None
    if token.pos_ not in ("ADJ", "VERB"):
        return None

    if alternative.pair or alternative.gender is None:
        if alternative.pair:
            marks = {
                match.group(1)
                for word in words
                for match in WRITTEN_PAIR.finditer(word)
            }
            # Written out ("le responsable ou la responsable"), or with another
            # separator than the user's: the words would not match.
            if (
                not marks
                or gender_format is None
                or not gender_format.inclusive
                or marks != {gender_format.separator}
            ):
                return None
        if not alternative.pair and not names_no_gender(words, forms):
            return None
        if gender_format is None or female is None:
            return None
        return both_genders(gender_format, base, female, plural)
    if alternative.gender == "Fem":
        if female is None:
            return None
        return female + "s" if plural else female
    if alternative.gender == "Masc":
        return masculine_plural(base) if plural else base
    return None


def present_form(text: str, lemma: str, plural: bool) -> str | None:
    lower = text.lower()
    if plural and lower in IRREGULAR_PRESENT:
        return IRREGULAR_PRESENT[lower]
    if not plural:
        for singular, plural_form in IRREGULAR_PRESENT.items():
            if lower == plural_form:
                return singular
    for singular, plural_form, infinitive in IRREGULAR_PRESENT_ENDINGS:
        if not lemma.endswith(infinitive):
            continue
        if plural and text.endswith(singular):
            return text[: -len(singular)] + plural_form
        if not plural and text.endswith(plural_form):
            return text[: -len(plural_form)] + singular
        return None
    if lemma.endswith("er") and lemma != "aller":
        if plural and text.endswith("e"):
            return text + "nt"
        if not plural and text.endswith("ent"):
            return text[:-2]
    return None


def verb_form(token: Token, plural: bool) -> str | None:
    """The third person of the finite verb ``token`` in the other number."""
    if (
        single(token, "VerbForm") != "Fin"
        or single(token, "Person") != "3"
        or single(token, "Mood") not in ("Ind", "Cnd")
    ):
        return None
    current = single(token, "Number")
    if current is None:
        return None
    # A "finite" verb with an auxiliary is a participle the parse misread
    # ("n'a rien dit"): the auxiliary would have to change instead.
    if any(child.dep_.startswith("aux") for child in token.children):
        return None
    if (current == "Plur") == plural:
        return token.text
    # An inverted subject ("a-t-il", "décide-t-il") changes with the verb.
    if any(
        child.dep_ == "expl:subj" or child.text.startswith("-")
        for child in (*token.children, *token.head.children)
    ) or (token.i + 1 < len(token.doc) and token.doc[token.i + 1].text.startswith("-")):
        return None

    text = token.text
    lemma = token.lemma_.lower()
    tense = single(token, "Tense")
    form = None
    if tense == "Imp" or single(token, "Mood") == "Cnd":
        # The model tags some presents as imperfects ("fait", "tait"), and
        # does not always lemmatise them.
        lower = text.lower()
        if (
            (lemma.endswith(PRESENT_LIKE_IMPERFECT) and not lower.endswith("sait"))
            or lower in ("fait", "tait", "plait", "plaît")
            or (lower.endswith("fait") and not lower.endswith("ffait"))
            or lemma == lower
        ):
            return None
        if plural and text.endswith("ait"):
            form = text[:-1] + "ent"
        elif not plural and text.endswith("aient"):
            form = text[:-3] + "t"
    elif tense == "Fut":
        # The simple past of an "-er" verb, which the model tags as future
        # ("montra").
        if lemma.endswith("er") and text.lower() == lemma[:-2] + "a":
            return None
        if plural and text.endswith("ra"):
            form = text[:-1] + "ont"
        elif not plural and text.endswith("ront"):
            form = text[:-3] + "a"
    elif tense == "Pres":
        form = present_form(text, lemma, plural)
    if form is None:
        return None

    # The word before may elide: "n'est" is "ne sont", "se sont" is "s'est".
    if token.i > 0:
        before = token.doc[token.i - 1].lower_
        starts_with_vowel = form[:1].lower() in VOWELS
        if before.endswith(("'", "’")) and not starts_with_vowel:
            return None
        if before in ELIDING and starts_with_vowel:
            return None
    return with_case_of(form, text)


def coordinated(token: Token) -> bool:
    return token.dep_ == "conj" or any(child.dep_ == "conj" for child in token.children)


def has_finite_verb(head: Token) -> bool:
    """Whether the parse found a verb in ``head``'s sentence; without one,
    the verb is usually misread as an adjective or noun ("Les directeurs
    président la séance")."""
    return any(
        token.pos_ in ("VERB", "AUX") and "Fin" in token.morph.get("VerbForm")
        for token in head.sent
    )


class FrenchInflector:
    async def inflect(
        self,
        site,
        replaced,
        alternative,
        repaired,
        head,
        words,
        forms,
        gender_format=None,
    ):
        from app.sentence_fit import Role

        if alternative.number is None:
            return None
        if head.dep_ == "ROOT" or not has_finite_verb(head):
            return None
        token = site.token
        # Nouns joined by "et" or "ou" ("les chefs et cheffes") name their
        # genders in full: a word that marks gender has no single form.
        joined = any(word.lower() in ("et", "ou") for word in words)
        if joined and site.role in (
            Role.ADJECTIVE,
            Role.PREDICATE,
            Role.PRONOUN,
            Role.DETERMINER,
        ):
            return None
        if site.role in (Role.ADJECTIVE, Role.PREDICATE):
            # Coordinated adjectives ("motivé et compétent") would all have
            # to change, and only the first is a site.
            if coordinated(token):
                return None
            form = agreeing_form(token, alternative, words, forms, gender_format)
            return with_case_of(form, token.text) if form is not None else None
        if site.role in (Role.VERB, Role.RELATIVE_VERB, Role.PRONOUN_VERB):
            return verb_form(token, alternative.number == "Plur")
        if site.role == Role.PRONOUN:
            if alternative.pair:
                return None
            pronoun = SUBJECT_PRONOUNS.get((alternative.gender, alternative.number))
            return with_case_of(pronoun, token.text) if pronoun else None
        if site.role == Role.DETERMINER:
            return self.determiner(token, alternative, words)
        if site.role == Role.POSSESSIVE:
            return self.possessive(token, alternative.number == "Plur")
        return None

    @staticmethod
    def determiner(token: Token, alternative, words: list[str]) -> str | None:
        # An alternative with its own article would get two; a pair needs
        # both forms.
        if alternative.determined or alternative.pair or not words:
            return None
        text = token.text.lower()
        row = next((row for row in DETERMINERS if text in row), None)
        if row is None:
            return None
        if alternative.number == "Plur":
            form = row[2]
        else:
            column = DETERMINER_COLUMN.get(alternative.gender)
            if column is None:
                return None
            form = row[column]
            # Before a vowel: "l'", "cet", "mon amie"; left to a rewrite.
            if words[0][:1].lower() in VOWELS:
                return None
        return with_case_of(form, token.text)

    @staticmethod
    def possessive(token: Token, plural: bool) -> str | None:
        """A possessive that refers back to the noun, in its number: "son",
        "sa" -> "leur", "ses" -> "leurs" and back; the singular takes the
        gender of the noun it stands before."""
        text = token.lower_
        if plural:
            form = {"son": "leur", "sa": "leur", "ses": "leurs"}.get(text)
        elif text == "leurs":
            form = "ses"
        elif text == "leur":
            # "son" before a vowel whatever the gender ("son avis", "son
            # équipe"); before a consonant it depends on the noun's gender,
            # which the parse does not always get right ("leur fidélité").
            following = token.doc[token.i + 1] if token.i + 1 < len(token.doc) else None
            if following is not None and following.text[:1].lower() in VOWELS.replace(
                "h", ""
            ):
                form = "son"
            else:
                form = None
        else:
            form = token.text if text in ("son", "sa", "ses") else None
        return with_case_of(form, token.text) if form else None
