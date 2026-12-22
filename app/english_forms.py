"""English word forms for words missing from the rule data's tables.

The forms come from Wiktionary's data (app/word_forms.py), not from rules
that guess: a word Wiktionary does not have, or whose form it does not
decide, is left as it is, and its number is unknown. The missing-form log
(LOG_MISSING_DECLENSION) shows which words to add to the rule data's tables.
Of the forms Wiktionary lists, the first without a label ("US",
"Southern-US") is used: Wiktionary lists the usual form first, and where it
labels a British and a US spelling, the British one is used, as in the rule
data's tables. Where a word has several entries of as many senses, a form
is used only where they agree. Code decides only what the data cannot: the
head of a compound Wiktionary does not have, the plural of an acronym it
does not have, that modal verbs do not inflect, "-people" as the plural of
"-person", and which of the comparatives Wiktionary lists is used (see
_comparison_of_entry)."""

import re

from app.word_forms import word_forms

# Prepositions that join the parts of a compound whose first part is its
# head: "man-in-the-middle" -> "men-in-the-middle".
COMPOUND_PREPOSITIONS = {"at", "by", "for", "from", "in", "of", "on", "to", "with"}

MODAL_VERBS = {
    "can",
    "could",
    "may",
    "might",
    "must",
    "ought",
    "shall",
    "should",
    "will",
    "would",
}
# The forms a caller asks for, as Penn tags; the order is the one forms are
# recognised in.
VERB_TAGS = {
    "third_person_singular": "VBZ",
    "past_tense": "VBD",
    "present_participle": "VBG",
    "past_participle": "VBN",
}
PERSONS = {"first-person", "second-person", "third-person"}
# Tags that only say which form a form is, and "UK": British spelling counts
# as plain, as in the rule data's tables. Any other tag is a label ("US",
# "Southern-US"), and a labelled form is used only without a plain one.
GRAMMATICAL_TAGS = PERSONS | {
    "comparative",
    "imperative",
    "infinitive",
    "participle",
    "past",
    "plural",
    "present",
    "singular",
    "subjunctive",
    "superlative",
    "UK",
}


def _data():
    return word_forms("en")


def _verb_forms(entry, form: str) -> list[tuple[str, frozenset[str]]]:
    """The forms of the verb ``entry`` that are ``form`` (a key of
    VERB_TAGS): a past is tagged "past" (with its persons where Wiktionary
    gives them); where a verb has no such past, its past participle is also
    its past ("preferred"). Which of several is used is _pick's choice.
    """
    forms = entry.forms
    if form == "third_person_singular":
        return [f for f in forms if {"present", "third-person", "singular"} <= f[1]]
    if form == "present_participle":
        return [f for f in forms if {"participle", "present"} <= f[1]]
    participles = [f for f in forms if {"participle", "past"} <= f[1]]
    pasts = [
        f
        for f in forms
        if "past" in f[1]
        and f[0] != "-"
        and ("participle" not in f[1] or f[1] & PERSONS)
    ]
    if form == "past_tense":
        return pasts or participles
    if form == "past_participle":
        return participles
    return []


def _pick(candidates: list[tuple[str, frozenset[str]]]) -> str | None:
    """The first candidate with only grammatical tags, else the first: a
    form with a regional or usage label ("drunk" as the Southern US past of
    "drink") comes after a plain one."""
    for form, tags in candidates:
        if not tags - GRAMMATICAL_TAGS:
            return form
    return candidates[0][0] if candidates else None


def _agreed(results: list):
    """The one result all entries give, else ``None``: where entries of as
    many senses give different forms, neither is the usual one."""
    distinct = set(results)
    return results[0] if len(distinct) == 1 else None


def _with_case_of(word: str, original: str) -> str:
    """``word`` in the case of ``original``: all capitals ("CHILDREN"), the
    word as written where the form adds to it ("HoDs"), a capital first
    letter, or a small one ("muslims" for "muslim", though Wiktionary has
    "Muslim")."""
    if not word or not original:
        return word
    if len(original) > 1 and original.isupper():
        # Wiktionary's own form of an acronym ("CEOs") is kept.
        return word if word.startswith(original) else word.upper()
    if word.lower().startswith(original.lower()):
        return original + word[len(original) :]
    if original[0].isupper():
        return word[0].upper() + word[1:]
    return word[0].lower() + word[1:]


