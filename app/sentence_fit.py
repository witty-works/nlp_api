"""Whether an alternative fits the sentence it is put into.

The words that have to agree with a flagged noun are found by following
named dependency relations from the noun in the parse the check already has.
The sentence is never scanned: a word the parse does not link to the noun
through one of these relations is not seen.
"""

import re
from collections import OrderedDict
from dataclasses import dataclass, field
from enum import StrEnum

from inflex import Noun

from app.agreement.english import indefinite_article
from spacy.tokens import Doc, Token

from app.adjectives import (
    FRENCH_GENDER_INVARIABLE,
    french_adjective_agreement,
    german_adjective_stands_without_ending,
    is_uninflected_french,
)
from app.agreement.german import (
    ADJECTIVE_ENDINGS,
    adjective_stem,
    case_of,
    noun_takes_case,
)
from app.models import Alternative, BasicWordType, LangType, PluralizationType


class Role(StrEnum):
    # Articles, determiners and possessives of the noun.
    DETERMINER = "determiner"
    ADJECTIVE = "adjective"
    RELATIVE_PRONOUN = "relative_pronoun"
    RELATIVE_VERB = "relative_verb"
    VERB = "verb"
    PREDICATE = "predicate"
    PRONOUN = "pronoun"
    PRONOUN_VERB = "pronoun_verb"
    # A possessive that refers back to the noun ("Le directeur prend sa
    # décision"): it follows the noun's number ("leur décision").
    POSSESSIVE = "possessive"
    # English "a" or "an" before an alternative that starts with another
    # sound ("an officer").
    INDEFINITE_ARTICLE = "indefinite_article"
    # An English gendered pronoun the rules do not follow ("signs his
    # letters", "says that he will"), which may refer to the noun.
    REFERENCE = "reference"
    # The flagged noun itself, where a pronoun alternative would have to take
    # its case ("Wir danken allen", "We hired them").
    CASE = "case"
    # The flagged noun itself, a plural without an article, where a singular
    # alternative would need one ("Wir suchen Mitarbeiter" -> "Fachkraft").
    ARTICLE = "article"
    # A relation whose word was not found, such as a relative clause without
    # a recognisable pronoun.
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Site:
    token: Token
    role: Role


@dataclass(frozen=True)
class Features:
    gender: str | None  # "Masc", "Fem", "Neut"
    number: str | None  # "Sing", "Plur"
    pair: bool = False
    # Declined like an adjective, so its form depends on the article
    # ("die Mitarbeitenden", "Mitarbeitende").
    adjectival: bool = False
    # A pronoun or determiner that stands for the whole noun phrase ("alle",
    # "they") and takes the noun's case.
    pronoun: bool = False
    # Starts with its own article or determiner ("eine Fachkraft").
    determined: bool = False


SUBJECT_DEPS = {
    LangType.DE: {"sb"},
    LangType.EN: {"nsubj", "nsubjpass"},
    LangType.FR: {"nsubj", "nsubj:pass"},
}
NOUN_DEPS = {
    LangType.DE: {"nk"},
    LangType.EN: {"det", "poss"},
    LangType.FR: {"det", "amod", "acl"},
}
RELATIVE_DEPS = {
    LangType.DE: {"rc"},
    LangType.EN: {"relcl"},
    LangType.FR: {"acl:relcl"},
}
# The English model gives relative pronouns no PronType, only a tag.
ENGLISH_RELATIVE_TAGS = {"WDT", "WP", "WP$"}
ENGLISH_GENDERED_PRONOUNS = {"he", "she"}
# Every gendered pronoun form, which may refer to a gendered noun.
ENGLISH_GENDERED_REFERENCES = {
    "he",
    "she",
    "him",
    "her",
    "his",
    "hers",
    "himself",
    "herself",
}
# The French model leaves PronType off some subject pronouns ("il").
FRENCH_SUBJECT_PRONOUNS = {"il", "elle", "ils", "elles"}


def single_feature(token: Token, name: str) -> str | None:
    values = token.morph.get(name)
    return values[0] if len(values) == 1 else None


def token_features(token: Token) -> Features:
    return Features(single_feature(token, "Gender"), single_feature(token, "Number"))


def span_head(doc: Doc, start: int, end: int) -> Token | None:
    """The noun a finding at the character offsets ``start``..``end`` of
    ``doc.text`` is about, or ``None`` when it is not about a noun."""
    if start >= end:
        return None

    span = doc.char_span(start, end, alignment_mode="expand")
    if span is None or len(span) == 0:
        return None

    if span.root.pos_ not in ("NOUN", "PROPN"):
        return None

    return span.root


def is_finite(token: Token) -> bool:
    return "Fin" in token.morph.get("VerbForm")


def finite_verb(lang: LangType, verb: Token) -> Token | None:
    """The word of ``verb``'s clause that agrees with its subject: the verb
    itself when it is finite, else its finite auxiliary."""
    if is_finite(verb):
        return verb

    if lang == LangType.DE:
        # In the German parse the finite auxiliary is the clause's head.
        return None

    for child in verb.children:
        if (child.dep_.startswith("aux") or child.dep_ == "cop") and is_finite(child):
            return child

    return None


def has_subject(lang: LangType, verb: Token) -> bool:
    return any(child.dep_ in SUBJECT_DEPS[lang] for child in verb.children)


def subject_of(lang: LangType, verb: Token) -> Token | None:
    return next(
        (child for child in verb.children if child.dep_ in SUBJECT_DEPS[lang]), None
    )


def coordinated(lang: LangType, token: Token) -> list[Token]:
    """The words coordinated with ``token``: in German through ``cd`` and its
    ``cj`` child, elsewhere through ``conj``."""
    if lang == LangType.DE:
        return [
            conjunct
            for child in token.children
            if child.dep_ == "cd"
            for conjunct in child.children
            if conjunct.dep_ == "cj"
        ]

    return [child for child in token.children if child.dep_ == "conj"]


def is_relative_pronoun(lang: LangType, token: Token) -> bool:
    if "Rel" in token.morph.get("PronType"):
        return True

    return lang == LangType.EN and token.tag_ in ENGLISH_RELATIVE_TAGS


# STTS tags of German words that agree with the noun they stand before,
# whatever relation the parse gives them ("lieber Kollege" can come as mo).
GERMAN_ATTRIBUTIVE_TAGS = {"ADJA", "ART", "PDAT", "PIAT", "PIDAT", "PPOSAT", "PWAT"}


def noun_sites(lang: LangType, head: Token) -> list[Site]:
    sites = []
    for child in head.children:
        # "du", "au": an article joined to a preposition, which the rules do
        # not split ("de la direction").
        if (
            lang == LangType.FR
            and child.pos_ == "ADP"
            and "Art" in child.morph.get("PronType")
        ):
            sites.append(Site(child, Role.UNKNOWN))
            continue
        if child.dep_ not in NOUN_DEPS[lang] and not (
            lang == LangType.DE
            and child.i < head.i
            and child.tag_ in GERMAN_ATTRIBUTIVE_TAGS
        ):
            continue

        if lang == LangType.FR and (
            repeats_the_subject(child) or child.text.endswith(("'", "’"))
        ):
            # "eux-mêmes", "tout": forms the rules do not make; "l'": an
            # elided article, which a noun starting with a consonant would
            # need whole ("L'auteur" -> "Le dramaturge").
            sites.append(Site(child, Role.UNKNOWN))
        elif child.pos_ == "DET" or "Poss=Yes" in str(child.morph):
            sites.append(Site(child, Role.DETERMINER))
        elif lang == LangType.EN:
            continue
        elif (
            lang == LangType.FR
            and child.dep_ == "amod"
            and child.pos_ not in ("ADJ", "VERB")
            and (child.morph.get("Gender") or child.morph.get("Number"))
        ):
            # An adjective the parse calls a noun ("Les directeurs, contents,
            # signent"): it agrees, but the rules do not know its forms.
            sites.append(Site(child, Role.UNKNOWN))
        elif child.pos_ == "ADJ" or (
            lang == LangType.FR
            and child.pos_ == "VERB"
            and "Part" in child.morph.get("VerbForm")
        ):
            sites.append(Site(child, Role.ADJECTIVE))

    return sites


