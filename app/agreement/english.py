"""English words that agree with the noun an alternative brings: verbs,
determiners, and "a" or "an".

A wrong edit is worse than a rewrite, so a form is made only where a rule
gives it for certain, and anything else returns ``None`` and keeps the
rewrite: a contraction ("'s" is "is" or "has"), "every" or "each" before a
plural, an alternative whose number is not settled (a collective noun such
as "camera crew"), and "a" or "an" before a sound the spelling does not
settle ("an hour", "a university").

"he" or "she" in a coordinated clause keeps a rewrite: changing it to
"they" would mean deciding whether it refers to the noun from the gender
the noun's ending suggests ("chairman", "waitress"), an inference about a
person this service does not make."""

from app.english_forms import verb_form as inflected_verb
from spacy.tokens import Token

# The third person singular and plural of verbs outside the regular rules.
IRREGULAR_PRESENT = {"is": "are", "has": "have", "does": "do"}
IRREGULAR_PAST = {"was": "were"}
# Determiners by number: singular, plural.
DEMONSTRATIVES = {"this": "these", "that": "those"}
# Determiners that do not change with the number.
NUMBERLESS_DETERMINERS = {
    "the",
    "my",
    "your",
    "his",
    "her",
    "its",
    "our",
    "their",
    "no",
    "any",
    "some",
    "whose",
    "which",
    "what",
}
RELATIVE_PRONOUNS = {"who", "whom", "whose", "that", "which"}
# Words whose first letter does not tell "a" from "an": "a university" and
# "an umbrella", "a euro", "a one-off", "an ouija", "an X-ray".
UNSURE_ONSETS = ("u", "eu", "one", "once", "ou", "x")
# "h" words that take "an" ("an hour", "an heir"); other "h" words take "a".
SILENT_H = ("hour", "honest", "honor", "honour", "heir", "herb")
# Quantifiers before an article, whose phrase the rules do not follow ("all
# the firemen", "half the staff").
PREDETERMINERS = {"all", "half", "both"}
# Words tied to a singular or a plural subject elsewhere in the sentence:
# they would have to change with the number too ("its mark", "each other").
SINGULAR_REFERENCES = {"it", "its", "itself"}
PLURAL_REFERENCES = {"they", "them", "their", "theirs", "themselves", "together"}
PLURAL_QUANTIFIERS = {"all", "both", "each"}
# Adjectives and adverbs that describe a group ("The firemen are many",
# "alike", "visit jointly"), and phrases that do ("in pairs").
PLURAL_ADJECTIVES = {
    "many",
    "few",
    "fewer",
    "numerous",
    "alike",
    "similar",
    "equal",
    "different",
    "identical",
    "separate",
}
PLURAL_ADVERBS = {"jointly", "respectively", "separately", "apart", "between"}
PLURAL_PHRASES = {
    ("each", "other"),
    ("one", "another"),
    ("in", "pairs"),
    ("in", "turn"),
    ("the", "other"),
    ("side", "by"),
    ("make", "up"),
    ("makes", "up"),
    ("take", "turns"),
}
# "a single salesman", "not a salesman": the article is part of the meaning.
SINGLE_ADJECTIVES = {"single", "lone", "sole"}
NEGATING_ADVERBS = {"not", "hardly", "scarcely", "barely", "many"}
# Verbs whose complement is often a noun the subject's number decides
# ("seem friends", "become members"); with "feel", "look", "sound" and
# "prove" only a predicate counts, an object is an object ("feels the
# pressure").
COPULA_LIKE = {"be", "seem", "become", "remain", "appear", "stay"}
LINKING_VERBS = COPULA_LIKE | {"feel", "look", "sound", "prove"}
PREDICATE_DEPS = ("attr", "oprd", "acomp", "xcomp")
# Verbs that need more than one subject ("The firemen meet in the hall").
COLLECTIVE_VERBS = {
    "meet",
    "gather",
    "assemble",
    "compete",
    "collaborate",
    "cooperate",
    "convene",
    "congregate",
    "disperse",
    "mingle",
    "unite",
    "clash",
    "differ",
    "scatter",
    "outnumber",
    "surround",
    "form",
    "comprise",
    "constitute",
    "join",
}
NOUNS = ("NOUN", "PROPN", "PRON")


def indefinite_article(word: str) -> str | None:
    """ "a" or "an" before ``word``, where its spelling settles it."""
    lower = word.lower()
    # An acronym is read letter by letter ("an MP", "a UN agency").
    if word[:2].isupper() or not lower[:1].isalpha():
        return None
    if lower.startswith(UNSURE_ONSETS):
        return None
    if lower.startswith("h"):
        return None if lower.startswith(SILENT_H) else "a"
    return "an" if lower[0] in "aeio" else "a"