def _heads(word: str) -> list[tuple[str, str, str]]:
    """The ways to split ``word`` into the part before its head, its head,
    and the part after. The head is the last part ("gun-man"); in a word of
    three parts or more with a joining preposition, it may also be the part
    before it ("man-in-the-middle", but "stay-at-home-parent"): then both."""
    parts = word.split("-")
    last = ("-".join(parts[:-1]), parts[-1], "")
    for index, part in enumerate(parts[1:-1], start=1):
        if part.lower() in COMPOUND_PREPOSITIONS:
            first = (
                "-".join(parts[: index - 1]),
                parts[index - 1],
                "-".join(parts[index:]),
            )
            return [first, last]
    return [last]


def _rejoin(before: str, head: str, after: str) -> str:
    return "-".join(part for part in (before, head, after) if part)


def _knows_noun(word: str) -> bool:
    """Whether Wiktionary has ``word`` as a noun or a noun's form."""
    return bool(_data().entries(word, "noun") or _data().lemmas_of(word, "noun"))


def _is_acronym(word: str) -> bool:
    """An all-capital word Wiktionary does not have ("XYZ", "XYZs"); one it
    has takes its forms from the data ("CEOs", "UXes", "NURSES")."""
    stem = word[:-1] if word.endswith("s") and word[:-1].isupper() else word
    return len(stem) > 1 and stem.isalnum() and stem.isupper() and not _knows_noun(stem)


def _plural_of_entry(entry, word: str) -> str | None:
    plurals = [form for form in entry.forms if "plural" in form[1]]
    # "Usually uncountable" is said of nouns with a usual plural ("life")
    # and of nouns without one ("information"): unknown.
    if "usually-uncountable" in entry.markers:
        return None
    if "plural-only" in entry.markers and not plurals:
        return word
    # The policy for person nouns: "salespeople", not "salespersons".
    if word.lower().endswith("person"):
        plurals.sort(key=lambda form: not form[0].endswith("people"))
    plural = _pick(plurals)
    # English Wiktionary tags uncountable senses only; with no plural listed,
    # the noun is uncountable.
    return word if plural is None else _with_case_of(plural, word)


def _plural_of_word(word: str) -> str | None:
    entries = _data().entries(word, "noun")
    # Already plural ("children").
    plural = any("plural" in tags for _, tags in _data().lemmas_of(word, "noun"))
    if entries:
        own = _agreed([_plural_of_entry(entry, word) for entry in entries])
        # A singular of its own and the plural of another ("criteria",
        # "agenda"): unknown, unless both leave it as it is ("proceeds").
        if plural and own != word:
            return None
        return own
    if plural:
        return word
    if word.lower().endswith("person"):
        return _with_case_of(word[: -len("person")] + "people", word)
    return None


def noun_plural(word: str) -> str | None:
    """The plural of the singular noun ``word``, or ``None`` where
    Wiktionary does not decide it: it does not have the word, calls it
    "usually uncountable", or has entries of as many senses with different
    plurals. A noun without a plural stays as it is, an acronym takes "-s"
    ("CEOs"), and in a compound the head takes the plural
    ("men-in-the-middle")."""
    if not word.strip():
        return None
    heads = _heads(word)
    # The policy for person nouns, as in noun_number.
    if heads[-1][1].lower().endswith("people"):
        return word
    # A word Wiktionary has, hyphenated or not ("runner-up").
    if _knows_noun(word):
        return _plural_of_word(word)
    if _is_acronym(word):
        return word if word.endswith("s") else word + "s"
    if len(heads) > 1:
        # Which part is the head is unknown.
        return None
    before, head, after = heads[0]
    plural = _plural_of_word(head)
    return None if plural is None else _rejoin(before, plural, after)


def noun_number(word: str) -> str | None:
    """The number of the noun ``word``, "Sing" or "Plur"; ``None`` where it
    can be both ("sheep", "data"), Wiktionary does not have it, or the
    possible heads of a compound differ ("men-in-the-middle")."""
    if not word.strip():
        return None
    # A word Wiktionary has, hyphenated or not ("runners-up"), else its head.
    if _knows_noun(word):
        return _number_of_head(word)
    return _agreed([_number_of_head(head) for _, head, _ in _heads(word)])