def relative_sites(lang: LangType, head: Token) -> list[Site]:
    sites = []
    for clause in head.children:
        if clause.dep_ not in RELATIVE_DEPS[lang]:
            continue

        pronoun = next(
            (
                word
                for child in clause.children
                for word in (child, *child.children)
                if is_relative_pronoun(lang, word)
            ),
            None,
        )
        if pronoun is None:
            sites.append(Site(clause, Role.UNKNOWN))
            continue

        sites.append(Site(pronoun, Role.RELATIVE_PRONOUN))
        # The German parse sometimes hangs a subject "der" off the next noun
        # ("der Erfahrung mitbringt"); its case still makes it the subject.
        is_subject = (
            pronoun.head == clause and pronoun.dep_ in SUBJECT_DEPS[lang]
        ) or (lang == LangType.DE and pronoun.morph.get("Case") == ["Nom"])
        if is_subject:
            verb = finite_verb(lang, clause)
            sites.append(
                Site(verb, Role.RELATIVE_VERB)
                if verb is not None
                else Site(clause, Role.UNKNOWN)
            )
            if lang == LangType.FR:
                sites.extend(
                    Site(predicate, Role.PREDICATE)
                    for predicate in french_predicates(clause)
                )
        elif (
            lang == LangType.FR
            and is_participle_or_adjective(clause)
            and clause.morph.get("Gender")
        ):
            # "Les directeurs que nous avons vus": the participle agrees with
            # the object before it.
            sites.append(Site(clause, Role.PREDICATE))

    return sites


def agrees_with(lang: LangType, pronoun: Token, noun: Features) -> bool:
    """Whether a subject ``pronoun`` of a coordinated clause refers back to
    a noun with the features ``noun``."""
    if pronoun.pos_ != "PRON" or not (
        "Prs" in pronoun.morph.get("PronType")
        or (lang == LangType.FR and pronoun.lower_ in FRENCH_SUBJECT_PRONOUNS)
    ):
        return False

    if lang == LangType.EN:
        return pronoun.lower_ in ENGLISH_GENDERED_PRONOUNS

    if "3" not in pronoun.morph.get("Person"):
        return False

    features = token_features(pronoun)
    return features.gender == noun.gender and features.number == noun.number


def verb_sites(lang: LangType, head: Token) -> list[Site]:
    # A coordinated subject ("Der Herr und die Dame") already makes the verb
    # plural, whatever replaces one of its nouns.
    if head.dep_ not in SUBJECT_DEPS[lang] or coordinated(lang, head):
        return []

    verb = finite_verb(lang, head.head)
    if verb is None:
        return [Site(head.head, Role.UNKNOWN)]

    sites = [Site(verb, Role.VERB)]
    noun = token_features(head)
    for conjunct in coordinated(lang, head.head):
        # A conjunct of a conjunct ("vient, voit et signe", "reads and signs
        # it and files it") is not followed.
        if lang in (LangType.FR, LangType.EN):
            sites.extend(
                Site(nested, Role.UNKNOWN) for nested in coordinated(lang, conjunct)
            )
        conjunct_verb = finite_verb(lang, conjunct)
        subject = subject_of(lang, conjunct)
        # The French model parses some subject pronouns as expletives ("et
        # il est content"), and an impersonal "il" ("et il pleut") the same:
        # which one it is, is not known.
        if lang == LangType.FR and any(
            child.dep_ == "expl:subj" for child in conjunct.children
        ):
            sites.append(Site(conjunct, Role.UNKNOWN))
            continue
        if subject is None:
            sites.append(
                Site(conjunct_verb, Role.VERB)
                if conjunct_verb is not None
                else Site(conjunct, Role.UNKNOWN)
            )
        elif agrees_with(lang, subject, noun):
            sites.append(Site(subject, Role.PRONOUN))
            sites.append(
                Site(conjunct_verb, Role.PRONOUN_VERB)
                if conjunct_verb is not None
                else Site(conjunct, Role.UNKNOWN)
            )
        else:
            continue
        # Its predicates agree too ("et il est content").
        if lang == LangType.FR:
            sites.extend(
                Site(predicate, Role.PREDICATE)
                for predicate in french_predicates(conjunct)
            )

    return sites


# French verbs whose complement agrees with the subject like a predicate.
FRENCH_COPULA_LIKE = {"sembler", "devenir", "rester", "paraître", "demeurer"}


def is_participle_or_adjective(token: Token) -> bool:
    return token.pos_ == "ADJ" or (
        token.pos_ == "VERB" and "Part" in token.morph.get("VerbForm")
    )


def french_predicates(verb: Token) -> list[Token]:
    """The words of ``verb``'s clause that agree with its subject in French:
    an adjective or participle after "être" ("est content", "est venu",
    "s'est trompé"; not "a décidé"), and the complement of "sembler" and
    its kind."""
    predicates = []
    if is_participle_or_adjective(verb) and any(
        child.dep_ in ("cop", "aux:pass")
        or (child.dep_.startswith("aux") and child.lemma_ == "être")
        for child in verb.children
    ):
        predicates.append(verb)
    elif any(child.dep_ == "cop" for child in verb.children):
        # The model parses some predicates after "être" as nouns ("sont
        # partis", "sont contents"), and "là" as an adverb with "tous" below
        # it: whatever carries a gender there agrees.
        if verb.morph.get("Gender"):
            predicates.append(verb)
        predicates.extend(
            child
            for child in verb.children
            if child.dep_ in ("amod", "det")
            and child.pos_ in ("ADJ", "DET")
            and child.morph.get("Gender")
        )

    if verb.lemma_ in FRENCH_COPULA_LIKE:
        predicates.extend(
            child
            for child in verb.children
            if child.dep_ == "xcomp" and is_participle_or_adjective(child)
        )

    return predicates


def predicate_sites(lang: LangType, head: Token) -> list[Site]:
    # A coordinated subject already makes the predicate plural ("Le
    # directeur et son adjoint sont contents").
    if (
        lang != LangType.FR
        or head.dep_ not in SUBJECT_DEPS[lang]
        or coordinated(lang, head)
    ):
        return []

    return [
        Site(predicate, Role.PREDICATE) for predicate in french_predicates(head.head)
    ]


# Possessives that can refer back to a third person subject.
FRENCH_THIRD_PERSON_POSSESSIVES = {"son", "sa", "ses", "leur", "leurs"}
# Relations of a French clause that start a phrase of its own, whose words
# agree with that phrase, not with the subject.
FRENCH_OWN_PHRASE_DEPS = {"obj", "iobj", "obl", "obl:arg", "obl:mod", "nmod"}
# Words that agree with the subject wherever the parse puts them ("décident
# tous", "Tout le personnel"), and pronouns that repeat it ("Le directeur,
# lui, décide", "lui-même").
FRENCH_FLOATING = {"tout", "toute", "tous", "toutes", "même", "mêmes"}
FRENCH_STRESSED_PRONOUNS = {"lui", "elle", "eux", "elles"}


def repeats_the_subject(token: Token) -> bool:
    lower = token.lower_
    return (
        lower in FRENCH_FLOATING or lower in FRENCH_STRESSED_PRONOUNS or "même" in lower
    )


# French pronouns that can stand for the noun in another clause ("pense
# qu'il signera", "un client qui le connaît").
FRENCH_THIRD_PERSON_CLITICS = {
    "il",
    "elle",
    "ils",
    "elles",
    "le",
    "la",
    "les",
    "l'",
    "l’",
    "lui",
    "leur",
}
FRENCH_SUBORDINATE_DEPS = {"advcl", "ccomp", "acl", "acl:relcl", "parataxis", "csubj"}


def refers_back(word: Token, in_clause_of_its_own: bool) -> bool:
    """Whether ``word`` may stand for the subject: a stressed pronoun or a
    "-même" anywhere ("rentre chez lui"), a third person pronoun in another
    clause ("pense qu'il signera")."""
    if word.pos_ != "PRON" and "même" not in word.lower_:
        return False
    lower = word.lower_
    return (
        lower in FRENCH_STRESSED_PRONOUNS
        or lower == "soi"
        or "même" in lower
        or (in_clause_of_its_own and lower in FRENCH_THIRD_PERSON_CLITICS)
    )


