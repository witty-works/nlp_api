"""German articles, adjectives, verbs and pronouns for the noun an
alternative brings.

Verb forms come from rules that are certain and from the verb table as it
is: the plural of a present is its infinitive, and the singular is regular
only where the stem vowel cannot change ("entscheidet", but "gibt",
"fährt", "läuft"); otherwise only the table or a closed list of auxiliaries
and modals gives it. Anything else keeps the rewrite."""

import re

from spacy.tokens import Token

from app.adjectives import decline_german_adjective, german_adjective_ending
from app.models import Article, BasicWordType, LangType

CASES = {"Nom": "nominativ", "Acc": "akkusativ", "Dat": "dativ", "Gen": "genitiv"}
COLUMNS = {"Masc": "masculine", "Fem": "feminine", "Neut": "neuter"}
# The plural of "ein" in the article table, which an alternative in the
# plural drops instead ("einen Fachmann" -> "Fachkräfte").
INDEFINITE_PLURAL = "einzelne"
# Adjective endings without an article in front ("erfahrene Fachkräfte",
# "mit erfahrenem Personal").
STRONG_ENDINGS = {
    ("nominativ", "masculine"): "er",
    ("nominativ", "feminine"): "e",
    ("nominativ", "neuter"): "es",
    ("nominativ", "plural"): "e",
    ("akkusativ", "masculine"): "en",
    ("akkusativ", "feminine"): "e",
    ("akkusativ", "neuter"): "es",
    ("akkusativ", "plural"): "e",
    ("dativ", "masculine"): "em",
    ("dativ", "feminine"): "er",
    ("dativ", "neuter"): "em",
    ("dativ", "plural"): "en",
    ("genitiv", "masculine"): "en",
    ("genitiv", "feminine"): "er",
    ("genitiv", "neuter"): "en",
    ("genitiv", "plural"): "er",
}
ADJECTIVE_ENDINGS = {"e", "en", "em", "er", "es"}
# Third person present and past, singular and plural, outside the rules.
IRREGULAR_PRESENT = {
    "ist": "sind",
    "hat": "haben",
    "wird": "werden",
    "kann": "können",
    "muss": "müssen",
    "darf": "dürfen",
    "soll": "sollen",
    "will": "wollen",
    "mag": "mögen",
    "weiß": "wissen",
    "tut": "tun",
}
IRREGULAR_PAST = {
    "war": "waren",
    "hatte": "hatten",
    "wurde": "wurden",
    "konnte": "konnten",
    "musste": "mussten",
    "durfte": "durften",
    "sollte": "sollten",
    "wollte": "wollten",
    "mochte": "mochten",
    "wusste": "wussten",
    "tat": "taten",
}
# Stem vowels a present singular may change ("fährt", "läuft", "gibt"), and
# the one verb that changes another ("stößt").
CHANGING_VOWELS = {"a", "au", "e"}
CHANGING_VERBS = {"stoßen", "erlöschen", "verlöschen"}
VOWELS = "aeiouäöü"
VOWEL_GROUPS = re.compile(r"[aeiouäöü]+")
# Relative pronouns by case, for the masculine, feminine, neuter and plural.
RELATIVE_PRONOUNS = {
    "Nom": ("der", "die", "das", "die"),
    "Acc": ("den", "die", "das", "die"),
    "Dat": ("dem", "der", "dem", "denen"),
    "Gen": ("dessen", "deren", "dessen", "deren"),
}
SUBJECT_PRONOUNS = ("er", "sie", "es", "sie")
COLUMN = {"Masc": 0, "Fem": 1, "Neut": 2}
# Words that need a plural subject ("sind alle gekommen", "arbeiten
# zusammen", "helfen einander").
GERMAN_PLURAL_QUANTIFIERS = {"alle", "beide", "sämtlich", "sämtliche", "jeweils"}
GERMAN_PLURAL_WORDS = {"zusammen", "gemeinsam", "gegenseitig", "einig"}
ATTRIBUTIVE_DETERMINER_TAGS = {"ART", "PDAT", "PIAT", "PIDAT", "PPOSAT", "PWAT"}


def case_of(token: Token) -> str | None:
    cases = token.morph.get("Case")
    return CASES.get(cases[0]) if len(cases) == 1 else None


def column(features) -> str | None:
    """The article table column for a noun with ``features``."""
    if features.number == "Plur":
        return "plural"
    if features.number == "Sing":
        return COLUMNS.get(features.gender)
    return None