def _number_of_head(head: str) -> str | None:
    if _is_acronym(head):
        return "Plur" if head.endswith("s") and head[:-1].isupper() else "Sing"
    if head.lower().endswith("people"):
        return "Plur"
    own = _number_in_entries(head, _data().entries(head, "noun"))
    if own is None:
        return None
    singular, plural = own
    # The plural of another noun ("children").
    plural = plural or any(
        "plural" in tags for _, tags in _data().lemmas_of(head, "noun")
    )
    if singular and plural:
        return None
    if singular:
        return "Sing"
    if plural:
        return "Plur"
    return None


def _number_in_entries(head: str, entries) -> tuple[bool, bool] | None:
    """Whether the noun ``head``'s own ``entries`` make it singular and
    plural; ``None`` where they leave its number open."""
    singular = plural = False
    for entry in entries:
        plurals = [form.lower() for form, tags in entry.forms if "plural" in tags]
        if head.lower() in plurals:
            return None
        # A noun with a plural of its own, or an uncountable one, takes a
        # singular verb.
        entry_singular = bool(plurals) or bool(
            {"uncountable", "usually-uncountable"} & entry.markers
        )
        if "plural-only" in entry.markers:
            # Senses of both numbers in one entry ("stamina", also the
            # plural of "stamen"; "the elderly", also "an elderly"): unknown.
            if entry_singular:
                return None
            plural = True
        singular = singular or entry_singular
    return singular, plural


def _verb_entries(word: str):
    entries = _data().entries(word, "verb")
    if entries:
        return entries
    # A form given instead of the lemma ("leading").
    for lemma, _ in _data().lemmas_of(word, "verb"):
        entries = _data().entries(lemma, "verb")
        if entries:
            return entries
    return ()


def _verb_form_of_entry(entry, form: str) -> str | None:
    picked = _pick(_verb_forms(entry, form))
    if picked is None and form == "past_participle":
        picked = _pick(_verb_forms(entry, "past_tense"))
    return picked


def verb_form(lemma: str, form: str) -> str:
    """The verb ``lemma`` in ``form`` (a key of VERB_TAGS); the lemma itself
    for a modal verb, another form, or a verb Wiktionary does not have."""
    if form not in VERB_TAGS or not lemma.strip() or lemma.lower() in MODAL_VERBS:
        return lemma
    entries = _verb_entries(lemma)
    if not entries:
        return lemma
    picked = _agreed([_verb_form_of_entry(entry, form) for entry in entries])
    return _with_case_of(picked, lemma) if picked is not None else lemma


def verb_form_of(word: str) -> str | None:
    """Which of the VERB_TAGS forms the verb ``word`` is, or ``None`` for a
    base form, a modal verb, a word Wiktionary does not have, or one it
    lists as different forms. A base form that is also the past of another
    verb ("found", "saw") is unknown: the parse decides. A verb whose past
    is spelled as its base ("put") gives that past; callers ask only where
    the parse's tag does not say."""
    if not word.strip() or word.lower() in MODAL_VERBS:
        return None
    lower = word.lower()

    def form_in(entry) -> str | None:
        for form in VERB_TAGS:
            if any(f[0].lower() == lower for f in _verb_forms(entry, form)):
                return form
        return None

    # A verb's own form spelled as its base ("put"), or None for the base
    # form itself.
    found = [form_in(entry) for entry in _data().entries(word, "verb")]
    for lemma, _ in _data().lemmas_of(word, "verb"):
        for entry in _data().entries(lemma, "verb"):
            form = form_in(entry)
            if form is not None:
                found.append(form)
    return _agreed(found) if found else None


def _syllables(word: str) -> int:
    """Syllables of ``word`` by vowel groups; a final silent "e" ("fierce")
    and one before a final "ly" ("lively") do not count, and a "y" between
    vowels starts a syllable ("loyal")."""
    stem = re.sub(r"(?<=[aeiou])y(?=[aeiou])", "-y", word.lower())
    if re.search(r"[^aeiouy]ely$", stem):
        stem = stem[:-3] + "ly"
    elif stem.endswith("e") and not stem.endswith(("le", "ee")):
        stem = stem[:-1]
    return max(1, len(re.findall(r"[aeiouy]+", stem)))


# The comparatives and superlatives of "good", "well", "bad", "ill",
# "much" and "many", which a hyphenated adjective takes in its first part
# ("better-looking", "worst-hit").
IRREGULAR_COMPARATIVES = ("better-", "best-", "worse-", "worst-", "more-", "most-")