def in_subordinate_clause(word: Token, top: Token) -> bool:
    """Whether ``word`` lies in a clause of its own below ``top``."""
    while word != top and word.head != word:
        if word.dep_ in FRENCH_SUBORDINATE_DEPS:
            return True
        word = word.head
    return False


def french_clause_sites(head: Token, known: set[int]) -> list[Site]:
    """The other words of the subject ``head``'s clause that can agree with
    it: a possessive referring back, and any word with a gender or number
    that no rule covers ("peut être content", "le meilleur", "décident
    tous", a nominal predicate, "rentre chez lui", "pense qu'il signera").
    The latter keep a rewrite, rather than an edit that looks complete and
    is not."""
    if head.dep_ not in SUBJECT_DEPS[LangType.FR]:
        return []

    sites = []
    clause = head.head
    unknown = set()

    def add_unknown(word: Token) -> None:
        if word.i not in known and word.i not in unknown:
            unknown.add(word.i)
            sites.append(Site(word, Role.UNKNOWN))

    def scan_phrase(phrase: Token) -> None:
        """A phrase or clause the rules do not follow: whatever in it may
        refer back to the subject."""
        for word in phrase.subtree:
            if refers_back(word, in_subordinate_clause(word, clause)):
                add_unknown(word)

    # Nouns that could own a possessive instead of the subject ("félicite
    # l'employée pour son travail", also after an infinitive: "doit
    # féliciter l'employée").
    other_nouns = [
        word
        for word in clause.subtree
        if word.i != head.i
        and word.dep_ in FRENCH_OWN_PHRASE_DEPS
        and word.pos_ in ("NOUN", "PROPN", "PRON")
        and not in_subordinate_clause(word, clause)
        and head not in word.ancestors
    ]

    def visit(token: Token) -> None:
        for child in token.children:
            if child.i == head.i or child.dep_ in ("cc", "punct"):
                continue
            # Coordination is followed by verb_sites; another clause has a
            # subject of its own, but may refer back to this one.
            if child.dep_ == "conj" or child.dep_ in FRENCH_SUBORDINATE_DEPS:
                scan_phrase(child)
                continue
            # A complement agrees with the subject whatever the parse calls
            # it ("considéré comme compétent", "devient directeur"); a bare
            # infinitive after a modal does not ("doit signer").
            if child.dep_ == "xcomp" and not (
                "Inf" in child.morph.get("VerbForm")
                and not child.morph.get("Gender")
                and not any(
                    grandchild.dep_ in ("cop", "aux:pass")
                    for grandchild in child.children
                )
            ):
                add_unknown(child)
                continue
            # "tous" and "toutes" float with the subject ("décident tous");
            # "tout" as an object is "everything" ("a tout fait").
            if (
                (child.dep_ == "obj" and token.lemma_ in FRENCH_COPULA_LIKE)
                or child.lower_ in ("tous", "toutes")
                or (
                    child.lower_ in FRENCH_FLOATING
                    and child.dep_ not in FRENCH_OWN_PHRASE_DEPS
                )
            ):
                add_unknown(child)
                continue
            if child.dep_ in FRENCH_OWN_PHRASE_DEPS or child.pos_ in (
                "NOUN",
                "PROPN",
                "PRON",
                "NUM",
            ):
                scan_phrase(child)
                # Its possessives may refer back, when no other noun could
                # own them.
                for word in child.subtree:
                    if (
                        word.pos_ == "DET"
                        and "Yes" in word.morph.get("Poss")
                        and word.lower_ in FRENCH_THIRD_PERSON_POSSESSIVES
                    ):
                        owners = [noun for noun in other_nouns if noun != word.head]
                        if owners or in_subordinate_clause(word, clause):
                            add_unknown(word)
                        else:
                            sites.append(Site(word, Role.POSSESSIVE))
                continue
            if (
                (child.morph.get("Gender") or child.morph.get("Number"))
                and child.pos_ in ("ADJ", "DET", "VERB", "AUX")
                and not (child.pos_ in ("VERB", "AUX") and is_finite(child))
            ):
                add_unknown(child)
            visit(child)

    # A nominal predicate ("sont des experts", "devient directeur").
    if clause.pos_ in ("NOUN", "PROPN"):
        add_unknown(clause)
    # Next to the subject: a pronoun or "tout" that repeats it, an adjective
    # the model reads as a verb ("Un directeur mécontent arrive"), and a
    # possessive in an apposition ("Le directeur, son dossier à la main").
    for child in head.children:
        if (
            repeats_the_subject(child)
            or (
                child.pos_ in ("VERB", "AUX")
                and is_finite(child)
                and child.dep_ in ("amod", "acl")
            )
            # An adjective set off by commas, which the parse may call a
            # noun ("Les directeurs, contents, signent").
            or (
                child.dep_ == "appos"
                and (child.morph.get("Gender") or child.morph.get("Number"))
                and not any(grandchild.dep_ == "det" for grandchild in child.children)
            )
        ):
            add_unknown(child)
        elif child.dep_ not in ("acl:relcl", "det", "amod", "case", "punct", "cc"):
            for word in child.subtree:
                if refers_back(word, True):
                    add_unknown(word)
                elif (
                    word.pos_ == "DET"
                    and "Yes" in word.morph.get("Poss")
                    and word.lower_ in FRENCH_THIRD_PERSON_POSSESSIVES
                    and word.i not in known
                ):
                    # In an apposition or a coordinated noun it is the
                    # subject's ("Le directeur, son dossier à la main").
                    sites.append(Site(word, Role.POSSESSIVE))
    for child in clause.children:
        if (
            child.i != head.i
            and child.lower_ in FRENCH_STRESSED_PRONOUNS
            and child.dep_ not in FRENCH_OWN_PHRASE_DEPS
        ):
            add_unknown(child)
    visit(clause)
    return sites


# German third person pronouns and possessives, which may stand for a noun.
GERMAN_PERSONAL_PRONOUNS = {"er", "sie", "es", "ihn", "ihm", "ihr", "ihnen"}
GERMAN_POSSESSIVE_STEMS = ("sein", "ihr")


# What a German third person pronoun or possessive can stand for, by form:
# gender (None for the plural) and number.
GERMAN_REFERENCE_FORMS = {
    "er": {("Masc", "Sing")},
    "ihn": {("Masc", "Sing")},
    "ihm": {("Masc", "Sing"), ("Neut", "Sing")},
    "es": {("Neut", "Sing")},
    "sie": {("Fem", "Sing"), (None, "Plur")},
    "ihr": {("Fem", "Sing")},
    "ihnen": {(None, "Plur")},
}
GERMAN_POSSESSIVE_FORMS = {
    "sein": {("Masc", "Sing"), ("Neut", "Sing")},
    "ihr": {("Fem", "Sing"), (None, "Plur")},
}


def german_reference_suits(token: Token, alternative: Features) -> bool:
    """Whether the German pronoun or possessive ``token`` can stand for
    ``alternative`` as it is."""
    if alternative.pair or alternative.number is None:
        return False
    wanted = (None if alternative.number == "Plur" else alternative.gender,) + (
        alternative.number,
    )
    if wanted[0] is None and wanted[1] == "Sing":
        return False
    if token.tag_ == "PPOSAT":
        forms = next(
            (
                forms
                for stem, forms in GERMAN_POSSESSIVE_FORMS.items()
                if token.lower_.startswith(stem)
            ),
            set(),
        )
    else:
        forms = GERMAN_REFERENCE_FORMS.get(token.lower_, set())
    return wanted in forms


def is_formal_address(token: Token) -> bool:
    """Formal "Sie", "Ihnen", "Ihr…" inside a sentence: the reader."""
    return token.text[:1].isupper() and token.i != token.sent.start