NOUN_CASE_COLUMNS = {
    "nominativ": "nom",
    "akkusativ": "acc",
    "dativ": "dat",
    "genitiv": "gen",
}


def noun_takes_case(word: str, forms: dict | None, case: str, alternative) -> bool:
    """Whether the noun ``word`` is already the form ``case`` needs, since
    the rules change only the words around it. From the noun table where it
    has the word, else only where German nouns do not change: the
    nominative, a feminine singular in any case, and a neuter singular in
    the accusative. A masculine accusative can change ("den Kollegen")."""
    plural = alternative.number == "Plur"
    if forms is not None:
        column = ("pl_" if plural else "sg_") + NOUN_CASE_COLUMNS[case]
        return word.lower() in {
            (forms.get(column) or "").lower(),
            (forms.get(column + "_2") or "").lower(),
        }

    if case == "nominativ":
        return True
    if plural:
        return False
    return alternative.gender == "Fem" or (
        alternative.gender == "Neut" and case == "akkusativ"
    )


def adjective_stem(text: str, lemma: str) -> str | None:
    """``text`` without its ending: the lemma where it is a shorter prefix
    and the rest is an ending, else the word with an ending taken off (the
    lemmatizer returns unknown words, and some known ones, as they are:
    "teamfähigen", "neue"). ``None`` for a word without an ending, such as
    one that never declines ("rosa")."""
    if (
        lemma
        and len(lemma) < len(text)
        and text.lower().startswith(lemma.lower())
        and text[len(lemma) :] in ADJECTIVE_ENDINGS
    ):
        return text[: len(lemma)]

    for ending in sorted(ADJECTIVE_ENDINGS, key=len, reverse=True):
        if text.endswith(ending) and len(text) > len(ending) + 1:
            return text[: -len(ending)]

    return None


def with_case_of(word: str, original: str) -> str:
    if word and original[:1].isupper():
        return word[0].upper() + word[1:]
    return word


def single(token: Token, name: str) -> str | None:
    values = token.morph.get(name)
    return values[0] if len(values) == 1 else None


def regular_present(lemma: str) -> str | None:
    """The third person singular present of ``lemma`` where its stem vowel
    cannot change: "entscheidet", "kommt", "bleibt", "sammelt"."""
    # "knien": stripping "-en" would leave "kni".
    if lemma in CHANGING_VERBS or (
        lemma.endswith("ien") and not lemma.endswith("eien")
    ):
        return None
    # Verbs in "-eln" and "-ern" are all weak ("sammelt", "ändert").
    if lemma.endswith(("eln", "ern")):
        return lemma[:-1] + "t"
    if lemma.endswith("en"):
        stem = lemma[:-2]
    elif lemma.endswith("n"):
        stem = lemma[:-1]
    else:
        return None
    groups = VOWEL_GROUPS.findall(stem)
    if not groups or groups[-1] in CHANGING_VOWELS:
        return None
    # "arbeitet", "öffnet", "rechnet", "zeichnet"; "wohnt", "lernt",
    # "reist", "heißt". An "h" lengthens only after a vowel ("wohn").
    lengthened = len(stem) > 2 and stem[-2] == "h" and stem[-3] in VOWELS
    if stem.endswith(("d", "t")) or (
        stem[-1] in "mn"
        and len(stem) > 1
        and stem[-2] not in VOWELS + "lrmn"
        and not lengthened
    ):
        return stem + "et"
    return stem + "t"


def relative_pronoun(verb: Token) -> Token | None:
    """The relative pronoun of the clause ``verb`` heads, wherever the parse
    attaches it ("der Erfahrung mitbringt" hangs "der" off "Erfahrung")."""
    return next(
        (word for word in verb.subtree if "Rel" in word.morph.get("PronType")), None
    )


def relative_clause_is_the_nouns(pronoun: Token, head: Token, replaced) -> bool:
    """Whether the relative clause of ``pronoun`` is about the noun: its own
    gender and number match the noun's, and no genitive or prepositional
    noun stands between ("der Chef der Firmen, die wachsen")."""
    number = single(pronoun, "Number")
    gender = single(pronoun, "Gender")
    if number is not None and replaced.number is not None and number != replaced.number:
        return False
    if (
        gender is not None
        and replaced.number == "Sing"
        and replaced.gender is not None
        and gender != replaced.gender
    ):
        return False
    return not any(
        child.dep_ in ("ag", "pg", "mnr") and head.i < child.i < pronoun.i
        for child in head.children
    )