def _comparison_of_entry(entry, lemma: str) -> tuple[str, str] | None:
    """The comparative and superlative of the adjective ``lemma`` in
    ``entry``, chosen among the forms Wiktionary lists. It often lists both a
    one-word and a "more"/"most" form without saying which is usual
    ("fiercer or more fierce", "ambitiouser or more ambitious"). The one-word
    forms are used where they are listed first for both degrees, and the
    adjective has one syllable, or two and ends in "-y", "-le", "-ow" or
    "-er" ("happier", "simpler"; not "-ile", "-able", "-ible"), or no
    "more"/"most" form is listed. A hyphenated adjective compares its first
    part where Wiktionary lists that first or the part is irregular
    ("better-looking"). Otherwise "more" and "most", also for an
    adjective Wiktionary lists no comparison for; ``None`` for one it calls
    not comparable ("much")."""
    lower = lemma.lower()
    # Two syllables ending in -y, -le, -ow or -er usually take -er ("happier",
    # "simpler", "narrower", "cleverer"); not -ile, -able or -ible ("more
    # fragile", "more stable").
    short = _syllables(lower) == 1 or (
        _syllables(lower) == 2
        and lower.endswith(("y", "le", "ow", "er"))
        and not lower.endswith(("ile", "able", "ible"))
    )
    degrees = [
        [f for f in entry.forms if degree in f[1]]
        for degree in ("comparative", "superlative")
    ]
    if not any(degrees):
        return None if "not-comparable" in entry.markers else _phrased(lemma)
    if "-" in lower:
        # A hyphenated adjective compares its first part where Wiktionary
        # lists that first ("longer-standing", "better-known"), or where
        # that part is irregular ("better-looking"), but not where it lists
        # "more" first for a regular one ("more old-fashioned").
        inflected = [
            next((form for form, _ in forms if " " not in form and "-" in form), None)
            for forms in degrees
        ]
        first = [_pick(forms) for forms in degrees]
        irregular = inflected[0] is not None and inflected[0].startswith(IRREGULAR_COMPARATIVES)
        if all(inflected) and (inflected == first or irregular):
            return inflected[0], inflected[1]
    # Decided once for both degrees: Wiktionary may list "commoner" and
    # "most common", and a pair should match.
    phrased = any(form.startswith(("more ", "most ")) for form, _ in entry.forms)
    if short or not phrased:
        first = [_pick(forms) for forms in degrees]
        if all(form is not None and " " not in form for form in first):
            return first[0], first[1]
    return _phrased(lemma)


def _phrased(lemma: str) -> tuple[str, str]:
    return f"more {lemma}", f"most {lemma}"


def _comparison(lemma: str) -> tuple[str, str] | None:
    """The comparative and superlative of the adjective ``lemma``; ``None``
    where Wiktionary does not have it or calls it not comparable."""
    entries = _data().entries(lemma, "adj")
    if not entries:
        return None
    return _agreed([_comparison_of_entry(entry, lemma) for entry in entries])


def adjective_form(lemma: str, form: str) -> str | None:
    """The adjective ``lemma`` as "comparative" or "superlative" (see
    _comparison_of_entry), ``None`` where it has none; the lemma itself for
    "singular" (the positive) or any other form."""
    if not lemma.strip():
        return lemma
    if form in ("comparative", "superlative"):
        comparison = _comparison(lemma)
        if comparison is None:
            return None
        return comparison[0] if form == "comparative" else comparison[1]
    return lemma


def adjective_form_of(word: str, lemma: str) -> str | None:
    """Whether ``word`` is the adjective ``lemma`` itself ("singular"), its
    "comparative" or its "superlative"; ``None`` otherwise."""
    lower = word.lower()
    if lower == lemma.lower():
        return "singular"
    comparison = _comparison(lemma)
    if comparison is not None:
        if lower == comparison[0].lower():
            return "comparative"
        if lower == comparison[1].lower():
            return "superlative"
    # Any other form Wiktionary lists, also one a correction removed so
    # that it is not suggested ("crueler" of "cruel").
    for found, tags in _data().lemmas_of(lower, "adj"):
        if found.lower() == lemma.lower():
            for degree in ("comparative", "superlative"):
                if degree in tags:
                    return degree
    return None