def is_object_of_its_clause(token: Token, noun: Token) -> bool:
    """A non-reflexive object pronoun of the verb the noun is the subject of
    ("Der Chef hilft ihm", "hat ihn getroffen", "will ihm helfen"): it
    names someone else."""
    if token.tag_ != "PPER" or token.dep_ not in ("oa", "da", "og"):
        return False
    if noun.dep_ != "sb":
        return False
    verb = token.head
    # Up from a participle or infinitive to the finite verb, but not out of
    # a clause of its own ("dass wir ihnen antworten", "ihn zurückzurufen"),
    # whose object can be the noun.
    while verb.dep_ == "oc" and verb.head != verb:
        if any(child.dep_ in ("cp", "sb", "pm") for child in verb.children):
            return False
        if "zu" in verb.lower_[:-2]:
            return False
        verb = verb.head
    return verb == noun.head


def is_german_reference(token: Token) -> bool:
    if token.tag_ == "PPER":
        return (
            token.lower_ in GERMAN_PERSONAL_PRONOUNS
            and "1" not in (token.morph.get("Person"))
            and "2" not in token.morph.get("Person")
        )
    # By its form: the lemmatizer gives "mein" for "seinem".
    return token.tag_ == "PPOSAT" and token.lower_.startswith(GERMAN_POSSESSIVE_STEMS)


def may_refer_to(
    pronoun: Token,
    noun: Token,
    subject_deps=("nsubj", "nsubjpass"),
    possessive: str = "poss",
) -> bool:
    """Whether the ``pronoun`` can be the person ``noun`` names.
    Not the subject of a clause the noun is part of ("He hired a new
    salesman"), nor a possessive of that subject ("His brother became a
    salesman", "Her husband is a policeman"): a pronoun there names someone
    else."""
    owner = pronoun
    is_possessive = pronoun.dep_ == possessive or pronoun.tag_ == possessive
    if is_possessive and pronoun.head.dep_ in subject_deps:
        owner = pronoun.head
    if owner.dep_ in subject_deps and noun in owner.head.subtree:
        return owner.i > noun.i
    return True


def collect_sites(lang: LangType, head: Token, span: range) -> list[Site]:
    """The words that have to agree with the noun ``head``, ordered by
    position. ``span`` holds the token indices the finding covers; words in
    it are replaced along with the noun and left out."""
    sites = [
        *noun_sites(lang, head),
        *relative_sites(lang, head),
        *verb_sites(lang, head),
        *predicate_sites(lang, head),
    ]
    if lang == LangType.FR:
        known = {site.token.i for site in sites} | set(span)
        sites.extend(french_clause_sites(head, known))
    if lang == LangType.EN:
        known = {site.token.i for site in sites} | set(span)
        sites.extend(
            Site(token, Role.REFERENCE)
            for token in head.sent
            if token.i not in known
            and token.lower_ in ENGLISH_GENDERED_REFERENCES
            and may_refer_to(token, head)
        )
    if lang == LangType.DE:
        known = {site.token.i for site in sites} | set(span)
        noun = token_features(head)
        sites.extend(
            Site(token, Role.REFERENCE)
            for token in head.sent
            if token.i not in known and is_german_reference(token)
            # Only a form that can stand for the noun ("es" cannot stand for
            # "der Chef"), and not where it cannot be the noun.
            and german_reference_suits(token, noun)
            and may_refer_to(token, head, ("sb",), "PPOSAT")
            and not is_formal_address(token)
            and not is_object_of_its_clause(token, head)
        )

    unique = {}
    for site in sites:
        if site.token.i not in span:
            unique.setdefault(site.token.i, site)

    return [unique[i] for i in sorted(unique)]


class Fit(StrEnum):
    """An alternative's `sentence_fit` in the response."""

    # Fits the sentence as it is.
    FITS = "fits"
    # Fits once the rules' edit of the sentence is applied.
    EDIT = "edit"
    # Only a rewrite of the sentence by the LLM makes it fit.
    REWRITE = "rewrite"


@dataclass
class Verdict:
    fit: Fit
    # The sites that disagree with the alternative or whose agreement is unknown.
    sites: list[Site] = field(default_factory=list)
    # Character range in the checked text -> its new text.
    replacements: dict[tuple[int, int], str] = field(default_factory=dict)


GENDER_ROLES = {
    Role.DETERMINER,
    Role.ADJECTIVE,
    Role.RELATIVE_PRONOUN,
    Role.PRONOUN,
    Role.PREDICATE,
}


# French possessives the model gives no gender, though they mark it.
FRENCH_GENDERED_POSSESSIVES = {"mon", "ton", "son", "ma", "ta", "sa"}


def marks_gender(lang: LangType, token: Token) -> bool:
    return bool(token.morph.get("Gender")) or (
        lang == LangType.FR and token.lower_ in FRENCH_GENDERED_POSSESSIVES
    )


def disagrees(
    lang: LangType, site: Site, replaced: Features, alternative: Features
) -> bool | None:
    """Whether ``site`` has to change when the noun with the features
    ``replaced`` is replaced by ``alternative``; ``None`` when that is not
    known."""
    if site.role == Role.UNKNOWN:
        return None
    if site.role == Role.REFERENCE:
        # A German pronoun or possessive whose form already suits the
        # alternative needs no change ("seinem" after "das Personal", "ihre"
        # after any plural); English nouns carry no gender to compare.
        # A subject pronoun has a verb of its own, which a change of number
        # would leave behind ("dass sie kommen" after "die Leitung").
        is_subject = site.token.dep_ == "sb" or "Nom" in site.token.morph.get("Case")
        if (
            lang == LangType.DE
            and german_reference_suits(site.token, alternative)
            and not (is_subject and alternative.number != replaced.number)
        ):
            return False
        return None
    if site.role == Role.INDEFINITE_ARTICLE:
        return True
    # Only added where the case or the article does not fit
    # (judge_alternatives).
    if site.role in (Role.CASE, Role.ARTICLE):
        return True
    # After an article the noun takes the weak ending ("die Mitarbeitenden").
    if site.role == Role.DETERMINER and alternative.adjectival:
        return True

    # The parse gives English nouns no gender, so "he" and "she" cannot be
    # compared with the alternative; becoming "they", they take a plural verb.
    if lang == LangType.EN and site.role in (Role.PRONOUN, Role.PRONOUN_VERB):
        return True
    # A pronoun takes no article ("The firemen" -> "They"), and one that
    # brings its own replaces it ("a chairman" -> "an officer").
    if (
        lang == LangType.EN
        and site.role == Role.DETERMINER
        and (alternative.pronoun or alternative.determined)
    ):
        return True

    if alternative.number is None or replaced.number is None:
        return None
    if alternative.number != replaced.number:
        return True

    if (
        site.role not in GENDER_ROLES
        or lang == LangType.EN
        or (lang == LangType.DE and alternative.number == "Plur")
        # A word that does not mark gender here ("les", "die" in the plural).
        or not marks_gender(lang, site.token)
    ):
        return False

    if alternative.pair:
        return True
    if alternative.gender is None or replaced.gender is None:
        return None

    return alternative.gender != replaced.gender