def with_case_of(word: str, original: str) -> str | None:
    """``word`` capitalised as ``original``; ``None`` for a word in capitals,
    whose new form would have to be too."""
    if len(original) > 1 and original.isupper():
        return None
    if word and original[:1].isupper():
        return word[0].upper() + word[1:]
    return word


def verb_form(token: Token, plural: bool) -> str | None:
    """The finite verb ``token`` for a subject in the given number."""
    text = token.text
    lower = token.lower_
    if lower.startswith(("'", "’")):
        return None
    tag = token.tag_
    if tag == "MD":
        return text
    if tag == "VBD":
        if plural and lower in IRREGULAR_PAST:
            return with_case_of(IRREGULAR_PAST[lower], text)
        if not plural and lower in IRREGULAR_PAST.values():
            return with_case_of("was", text)
        # "put", "read", "cut": a present spelled like the past, which the
        # singular would need as "puts".
        if not plural and lower == token.lemma_.lower():
            return None
        return text
    lemma = token.lemma_.lower()
    # "need" and "dare" also work as modals ("they need not come"), which
    # take no "-s".
    following = token.doc[token.i + 1] if token.i + 1 < len(token.doc) else None
    if (
        tag == "VBP"
        and not plural
        and lemma in ("need", "dare")
        and following is not None
        and (following.lower_ in ("not", "n't") or following.tag_ == "VB")
    ):
        return None
    if tag == "VBZ":
        if not plural:
            return text
        if lower in IRREGULAR_PRESENT:
            return with_case_of(IRREGULAR_PRESENT[lower], text)
        if inflected_verb(lemma, "third_person_singular") == lower:
            return with_case_of(lemma, text)
        return None
    if tag == "VBP":
        if plural:
            return text
        for singular, plural_form in IRREGULAR_PRESENT.items():
            if lower == plural_form:
                return with_case_of(singular, text)
        if lower == "are":
            return with_case_of("is", text)
        if lemma == lower and lemma != "be":
            singular = inflected_verb(lemma, "third_person_singular")
            # A verb missing from the data comes back as it is.
            if singular.lower() == lemma:
                return None
            return with_case_of(singular, text)
        return None
    return None


def only_an_article(head: Token) -> bool:
    """Whether nothing but "the", "a" or "an" depends on the noun ``head``,
    so that a pronoun or an alternative with its own article can take the
    place of both ("The new chairman" is not "New they")."""
    return all(
        child.dep_ == "punct"
        or (child.dep_ == "det" and child.lower_ in ("the", "a", "an"))
        for child in head.children
    )


def determiner(token: Token, alternative, head: Token) -> str | None:
    lower = token.lower_
    # A pronoun takes no determiner ("The chairman" -> "They"), and an
    # alternative with its own replaces it ("a chairman" -> "an officer").
    if alternative.pronoun or alternative.determined:
        return "" if only_an_article(head) else None
    if alternative.number == "Plur":
        if lower in ("a", "an"):
            return ""
        if lower in DEMONSTRATIVES:
            return with_case_of(DEMONSTRATIVES[lower], token.text)
        if lower in DEMONSTRATIVES.values() or lower in NUMBERLESS_DETERMINERS:
            return token.text
        return None
    if alternative.number == "Sing":
        for singular, plural in DEMONSTRATIVES.items():
            if lower == plural:
                return with_case_of(singular, token.text)
        # "some firemen" -> "some firefighter" would change the meaning.
        if lower in DEMONSTRATIVES or (
            lower in NUMBERLESS_DETERMINERS and lower not in ("some", "any")
        ):
            return token.text
        return None
    return None