def needs_a_plural(head: Token) -> bool:
    """Whether the sentence holds a word that needs a plural subject, which a
    change to the singular would leave behind: a floating "alle" or "beide",
    "zusammen", "gemeinsam", "einander" and its compounds, "zu zweit"."""
    lower = [word.lower_ for word in head.sent]
    if any(
        word.lower_ in GERMAN_PLURAL_QUANTIFIERS and word.i > head.i
        for word in head.sent
    ):
        return True
    if any(word in GERMAN_PLURAL_WORDS or word.endswith("einander") for word in lower):
        return True
    return any(
        first == "zu" and second in ("zweit", "dritt", "viert")
        for first, second in zip(lower, lower[1:])
    )


def has_noun_complement(head: Token) -> bool:
    """Whether the noun's own clause describes it with another noun: a
    predicate ("ist Ingenieur", "ist einer von uns") or a complement after
    "als" ("arbeitet als Projektleiter"), on the verb the noun is the
    subject of."""
    if head.dep_ != "sb":
        return False
    verb = head.head
    # A participle or infinitive belongs to the clause, a reported clause
    # with a subject of its own ("sagt, das ist ein Problem") does not.
    clause = [verb] + [
        child
        for child in verb.children
        if child.dep_ == "oc" and not any(c.dep_ == "sb" for c in child.children)
    ]
    return any(
        (word.dep_ == "pd" and word.pos_ in ("NOUN", "PROPN", "PRON"))
        or (
            word.lower_ == "als"
            and any(child.pos_ in ("NOUN", "PROPN") for child in word.children)
        )
        for holder in clause
        for word in holder.children
        if word.i != head.i
    )


def verb_column(forms: dict | None, name: str, written: str) -> str | None:
    """A column of the verb table as ``written`` has it. The table writes a
    separable verb in main-clause order ("bringt mit"): the verb alone where
    the particle stands apart ("bringt ... mit"), and the particle and verb
    as one word where the token holds both ("..., der mitbringt")."""
    value = (forms or {}).get(name)
    if not value:
        return None
    verb, _, particle = value.partition(" ")
    if particle and written.startswith(particle):
        return particle + verb
    return verb