# Words an alternative starts with that make it plural, whatever the noun.
PLURAL_FIRST_WORDS = {
    LangType.EN: {"they", "all", "both", "several", "many", "these", "those", "we"},
    LangType.FR: {
        "les",
        "des",
        "ces",
        "mes",
        "tes",
        "ses",
        "nos",
        "vos",
        "leurs",
        "plusieurs",
        "certains",
        "certaines",
        "tous",
        "toutes",
    },
}
GERMAN_ARTICLES = {
    "der",
    "die",
    "das",
    "den",
    "dem",
    "des",
    "ein",
    "eine",
    "einen",
    "einem",
    "einer",
    "eines",
}
# Alternatives that stand for the whole noun phrase and have to take its
# case: a subject form, or a German determiner used on its own.
PRONOUN_ALTERNATIVES = {
    LangType.DE: {"alle", "jemand", "niemand", "man", "jeder", "jede", "wer"},
    LangType.EN: {"they", "we", "he", "she", "i"},
    LangType.FR: {"iel", "il", "elle", "ils", "elles", "on"},
}
# Words an alternative can start with that bring their own article.
DETERMINER_FIRST_WORDS = {
    LangType.EN: {
        "a",
        "an",
        "the",
        "this",
        "that",
        "these",
        "those",
        "every",
        "each",
        "one",
        "any",
        "some",
        "no",
        "my",
        "your",
        "his",
        "her",
        "its",
        "our",
        "their",
    },
    LangType.FR: {
        "le",
        "la",
        "les",
        "un",
        "une",
        "des",
        "du",
        "au",
        "aux",
        "ce",
        "cet",
        "cette",
        "ces",
        "chaque",
        "mon",
        "ma",
        "mes",
        "ton",
        "ta",
        "tes",
        "son",
        "sa",
        "ses",
        "notre",
        "nos",
        "votre",
        "vos",
        "leur",
        "leurs",
    },
}
# Joining two nouns with these makes a plural subject.
PLURAL_CONJUNCTIONS = {LangType.DE: {"und"}, LangType.EN: {"and"}, LangType.FR: {"et"}}
# A gender pair written out: "Le responsable ou la responsable".
PAIR_CONJUNCTIONS = {LangType.DE: {"oder"}, LangType.EN: {"or"}, LangType.FR: {"ou"}}
PAIR_SEPARATORS = re.compile(r"\w[*·:/]\w|\wI\w*nnen")
# Words after which the head noun of an alternative is complete
# ("membre de la direction", "member of staff").
HEAD_ENDS = {
    LangType.EN: {"of", "for", "with", "who", "that", "which", "in", "at", "on", "to"},
    LangType.FR: {"de", "du", "d'", "d’", "à", "au", "aux", "pour", "qui", "que"},
}
# German nouns with these endings are singular; their plurals add "-en".
GERMAN_SINGULAR_ENDINGS = ("schaft", "ung", "heit", "keit", "ion", "tät")
GERMAN_SINGULAR_COLUMNS = (
    "sg_nom",
    "sg_acc",
    "sg_dat",
    "sg_gen",
    "sg_dat_2",
    "sg_gen_2",
)
GERMAN_PLURAL_COLUMNS = ("pl_nom", "pl_acc", "pl_dat", "pl_gen")
GENDERS = {"masculine": "Masc", "feminine": "Fem", "neuter": "Neut"}


# French determiners before a noun, by the gender they name; the rest name
# none ("les", "chaque", "leur").
FRENCH_MASCULINE_DETERMINERS = {
    "le",
    "un",
    "ce",
    "cet",
    "aucun",
    "nul",
    "tout",
    "tous",
    "certain",
    "certains",
    "quel",
    "quels",
}
FRENCH_FEMININE_DETERMINERS = {
    "la",
    "une",
    "cette",
    "ma",
    "ta",
    "sa",
    "aucune",
    "nulle",
    "toute",
    "toutes",
    "certaine",
    "certaines",
    "quelle",
    "quelles",
}
FRENCH_UNGENDERED_DETERMINERS = {
    "les",
    "des",
    "ces",
    "mes",
    "tes",
    "ses",
    "nos",
    "vos",
    "notre",
    "votre",
    "leur",
    "leurs",
    "chaque",
    "quelques",
    "plusieurs",
}
# Masculine forms, but also used before a feminine noun starting with a
# vowel ("son amie").
FRENCH_POSSESSIVES_BEFORE_VOWELS = {"mon", "ton", "son"}
FRENCH_VOWELS = "aeiouyéèêëàâîïôûùh"


def french_determiners(before: list[str], noun: str) -> tuple[bool, str | None]:
    """Whether the words ``before`` a French ``noun`` are only determiners
    ("toutes les", "chaque", "3"), and the gender they name, if any. Any
    other word ("la plupart des", "nouvelles") means the noun's gender is not
    read from them."""
    genders = set()
    for word in (word.lower() for word in before):
        if word in FRENCH_FEMININE_DETERMINERS:
            genders.add("Fem")
        elif word in FRENCH_MASCULINE_DETERMINERS:
            genders.add("Masc")
        elif word in FRENCH_POSSESSIVES_BEFORE_VOWELS:
            if noun[:1].lower() not in FRENCH_VOWELS:
                genders.add("Masc")
        elif word not in FRENCH_UNGENDERED_DETERMINERS and not word.isdigit():
            return False, None
    return True, genders.pop() if len(genders) == 1 else None


def alternative_words(alternative: Alternative) -> list[str]:
    lemma = alternative.lemma if isinstance(alternative.lemma, str) else ""
    return [word for word in re.findall(r"[\w*·:/'’-]+", lemma) if word.strip("-")]


def head_word(lang: LangType, words: list[str]) -> str | None:
    """The noun an alternative is about: in German the first capitalised word
    after its article, elsewhere the last word before a preposition or a
    relative pronoun."""
    if not words:
        return None

    if lang == LangType.DE:
        rest = (
            words[1:]
            if len(words) > 1 and words[0].lower() in GERMAN_ARTICLES
            else words
        )
        return next((word for word in rest if word[0].isupper()), rest[-1])

    head = words
    for index, word in enumerate(words[1:], start=1):
        if word.lower() in HEAD_ENDS[lang]:
            head = words[:index]
            break

    return head[-1]


def is_adjectival_form(word: str, forms: dict) -> bool:
    """A German noun declined like an adjective, in a form ending in -e: the
    noun table holds only its weak forms ("die Mitarbeitenden"), so the word
    is one of its singular forms and a plural form is the word plus "n".
    An ordinary plural in -e ("Fachkräfte", dative "Fachkräften") is no
    singular form."""
    lower = word.lower()

    def has(columns, value):
        return any((forms.get(column) or "").lower() == value for column in columns)

    return (
        lower.endswith("e")
        and has(GERMAN_SINGULAR_COLUMNS, lower)
        and has(GERMAN_PLURAL_COLUMNS, lower + "n")
    )


