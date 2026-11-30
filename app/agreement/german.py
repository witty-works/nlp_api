"""German articles and adjectives for the noun an alternative brings."""

from spacy.tokens import Token

from app.adjectives import decline_german_adjective, german_adjective_ending
from app.models import Article, LangType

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


class GermanInflector:
    def __init__(self, static_rules: dict):
        self.static_rules = static_rules
        self._rows: dict[tuple[str, str], list[Article]] | None = None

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