class GermanInflector:
    def __init__(self, static_rules: dict, db=None):
        self.static_rules = static_rules
        self.db = db
        self._rows: dict[tuple[str, str], list[Article]] | None = None

    async def verb_forms(self, lemma: str) -> dict | None:
        """The verb table's row for ``lemma``, if it has one."""
        if self.db is None:
            return None
        forms = await self.db.fetch_declensions(LangType.DE, BasicWordType.VERB, lemma)
        return forms if forms and forms.get("base_form") == lemma else None

    async def singular_present(self, lemma: str, written: str = "") -> str | None:
        """The third person singular present of ``lemma``, for a token
        ``written`` as it is (see ``verb_column``)."""
        for singular, plural in IRREGULAR_PRESENT.items():
            if lemma == plural:
                return singular
        form = verb_column(await self.verb_forms(lemma), "present_pronoun", written)
        return form or regular_present(lemma)

    async def verb_form(self, token: Token, plural: bool) -> str | None:
        """The finite verb ``token`` for a third person subject in the given
        number."""
        if (
            single(token, "VerbForm") != "Fin"
            or single(token, "Mood") != "Ind"
            or single(token, "Person") != "3"
        ):
            return None
        number = single(token, "Number")
        if number is None:
            return None
        if (number == "Plur") == plural:
            return token.text
        lower = token.lower_
        # A verb first in a question can come with a capitalised lemma.
        lemma = token.lemma_.lower()
        tense = single(token, "Tense")
        if tense == "Pres":
            if plural:
                if lower in IRREGULAR_PRESENT:
                    return with_case_of(IRREGULAR_PRESENT[lower], token.text)
                # The lemma is the plural, where it gives this singular.
                if await self.singular_present(lemma, lower) != lower:
                    return None
                return with_case_of(lemma, token.text)
            for singular, plural_form in IRREGULAR_PRESENT.items():
                if lower == plural_form:
                    return with_case_of(singular, token.text)
            if lower != lemma:
                return None
            form = await self.singular_present(lemma, lower)
            return with_case_of(form, token.text) if form else None
        if tense == "Past":
            if plural:
                form = IRREGULAR_PAST.get(lower) or (
                    lower + ("n" if lower.endswith("e") else "en")
                )
                return with_case_of(form, token.text)
            for singular, plural_form in IRREGULAR_PAST.items():
                if lower == plural_form:
                    return with_case_of(singular, token.text)
            form = verb_column(await self.verb_forms(lemma), "past_tense_ich", lower)
            # Only where the token is that past's plural ("leiteten").
            if form and lower in (form + "n", form + "en"):
                return with_case_of(form, token.text)
            # A weak past: "sagten" from "sagen", "arbeiteten" from "arbeiten".
            stem = lemma[:-2] if lemma.endswith("en") else None
            if stem and lower in (stem + "ten", stem + "eten"):
                return with_case_of(lower[:-1], token.text)
            return None
        return None

    @staticmethod
    def pronoun(token: Token, alternative, table) -> str | None:
        """``token`` from ``table`` (masculine, feminine, neuter, plural) for
        the alternative's gender and number."""
        if alternative.pair or alternative.number is None:
            return None
        if alternative.number == "Plur":
            return with_case_of(table[3], token.text)
        column = COLUMN.get(alternative.gender)
        return with_case_of(table[column], token.text) if column is not None else None

    async def inflect_clause_word(self, site, replaced, alternative, head):
        """Verbs and pronouns that agree with the noun as a subject."""
        from app.sentence_fit import Role

        token = site.token
        changes = (alternative.gender, alternative.number) != (
            replaced.gender,
            replaced.number,
        )
        if site.role in (Role.RELATIVE_PRONOUN, Role.RELATIVE_VERB):
            pronoun = (
                token if site.role == Role.RELATIVE_PRONOUN else relative_pronoun(token)
            )
            if pronoun is None or not relative_clause_is_the_nouns(
                pronoun, head, replaced
            ):
                return None
            # A predicate in the relative clause ("der ein Teamplayer ist").
            if changes and has_noun_complement(pronoun):
                return None
        if site.role in (Role.PRONOUN, Role.PRONOUN_VERB):
            subject = (
                token
                if site.role == Role.PRONOUN
                else next((c for c in token.children if c.dep_ == "sb"), None)
            )
            # A predicate in the coordinated clause ("und er ist ein Vorbild").
            if changes and subject is not None and has_noun_complement(subject):
                return None
        if site.role in (Role.VERB, Role.RELATIVE_VERB, Role.PRONOUN_VERB):
            if alternative.number is None:
                return None
            if site.role == Role.VERB and not any(
                child.i == head.i for child in token.children
            ):
                # The subject hangs off another word: not the noun's verb.
                if not any(
                    child.dep_ == "sb" and child.i == head.i for child in token.subtree
                ):
                    return None
            return await self.verb_form(token, alternative.number == "Plur")
        if site.role == Role.RELATIVE_PRONOUN:
            case = single(token, "Case")
            if case not in RELATIVE_PRONOUNS:
                return None
            return self.pronoun(token, alternative, RELATIVE_PRONOUNS[case])
        if site.role == Role.PRONOUN:
            if single(token, "Case") != "Nom":
                return None
            return self.pronoun(token, alternative, SUBJECT_PRONOUNS)
        return None

    @property
    def rows(self) -> dict[tuple[str, str], list[Article]]:
        """The rows of training_data/de/articles.csv, by each of their forms
        and the case name; built on first use, once the tables are loaded."""
        if self._rows is None:
            self._rows = self.index(self.static_rules)
        return self._rows

    @staticmethod
    def index(static_rules: dict) -> dict[tuple[str, str], list[Article]]:
        rows: dict[tuple[str, str], list[Article]] = {}
        seen = set()
        for table in ("masculine_articles", "feminine_articles", "neuter_articles"):
            for by_case in static_rules[LangType.DE][table].values():
                for article in by_case.values():
                    if id(article) in seen:
                        continue
                    seen.add(id(article))
                    for form in {
                        article.masculine,
                        article.feminine,
                        article.neuter,
                        article.plural,
                    }:
                        if form:
                            rows.setdefault((form.lower(), article.form), []).append(
                                article
                            )
        return rows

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

        # Text in capitals would need its new words in capitals too, and the
        # parse reads it less well ("SEINEM").
        if len(head.text) > 1 and head.text.isupper():
            return None
        if (
            replaced.number == "Plur"
            and alternative.number == "Sing"
            and needs_a_plural(head)
        ):
            return None
        # A noun or pronoun predicate keeps the old gender and number ("ist
        # Ingenieur", "ist einer von uns"), and so does a complement after
        # "als" ("arbeitet als Projektleiter").
        if (alternative.gender, alternative.number) != (
            replaced.gender,
            replaced.number,
        ) and has_noun_complement(head):
            return None
        if site.role not in (Role.DETERMINER, Role.ADJECTIVE):
            return await self.inflect_clause_word(site, replaced, alternative, head)
        if alternative.pair or alternative.adjectival:
            return None
        # Only an alternative that is just a noun: its own adjectives and
        # articles would need declining too ("des medizinischen Teams").
        if len(words) != 1:
            return None
        # "vom", "zum", "im" hold the article: changing it means splitting
        # the preposition ("von der Regel").
        if head.head.tag_ == "APPRART" or any(
            child.tag_ == "APPRART" for child in head.children
        ):
            return None
        # A parse that gives the word another case than its noun is unsure.
        case = case_of(site.token)
        if case is None or case != case_of(head):
            return None
        if not noun_takes_case(words[0], forms, case, alternative):
            return None
        # A determiner shared by coordinated nouns ("die Lehrer und Schüler")
        # would leave the other noun without one.
        if any(child.dep_ == "cd" for child in head.children):
            return None
        # Every adjective in front of the noun has to hang off it, or it
        # would keep its old ending ("einen guten, erfahrenen", where
        # "erfahrenen" hangs off "guten").
        if any(
            word.tag_ == "ADJA" and word.head != head
            for word in head.doc[head.left_edge.i : head.i]
        ):
            return None

        if site.role == Role.DETERMINER:
            return self.determiner(site.token, replaced, alternative, head)
        if site.role == Role.ADJECTIVE:
            return self.adjective(site.token, alternative, repaired, head)
        return None

    def determiner(
        self, token: Token, replaced, alternative, head: Token
    ) -> str | None:
        case = case_of(token)
        source, target = column(replaced), column(alternative)
        if case is None or source is None or target is None:
            return None

        text = token.text.lower()
        forms = {
            getattr(row, target)
            for row in self.rows.get((text, case), [])
            if (getattr(row, source) or "").lower() == text
        }
        forms.discard(None)
        if not forms:
            return None
        # Spelling variants of one article ("unsre", "unsere") take the full
        # one; forms of different words ("ihrer" of "ihr" and of "sie") are
        # left to the LLM.
        if len({form[:3] for form in forms}) > 1:
            return None
        form = max(forms, key=lambda form: (len(form), form))
        if not form:
            return None
        # The table gives "alle" as the plural of "jeder" in every case; the
        # dative and genitive are "allen", "aller".
        if form == "alle" and case in ("dativ", "genitiv"):
            return None
        if form == INDEFINITE_PLURAL:
            # A genitive plural without an article needs an adjective to
            # show its case ("erfahrener Fachkräfte").
            if case == "genitiv" and not any(
                child.tag_ == "ADJA" and child.i > token.i for child in head.children
            ):
                return None
            return ""

        return with_case_of(form, token.text)

    def adjective(self, token: Token, alternative, repaired, head) -> str | None:
        case = case_of(token)
        target = column(alternative)
        # A comparative or superlative keeps more than its ending.
        if case is None or target is None or token.morph.get("Degree") != ["Pos"]:
            return None
        # Coordinated adjectives ("erfahrenen und motivierten") would need
        # every one of them changed.
        if token.dep_ == "cj" or any(
            child.dep_ in ("cd", "cj") for child in token.children
        ):
            return None
        # An article the parse does not attach to the noun still decides the
        # ending ("einen 😀 erfahrenen", where "einen" hangs off the emoji).
        if any(
            word.tag_ in ATTRIBUTIVE_DETERMINER_TAGS and word.head != head
            for word in token.doc[head.left_edge.i : token.i]
        ):
            return None

        determiners = [
            child
            for child in head.children
            if child.i < token.i and child.tag_ in ATTRIBUTIVE_DETERMINER_TAGS
        ]
        article = ""
        if determiners:
            determiner = determiners[-1]
            article = repaired.get(determiner.i, determiner.text)

        plural = target == "plural"
        if article:
            ending = german_adjective_ending(
                article, case, None if plural else target, plural
            )
        else:
            ending = STRONG_ENDINGS[(case, target)]

        stem = adjective_stem(token.text, token.lemma_)
        if stem is None:
            return None
        return with_case_of(decline_german_adjective(stem, ending), token.text)