class AlternativeFeatures:
    """Gender and number of an alternative, from the rule tables and its own
    words; no parse. Only words found in the noun tables are cached: they
    come from the rule database, never from the checked text."""

    CACHE_SIZE = 4096

    def __init__(self, nouns, static_rules: dict):
        self.nouns = nouns
        self.static_rules = static_rules
        self.cache: OrderedDict[tuple[LangType, str], tuple[str | None, str | None]] = (
            OrderedDict()
        )

    def remember(self, key, value):
        self.cache[key] = value
        if len(self.cache) > self.CACHE_SIZE:
            self.cache.popitem(last=False)

    async def noun(
        self, lang: LangType, word: str, needs_gender: bool, scratch: dict
    ) -> tuple[str | None, str | None, bool, dict | None]:
        """Gender and number of the noun ``word``, ``None`` for what the
        tables do not decide (a form shared by both numbers), whether it is
        declined like an adjective, and its row in the noun table. A word in the
        noun table is cached; one that is not, and may come from the checked
        text, only in ``scratch``, which lives as long as one finding."""
        key = (lang, word)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        if key in scratch:
            return scratch[key]

        forms = await self.nouns.db.fetch_declensions(lang, BasicWordType.NOUN, word)
        if forms is None:
            gender = None
            number = None
            if lang == LangType.DE:
                if word.lower().endswith(GERMAN_SINGULAR_ENDINGS):
                    number = "Sing"
                if needs_gender:
                    # Splits compounds ("Fachperson"), at the cost of more
                    # lookups, so only where a gender is compared.
                    gender = GENDERS.get(
                        await self.nouns.german_noun_gender_lookup(word)
                    )
            elif lang == LangType.EN:
                inflected = Noun(word.lower())
                singular, plural = inflected.is_singular(), inflected.is_plural()
                if singular != plural:
                    number = "Sing" if singular else "Plur"
            # A noun formed from a participle ("Programmierende") is declined
            # like an adjective, as those in the table are.
            adjectival = lang == LangType.DE and word.lower().endswith("ende")
            scratch[key] = (gender, number, adjectival, None)
            return scratch[key]

        value = (
            self.table_gender(lang, word, forms),
            self.table_number(lang, word, forms),
            self.table_adjectival(lang, word, forms),
            forms,
        )
        self.remember(key, value)
        return value

    @staticmethod
    def table_gender(lang: LangType, word: str, forms: dict) -> str | None:
        match lang:
            case LangType.DE:
                # As german_noun_gender_lookup decides it.
                if word.endswith(("leute", "kraft", "person")):
                    return "Fem"
                return GENDERS.get(forms.get("gender_1"))
            case LangType.FR:
                genders = {forms.get("gender_1"), forms.get("gender_2")} - {None, ""}
                return GENDERS.get(genders.pop()) if len(genders) == 1 else None
        return None

    @staticmethod
    def table_adjectival(lang: LangType, word: str, forms: dict) -> bool:
        """A German noun declined like an adjective: the table holds only
        its weak forms ("die Mitarbeitenden"), so a form in -e has a plural
        column that is the same word plus "n"."""
        return lang == LangType.DE and is_adjectival_form(word, forms)

    @staticmethod
    def table_number(lang: LangType, word: str, forms: dict) -> str | None:
        lower = word.lower()

        def form(column):
            return (forms.get(column) or "").lower()

        match lang:
            case LangType.DE:
                singular = any(
                    form(column) == lower for column in GERMAN_SINGULAR_COLUMNS
                )
                plural = any(form(column) == lower for column in GERMAN_PLURAL_COLUMNS)
                # Its strong plural ("Mitarbeitende") reads as a singular.
                if is_adjectival_form(word, forms):
                    return None
            case LangType.FR:
                singular = form("base_form") == lower
                plural = form("plural") == lower
            case _:
                singular = form("base_form") == lower
                plural = lower in {form("plural"), form("plural_2")}

        if singular == plural:
            return None

        return "Sing" if singular else "Plur"

    async def head_noun(
        self, lang: LangType, alternative: Alternative, scratch: dict
    ) -> tuple[list[str], dict | None]:
        """The alternative's words, and the noun-table row of its head noun."""
        words = alternative_words(alternative)
        if not words:
            return words, None
        return words, (await self.noun(lang, head_word(lang, words), False, scratch))[3]

    def plural_first_word(self, lang: LangType, words: list[str]) -> bool:
        if lang == LangType.DE:
            plural_words = self.static_rules[LangType.DE]["plural_only_determiners"]
            # "Der alle": an article before the determiner.
            first = words[1:2] if words[0].lower() in GERMAN_ARTICLES else words[:1]
            return any(word.lower() in plural_words for word in (words[0], *first))

        return words[0].lower() in PLURAL_FIRST_WORDS[lang]

    async def of(
        self,
        lang: LangType,
        alternative: Alternative,
        replaced: Features,
        needs_gender: bool = True,
        scratch: dict | None = None,
    ) -> Features:
        words = alternative_words(alternative)
        lower = {word.lower() for word in words[1:-1]}
        pair = bool(
            alternative.gender_role
            or any(PAIR_SEPARATORS.search(word) for word in words)
            or lower & PAIR_CONJUNCTIONS[lang]
        )
        if not words:
            return Features(None, None, pair)

        pronoun = len(words) == 1 and words[0].lower() in PRONOUN_ALTERNATIVES[lang]
        first = words[0].lower()
        determined = (
            first in self.static_rules[LangType.DE]["articles"]
            if lang == LangType.DE
            else first in DETERMINER_FIRST_WORDS[lang]
            or (lang == LangType.FR and first.startswith(("l'", "l’")))
        )
        head = head_word(lang, words)
        # A pair's gender does not matter, and its words are not in the tables.
        gender, noun_number, adjectival, _ = (
            (None, None, False, None)
            if pair
            else await self.noun(
                lang, head, needs_gender, {} if scratch is None else scratch
            )
        )

        # A noun the table lists with both genders ("responsable") takes the
        # one its determiners name ("la responsable", "toutes les").
        if lang == LangType.FR and gender is None and not pair and head in words:
            only_determiners, named = french_determiners(
                words[: words.index(head)], head
            )
            if only_determiners:
                gender = named

        if alternative.pluralization == PluralizationType.PLURAL_ONLY:
            number = "Plur"
        elif alternative.pluralization == PluralizationType.SINGULAR_ONLY:
            number = "Sing"
        elif self.plural_first_word(lang, words) or lower & PLURAL_CONJUNCTIONS[lang]:
            number = "Plur"
        elif alternative.is_collective_noun:
            if adjectival:
                # Listed with the collective nouns ("Mitarbeitende"), but takes
                # the number of what it replaces.
                number = replaced.number
            elif lang != LangType.EN:
                # A German or French group noun takes the number the table
                # gives it ("das Personal", "la direction a décidé"). An
                # English one varies ("the police are"), and the table lists
                # "police" as a singular.
                number = noun_number
            else:
                number = None
        elif noun_number is not None:
            number = noun_number
        else:
            number = replaced.number

        return Features(
            None if pair else gender, number, pair, adjectival, pronoun, determined
        )


async def assess(
    lang: LangType, sites: list[Site], replaced: Features, alternative: Features
) -> Verdict:
    if not sites:
        return Verdict(Fit.FITS)

    if (
        alternative == replaced
        and alternative.number is not None
        and not any(
            site.role in (Role.PRONOUN, Role.INDEFINITE_ARTICLE)
            or (site.role == Role.REFERENCE and lang == LangType.EN)
            for site in sites
        )
    ):
        return Verdict(Fit.FITS)

    failing = [
        site
        for site in sites
        if disagrees(lang, site, replaced, alternative) is not False
    ]
    if not failing:
        return Verdict(Fit.FITS)

    return Verdict(Fit.REWRITE, failing)


# Where a noun is an argument of a verb or preposition, so that a singular
# needs an article; not a vocative ("Hey guys") or a heading.
ARGUMENT_DEPS = {
    LangType.DE: {"sb", "oa", "da", "og", "nk", "pd", "oa2", "sbp"},
    LangType.EN: {"nsubj", "nsubjpass", "dobj", "pobj", "iobj", "attr", "dative"},
    LangType.FR: {"nsubj", "nsubj:pass", "obj", "iobj", "obl", "obl:arg", "obl:mod"},
}


def has_determiner(lang: LangType, head: Token) -> bool:
    """Whether the noun ``head`` has an article or determiner of its own."""
    for child in head.children:
        if lang == LangType.DE:
            if child.tag_ in GERMAN_ATTRIBUTIVE_TAGS and child.tag_ != "ADJA":
                return True
        elif child.dep_ in ("det", "poss"):
            return True
    return False


def takes_subject_case(lang: LangType, head: Token) -> bool:
    """Whether a pronoun standing for ``head`` takes its subject form: in
    German the nominative, elsewhere a subject position."""
    if lang == LangType.DE:
        return head.morph.get("Case") == ["Nom"]

    return head.dep_ in SUBJECT_DEPS[lang]


# Words that join adjectives in an alternative ("fokussiert und
# lösungsorientiert", "curieux et curieuses"); each joined adjective has to
# agree.
ADJECTIVE_JOINS = {"und", "oder", "sowie", "bzw", ",", "and", "or", "et", "ou"}
# French words an alternative for an adjective may start with that never
# agree: prepositions ("à l'aise").
FRENCH_PHRASE_STARTS = {
    "à",
    "au",
    "aux",
    "avec",
    "d'",
    "de",
    "en",
    "par",
    "pour",
    "sans",
    "sous",
    "sur",
}
FRENCH_DEGREE_ADVERBS = {"très", "plus", "moins", "bien", "peu", "assez", "trop", "si"}
FRENCH_RELATIVE_PRONOUNS = {"qui", "que", "qu'", "dont"}
FRENCH_ARTICLES = {"le", "la", "les", "l'", "un", "une"}
# The start of a noun phrase, which does not follow a noun ("des personnes
# de même genre").
FRENCH_PARTITIVES = {"des", "du"}
# A participle phrase starts with its pronoun or negation ("se déplaçant",
# "ne connaissant pas").
FRENCH_PARTICIPLE_STARTS = {"se", "s'", "ne", "n'"}
# Feminine endings of French adjectives whose masculine differs
# ("ouverte", "pleine").
FRENCH_FEMININE_ENDINGS = (
    "ée",
    "ive",
    "euse",
    "elle",
    "enne",
    "ère",
    "trice",
    "ante",
    "ente",
    "erte",
    "eine",
    "aine",
    "arde",
    "ande",
    "onde",
)
# Words that may come before an English adjective in front of a noun
# ("highly independent", "best available").
ENGLISH_DEGREE_WORDS = {"more", "most", "less", "least", "very", "best", "better"}