def number_is_tied(head: Token, plural: bool) -> bool:
    """Whether another word in the sentence is tied to the noun's number,
    which a change to ``plural`` (or to the singular) would leave behind:
    "it", "its" or "itself" for a plural; "themselves", "their", "each
    other", "together", "in pairs", "jointly", a floating "all", "each" or
    "both", a group adjective ("many", "alike") or a verb that needs several
    subjects ("meet") for a singular; and in either direction "a single" or
    "not a", a noun predicate ("becomes a member", "serves as a mentor",
    "who is a volunteer") or an apposition ("The chairman, a lawyer")."""
    words = [token for token in head.sent if token.i != head.i]
    lower = [token.lower_ for token in words]
    if plural and SINGULAR_REFERENCES & set(lower):
        return True
    if not plural and (
        PLURAL_REFERENCES & set(lower)
        or PLURAL_ADVERBS & set(lower)
        or PLURAL_PHRASES & set(zip(lower, lower[1:]))
        or any(
            (token.lower_ in PLURAL_QUANTIFIERS and token.i > head.i)
            or (token.lower_ in PLURAL_ADJECTIVES and token.i > head.i)
            or (token.lemma_ in COLLECTIVE_VERBS and token.pos_ == "VERB")
            for token in words
        )
    ):
        return True
    article = next((child for child in head.children if child.dep_ == "det"), None)
    if any(child.lower_ in SINGLE_ADJECTIVES for child in head.children) or (
        article is not None
        and article.i > 0
        and head.doc[article.i - 1].lower_ in NEGATING_ADVERBS
    ):
        return True
    if any(token.dep_ in ("attr", "oprd") and token.pos_ in NOUNS for token in words):
        return True
    # A passive with a noun object is a predicate too ("are paid volunteers").
    if any(
        token.tag_ == "VBN"
        and any(child.dep_ == "auxpass" for child in token.children)
        and any(
            child.dep_ == "dobj" and child.pos_ in NOUNS for child in token.children
        )
        for token in words
    ):
        return True
    if any(
        token.lemma_ in LINKING_VERBS
        and any(
            child.pos_ in NOUNS
            and (
                child.dep_ in PREDICATE_DEPS
                or (child.dep_ == "dobj" and token.lemma_ in COPULA_LIKE)
            )
            for child in token.children
        )
        for token in words
    ):
        return True
    if any(
        token.lower_ in ("as", "like")
        and any(
            child.dep_ == "pobj" and child.pos_ == "NOUN" for child in token.children
        )
        for token in words
    ):
        return True
    return any(child.dep_ == "appos" for child in head.children)


def phrase_is_followed(head: Token) -> bool:
    """Whether the rules follow every word that a change of the noun's
    number touches: not where the noun is a predicate ("John is a
    salesman"), after "there", in a partitive ("one of the firemen"), with
    a possessive "'s", after "all the", or as the subject of a copula with a
    noun predicate ("The salesman is a good worker")."""
    governor = head.head
    if head.dep_ in ("attr", "appos", "oprd"):
        return False
    if head.dep_ == "pobj" and governor.lower_ == "of":
        return False
    if any(child.dep_ == "expl" for child in governor.children):
        return False
    if any(
        child.dep_ in ("case", "predet", "nummod") or child.lower_ in PREDETERMINERS
        for child in head.children
    ):
        return False
    if governor.lemma_ == "be" and any(
        child.dep_ == "attr" for child in governor.children
    ):
        return False
    return True


def pronoun_can_replace(head: Token) -> bool:
    """Whether a pronoun such as "they" can replace the noun ``head`` and
    its article: nothing else depends on the noun ("The new chairman", "the
    chairman of the board", "No chairman"), and it stands before its verb
    ("Here comes the chairman")."""
    if not only_an_article(head):
        return False
    return head.i < head.head.i or head.sent.text.rstrip().endswith("?")


def verb_subject(verb: Token) -> Token | None:
    """The subject of a finite verb, which for an auxiliary hangs off the
    main verb ("he has signed")."""
    holders = [verb, verb.head] if verb.dep_.startswith("aux") else [verb]
    for holder in holders:
        for child in holder.children:
            if child.dep_ in ("nsubj", "nsubjpass"):
                return child
    return None


class EnglishInflector:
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
        from app.models import LangType
        from app.sentence_fit import Role, head_word

        token = site.token
        # A noun in capitals would need its new words in capitals too.
        if len(head.text) > 1 and head.text.isupper():
            return None
        changes_number = alternative.number != replaced.number
        if (changes_number or alternative.pronoun) and not phrase_is_followed(head):
            return None
        if changes_number and number_is_tied(head, alternative.number == "Plur"):
            return None
        # The number of "member of Congress" is its first word's, which the
        # rules do not change.
        if changes_number and words and head_word(LangType.EN, words) != words[-1]:
            return None
        if alternative.pronoun and not pronoun_can_replace(head):
            return None
        if site.role in (Role.VERB, Role.RELATIVE_VERB):
            if alternative.number is None:
                return None
            # A verb with a subject of its own is not the noun's ("whose idea
            # it was").
            subject = verb_subject(token)
            if site.role == Role.VERB and subject is not None and subject != head:
                return None
            return verb_form(token, alternative.number == "Plur")
        if site.role == Role.DETERMINER:
            return determiner(token, alternative, head)
        if site.role == Role.INDEFINITE_ARTICLE:
            # An alternative with its own article would get two ("an an").
            if alternative.determined:
                return None
            article = indefinite_article(words[0]) if words else None
            return with_case_of(article, token.text) if article else None
        if site.role == Role.RELATIVE_PRONOUN:
            # "they who" is not English any more.
            if alternative.pronoun or token.lower_ not in RELATIVE_PRONOUNS:
                return None
            return token.text
        return None