def adjective_head(lang: LangType, doc: Doc, start: int, end: int) -> Token | None:
    """The adjective a finding at the character offsets ``start``..``end``
    is about, or ``None``. German tags a predicative adjective as an adverb
    ("Er ist fairer"), so the tag decides there and in English."""
    if start >= end:
        return None
    span = doc.char_span(start, end, alignment_mode="expand")
    if span is None or len(span) == 0:
        return None

    # A finding of more than the adjective and its article is replaced as a
    # phrase ("Sehr geehrte" -> "Guten Tag").
    words = [token for token in span if token.pos_ != "DET"]
    if len(words) != 1:
        return None
    head = words[0]
    if lang == LangType.DE:
        return head if head.tag_ in ("ADJA", "ADJD") else None
    if lang == LangType.EN:
        return head if head.tag_ in ("JJ", "JJR", "JJS") else None
    return head if head.pos_ == "ADJ" else None


def inflection_ending(head: Token) -> str | None:
    """The inflection ending of the German attributive adjective ``head``,
    without a comparative or superlative ("sportlichste" -> "e")."""
    lemma = head.lemma_
    if lemma and len(lemma) < len(head.text) and head.text.startswith(lemma):
        rest = head.text[len(lemma) :]
    else:
        stem = adjective_stem(head.text, lemma)
        if stem is None:
            return None
        rest = head.text[len(stem) :]
    for ending in sorted(ADJECTIVE_ENDINGS, key=len, reverse=True):
        if rest.endswith(ending):
            return ending
    return None


def is_compared(head: Token, word: str) -> bool:
    """Whether a comparison ("than", "als") follows the comparative ``head``
    in its clause, which only a comparative reads right with. The parse
    attaches it to the adjective, its noun or the other side of the
    comparison, so the words up to the next punctuation are read."""
    for token in head.doc[head.i + 1 : head.sent.end]:
        if token.is_punct:
            return False
        if token.lower_ == word:
            return True
    return False


def segments(words: list[str]) -> list[list[str]]:
    """``words`` split at the words that join adjectives."""
    parts: list[list[str]] = [[]]
    for word in words:
        if word.lower() in ADJECTIVE_JOINS:
            parts.append([])
        else:
            parts[-1].append(word)
    return [part for part in parts if part]


def french_adjective_agrees(
    word: str, feminine: bool, plural: bool, check_gender: bool = True
) -> bool:
    """Whether the French adjective ``word`` is in the gender and number
    asked, as far as its ending tells."""
    word = word.lower()
    if is_uninflected_french(word):
        return True
    if "·" in word:
        return not plural or word.endswith(("s", "x"))
    if plural and not word.endswith(("s", "x")):
        return False
    if not check_gender or word in FRENCH_GENDER_INVARIABLE:
        return True
    singular = word[:-1] if plural and word.endswith("s") else word
    if feminine:
        return singular.endswith("e")
    return not singular.endswith(FRENCH_FEMININE_ENDINGS)


def english_adjective_fit(head: Token, words: list[str]) -> Fit:
    words = [word for word in words if word.lower() not in ("a", "an", "the")]
    if not words:
        return Fit.FITS
    first = words[0].lower()
    # A plain adjective reads right where no comparison follows ("a focused
    # approach") and before a noun ("the focused competitor").
    if head.tag_ == "JJR" and is_compared(head, "than"):
        return (
            Fit.FITS
            if first in ("more", "less") or (len(words) == 1 and first.endswith("er"))
            else Fit.REWRITE
        )
    if head.tag_ == "JJS" and head.dep_ != "amod":
        return (
            Fit.FITS
            if first in ("most", "least") or (len(words) == 1 and first.endswith("est"))
            else Fit.REWRITE
        )
    # Before a noun only adjectives read right ("highly independent
    # engineers", not "free of external control engineers").
    if head.dep_ == "amod" and head.i < head.head.i:
        return (
            Fit.FITS
            if all(
                word.lower().endswith("ly") or word.lower() in ENGLISH_DEGREE_WORDS
                for word in words[:-1]
            )
            else Fit.REWRITE
        )
    return Fit.FITS


def german_adjective_fit(head: Token, words: list[str]) -> Fit:
    degree = head.morph.get("Degree")
    if head.tag_ == "ADJA":
        ending = inflection_ending(head)
        if not ending:
            return Fit.FITS
        # The last word before each join carries the ending, unless it
        # never takes one ("eine trans Frau").
        return (
            Fit.FITS
            if all(
                german_adjective_stands_without_ending(part[-1])
                or (part[-1].endswith(ending) and len(part[-1]) > len(ending) + 1)
                for part in segments(words)
            )
            else Fit.REWRITE
        )
    if degree == ["Cmp"] and is_compared(head, "als"):
        return Fit.FITS if words[-1].endswith("er") else Fit.REWRITE
    # "am" before it is outside the finding.
    if degree == ["Sup"] and any(child.tag_ == "PTKA" for child in head.children):
        return Fit.FITS if words[-1].endswith("sten") else Fit.REWRITE
    return Fit.FITS


def french_adjective_fit(head: Token, words: list[str]) -> Fit:
    gender, number = french_adjective_agreement(head)
    feminine, plural = gender == "Fem", number == "Plur"
    words = [word for word in words if word.lower() not in FRENCH_ARTICLES]
    if not words:
        return Fit.FITS
    after_noun = head.dep_ == "amod" and head.i > head.head.i
    parts = segments(words)
    first = words[0].lower()
    if len(words) > 1 and len(parts) == 1:
        # Before its noun only a single adjective reads right ("une jeune
        # femme").
        if head.dep_ == "amod" and not after_noun:
            return Fit.REWRITE
        if first in FRENCH_PARTITIVES:
            return Fit.REWRITE
        # A relative clause or a participle reads right after the noun, not
        # after "être" ("Elle est qui a …"); after a plural the verb of the
        # clause would be singular.
        if first in FRENCH_RELATIVE_PRONOUNS or first.startswith("qu'"):
            return Fit.FITS if after_noun and not plural else Fit.REWRITE
        if first in FRENCH_PARTICIPLE_STARTS or first.endswith("ant"):
            return Fit.FITS if after_noun else Fit.REWRITE
        if first in FRENCH_PHRASE_STARTS or first.startswith("d'"):
            return Fit.FITS
    # A pair ("curieux et curieuses", "curieux·ses") has both genders: after
    # a feminine noun the masculine is wrong ("personnes compétents et
    # compétentes"); otherwise only its number counts.
    if feminine and (len(parts) > 1 or any("·" in word for word in words)):
        return Fit.REWRITE
    # An unknown gender is not judged.
    check_gender = len(parts) == 1 and gender is not None
    for part in parts:
        index = 1 if part[0].lower() in FRENCH_DEGREE_ADVERBS and len(part) > 1 else 0
        if not french_adjective_agrees(part[index], feminine, plural, check_gender):
            return Fit.REWRITE
    return Fit.FITS


def adjective_fit(lang: LangType, head: Token, words: list[str]) -> Fit:
    """Whether the alternative ``words`` takes the form of the adjective
    ``head``. Only the form is judged: an adjective does not decide the form
    of any other word."""
    if lang == LangType.EN:
        return english_adjective_fit(head, words)
    if lang == LangType.DE:
        return german_adjective_fit(head, words)
    return french_adjective_fit(head, words)


def adjective_words(alternative: Alternative) -> list[str]:
    """The words of ``alternative``, with the commas that join adjectives."""
    lemma = alternative.lemma if isinstance(alternative.lemma, str) else ""
    return [word for word in re.findall(r"[\w*·:/'’-]+|,", lemma) if word.strip("-")]


def judge_adjective_alternatives(
    lang: LangType,
    doc: Doc,
    start: int,
    end: int,
    alternatives: list[Alternative],
) -> list[Verdict | None]:
    """A verdict per alternative for a finding about an adjective, as
    judge_alternatives gives one for a noun; ``None`` for removals,
    inspirations and alternatives without words, and for all of them when
    the finding is not about an adjective."""
    verdicts: list[Verdict | None] = [None] * len(alternatives)
    head = adjective_head(lang, doc, start, end)
    if head is None:
        return verdicts

    for index, alternative in enumerate(alternatives):
        if alternative.is_remove or alternative.is_inspiration:
            continue
        words = adjective_words(alternative)
        if not any(word != "," for word in words):
            continue
        verdicts[index] = Verdict(adjective_fit(lang, head, words))
    return verdicts


async def judge_alternatives(
    lang: LangType,
    doc: Doc,
    start: int,
    end: int,
    alternatives: list[Alternative],
    features: AlternativeFeatures,
    inflector=None,
    gender_format=None,
) -> list[Verdict | None]:
    """A verdict per alternative, parallel to ``alternatives``: ``None`` for
    removals and inspirations. ``start`` and ``end`` are character offsets
    of the finding in ``doc.text``. With an ``inflector``
    (app/agreement/), a rewrite becomes an edit where it can inflect every
    word that disagrees.

    Every alternative is judged, not only as many as are shown: cleaning
    drops duplicates and the text itself, so which ones are shown is only
    known later, and one without a verdict would pass as fitting."""
    verdicts: list[Verdict | None] = [None] * len(alternatives)
    judged = [
        index
        for index, alternative in enumerate(alternatives)
        if not alternative.is_remove and not alternative.is_inspiration
    ]
    head = span_head(doc, start, end)
    if head is None:
        return judge_adjective_alternatives(lang, doc, start, end, alternatives)

    span = doc.char_span(start, end, alignment_mode="expand")
    sites = collect_sites(lang, head, range(span.start, span.end))
    case_site = None if takes_subject_case(lang, head) else Site(head, Role.CASE)
    article_site = (
        Site(head, Role.ARTICLE)
        if token_features(head).number == "Plur"
        and head.dep_ in ARGUMENT_DEPS[lang]
        and not has_determiner(lang, head)
        else None
    )
    # A German noun alternative has to be in the noun's case already
    # ("allen Fachleuten", not "allen Fachleute"); checked against the noun
    # table, for a case other than the nominative.
    noun_case = None
    if lang == LangType.DE and head.morph.get("Case") in (["Acc"], ["Dat"], ["Gen"]):
        noun_case = case_of(head)
    if not sites and case_site is None and article_site is None and noun_case is None:
        for index in judged:
            verdicts[index] = Verdict(Fit.FITS)
        return verdicts

    replaced = token_features(head)
    needs_gender = lang != LangType.EN and any(
        site.role in GENDER_ROLES and marks_gender(lang, site.token) for site in sites
    )
    scratch = {}
    for index in judged:
        alternative = await features.of(
            lang, alternatives[index], replaced, needs_gender, scratch
        )
        own_sites = list(sites)
        if alternative.pronoun and case_site is not None:
            own_sites.append(case_site)
        if (
            article_site is not None
            and alternative.number != "Plur"
            and not alternative.determined
            and not alternative.pronoun
        ):
            own_sites.append(article_site)
        # A noun declined like an adjective has only its weak forms in the
        # table ("leistungsstarke Mitarbeitende" is right).
        if (
            noun_case is not None
            and not alternative.pronoun
            and not alternative.pair
            and not alternative.adjectival
        ):
            words, forms = await features.head_noun(lang, alternatives[index], scratch)
            if (
                len(words) == 1
                and forms is not None
                and alternative.number is not None
                and not noun_takes_case(words[0], forms, noun_case, alternative)
            ):
                own_sites.append(Site(head, Role.CASE))
        # English "a" or "an" depends on the alternative's first sound, not
        # on its number: "a chairman" is "an officer".
        if lang == LangType.EN and alternative.number == "Sing":
            first = alternative_words(alternatives[index])[:1]
            own_sites = [
                (
                    Site(site.token, Role.INDEFINITE_ARTICLE)
                    if site.role == Role.DETERMINER and site.token.lower_ in ("a", "an")
                    # Only right before the finding: "an interim chair".
                    and site.token.i + 1 == span.start
                    # One with its own article replaces it instead.
                    and not alternative.determined
                    and (not first or indefinite_article(first[0]) != site.token.lower_)
                    else site
                )
                for site in own_sites
            ]
        own_sites.sort(key=lambda site: site.token.i)
        verdict = await assess(lang, own_sites, replaced, alternative)
        # An alternative with a clause of its own ("Alle, die …") would need
        # a comma before the next word the rules change.
        if (
            verdict.fit == Fit.REWRITE
            and inflector is not None
            and "," not in str(alternatives[index].lemma)
        ):
            words, forms = await features.head_noun(lang, alternatives[index], scratch)
            verdict = await repair(
                verdict,
                replaced,
                alternative,
                inflector,
                head,
                words,
                forms,
                gender_format,
            )
        verdicts[index] = verdict

    return verdicts


# The roles an inflector may change; any other disagreeing word keeps the
# rewrite. An inflector returns None for a role its language has no rules
# for yet.
REPAIRABLE_ROLES = {
    Role.INDEFINITE_ARTICLE,
    Role.RELATIVE_PRONOUN,
    Role.POSSESSIVE,
    Role.DETERMINER,
    Role.ADJECTIVE,
    Role.PREDICATE,
    Role.VERB,
    Role.RELATIVE_VERB,
    Role.PRONOUN,
    Role.PRONOUN_VERB,
}


async def repair(
    verdict: Verdict,
    replaced: Features,
    alternative: Features,
    inflector,
    head: Token,
    words: list[str],
    forms: dict | None,
    gender_format=None,
) -> Verdict:
    """The edit for ``verdict`` when ``inflector`` inflects all of its
    sites, else ``verdict`` unchanged."""
    if not all(site.role in REPAIRABLE_ROLES for site in verdict.sites):
        return verdict

    repaired: dict[int, str] = {}
    for site in sorted(verdict.sites, key=lambda site: site.token.i):
        form = await inflector.inflect(
            site, replaced, alternative, repaired, head, words, forms, gender_format
        )
        if form is None:
            return verdict
        repaired[site.token.i] = form

    doc = head.doc
    replacements = {
        (doc[i].idx, doc[i].idx + len(doc[i].text)): form
        for i, form in repaired.items()
        if form != doc[i].text
    }
    if not replacements:
        return Verdict(Fit.FITS)

    return Verdict(Fit.EDIT, verdict.sites, replacements)


def compose_edit(
    full_text: str,
    start: int,
    end: int,
    alternative_text: str,
    replacements: dict[tuple[int, int], str],
) -> tuple[int, int, str]:
    """The change to ``full_text`` for an alternative: from the first to the
    last changed character, the finding's range ``start``..``end`` replaced
    by ``alternative_text``, each replacement's range by its text, and
    everything in between copied. A word replaced by ``""`` takes the space
    after it along. Character offsets."""
    changes = [(start, end, alternative_text)]
    for (change_start, change_end), text in replacements.items():
        if text == "":
            while change_end < len(full_text) and full_text[change_end].isspace():
                change_end += 1
        changes.append((change_start, change_end, text))
    changes.sort()

    first = changes[0][0]
    position = first
    parts = []
    for change_start, change_end, text in changes:
        parts.append(full_text[position:change_start])
        parts.append(text)
        position = change_end
    text = "".join(parts)

    # A dropped first word leaves the next one to start the sentence.
    if full_text[first : first + 1].isupper() and text[:1].islower():
        text = text[0].upper() + text[1:]

    return first, max(change[1] for change in changes), text


def drop_overlapping_edits(results: list) -> None:
    """An edit that reaches into another finding becomes a rewrite: the
    findings could no longer be accepted one by one, nor all at once."""
    for result in results:
        for alternative in result.alternatives or []:
            edit = alternative.edit
            if edit is None:
                continue
            if any(
                other is not result
                and other.start < edit.end
                and edit.start < other.end
                for other in results
            ):
                alternative.edit = None
                alternative.sentence_fit = str(Fit.REWRITE)
