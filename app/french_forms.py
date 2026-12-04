"""French word forms from French Wiktionary: a noun's forms in the shape of
a row of the rule data's French table (``rules_frenchnoun``) for nouns that
table does not have, and an adjective's feminine and plural.

The data is training_data/word_forms/fr.tsv.gz (app/word_forms.py). A noun
column Wiktionary lists no form for is ``None``, as an empty cell of a table
row would be.

An adjective marked for both genders has one form for both ("orange",
"disponible"), and one marked invariable does not change ("chic"). An
adjective with forms but no plural of a gender ends in -s or -x already
("frais"). An adjective without forms is not known to be invariable: most
have no inflection table on Wiktionary ("enseignant"), and the extract drops
the invariable marker of some ("trans"). Its feminine or plural is ``None``,
left to the API's ending rules.
"""

import unicodedata

from app.models import BasicWordType, LangType
from app.query_definitions import declensions_config
from app.word_forms import Entry, word_forms

GENDERS = ("masculine", "feminine")
# Words Wiktionary also lists as nouns ("le non", "le être") that are never
# the noun of an alternative: negations, conjunctions, prepositions,
# pronouns and auxiliaries.
FRENCH_FUNCTION_WORDS = {
    "non", "ne", "pas", "et", "ou", "ni", "mais", "en", "de", "par", "pour",
    "sur", "sans", "avec", "dans", "à", "y", "se", "je", "tu", "il", "elle",
    "on", "nous", "vous", "ils", "elles", "être", "avoir",
}
# Adverbs before an adjective, which do not change ("très pratiquantes").
FRENCH_ADVERBS = {"assez", "bien", "fort", "moins", "peu", "plus", "si", "très", "trop"}
COUNTERPARTS = (frozenset({"feminine"}), frozenset({"masculine"}))


def _forms(entry: Entry, *tags: str) -> list[str]:
    """The entry's forms tagged with all of ``tags``, in Wiktionary's order."""
    return [form for form, own in entry.forms if own.issuperset(tags)]


def _is_person(entry: Entry) -> bool:
    """Whether the entry lists a feminine or masculine counterpart."""
    return any(own in COUNTERPARTS for _, own in entry.forms)


def _same_case(text: str, entries: tuple[Entry, ...]) -> tuple[Entry, ...]:
    """The entries whose first letter has the case of ``text``'s: the
    lookup also finds "Européenne" for "européenne"."""
    return tuple(entry for entry in entries if entry.word[:1].isupper() == text[:1].isupper())


def _nouns(text: str) -> tuple[Entry, ...]:
    data = word_forms("fr")
    entries = _same_case(text, data.entries(text, "noun"))
    if entries:
        return entries
    # A plural given instead of the noun ("chefs"). A counterpart ("cheffe"
    # of "chef") is a noun of its own, not a form.
    for lemma, tags in data.lemmas_of(text, "noun"):
        if "plural" in tags:
            entries = _same_case(text, data.entries(lemma, "noun"))
            if entries:
                return entries
    return ()


def _related(word: str, other: str) -> bool:
    """Whether ``other`` begins as ``word`` does, but for its last three
    letters at most and in two letters at least, accents and case aside: a
    form of the same word ("fou", "folle"; not "gay", "lesbienne")."""
    a, b = _without_accents(word).lower(), _without_accents(other).lower()
    common = 0
    for x, y in zip(a, b):
        if x != y:
            break
        common += 1
    return common >= max(len(a) - 3, min(len(a), 2))


def is_counterpart(masculine: str, feminine: str) -> bool:
    """Whether ``feminine`` is the feminine of ``masculine`` as a form of
    the same word ("directrice", "vieille", "belle", "sèche"); hyphenated
    words part by part ("sapeuse-pompière"). Wiktionary also names another
    word ("sœur" for "frère", "transfem" for "transmasc", "jument" for
    "cheval"), which is none."""
    m_parts, f_parts = masculine.split("-"), feminine.split("-")
    if len(m_parts) != len(f_parts):
        return False
    return all(_related(m, f) for m, f in zip(m_parts, f_parts))


def declension(text: str) -> dict | None:
    """The forms of the French noun ``text`` (or its plural) as a row of the
    rule data's noun table, with exactly the columns the API reads; ``None``
    where Wiktionary does not have it.

    Of several entries, a person noun (one with a feminine or masculine
    counterpart) is preferred, else the one with the most senses ("chef"
    with "cheffe"). Where several feminines are listed, the first wins, as
    in the rule data ("autrice" before "auteure")."""
    if not text.strip():
        return None
    entries = _nouns(text)
    if not entries:
        return None
    entry = next((entry for entry in entries if _is_person(entry)), entries[0])
    genders = [gender for gender in GENDERS if gender in entry.markers]
    plurals = _forms(entry, "plural")
    if "invariable" in entry.markers and not plurals:
        plurals = [entry.word]
    witty = word_forms("fr").witty_noun(entry.word)
    collectives = [*(witty.collective if witty else ())][:2]
    collectives += [None] * (2 - len(collectives))
    # A pair of nouns may be two words ("neveu", "nièce"); unlike an
    # adjective's feminine, a noun's counterpart is taken as listed.
    females = [form for form, own in entry.forms if own == COUNTERPARTS[0]]
    males = [form for form, own in entry.forms if own == COUNTERPARTS[1]]
    forms = {
        "gender_1": genders[0] if genders else None,
        "gender_2": genders[1] if len(genders) > 1 else None,
        "base_form": entry.word,
        "plural": plurals[0] if plurals else None,
        # Witty's own data (witty/fr.tsv).
        "collective_noun": collectives[0],
        "collective_noun_2": collectives[1],
        "female_form": females[0] if females and genders[:1] == ["masculine"] else None,
        "male_form": males[0] if males and genders == ["feminine"] else None,
    }
    columns = declensions_config[LangType.FR][BasicWordType.NOUN]["columns"]
    return {column: forms.get(column) for column in columns}


def person_declension(text: str) -> dict | None:
    """``declension(text)`` where the noun names a person: it has a feminine
    or masculine counterpart, or is marked for both genders ("libraire").
    The API looks French nouns up for gendered alternatives; a noun that
    names no person ("la démarche", "le sérieux") would give them a row
    without a feminine."""
    forms = declension(text)
    if forms is None or not (forms["gender_2"] or forms["female_form"] or forms["male_form"]):
        return None
    return forms


def is_noun(text: str) -> bool:
    """Whether French Wiktionary has ``text`` as a noun or a noun's plural."""
    return bool(_nouns(text))


def is_adjective(text: str) -> bool:
    """Whether French Wiktionary has ``text`` as an adjective or one of its
    forms ("présente", "nationales")."""
    data = word_forms("fr")
    return bool(data.entries(text, "adj") or data.lemmas_of(text, "adj"))


def _adjective(text: str) -> tuple[Entry, str] | None:
    """The adjective ``text`` is (its entry with the most senses) and the
    gender of ``text``: "masculine" for the word itself, "feminine" for its
    feminine singular ("active" of "actif").

    A word that is also the feminine of another adjective is read as that
    feminine unless its own entry lists forms: "marine" agrees as the
    feminine of "marin" ("espèces marines"), not as the invariable colour
    ("bleu marine")."""
    data = word_forms("fr")
    entries = data.entries(text, "adj")
    if entries and entries[0].forms:
        return entries[0], "masculine"
    for lemma, tags in data.lemmas_of(text, "adj"):
        if tags == {"feminine", "singular"} and lemma != text:
            feminine_of = data.entries(lemma, "adj")
            if feminine_of:
                return feminine_of[0], "feminine"
    if entries:
        return entries[0], "masculine"
    return None


def _spelled_like(text: str, forms: list[str]) -> str | None:
    """The first of the ``forms`` listed for ``text``; of two spellings of
    it that differ in accents only, the one spelled like ``text``.
    Wiktionary lists the reformed spelling of 1990 first for some words
    ("sure" before "sûre" for "sûr"), but "amatrice" before "amateure"."""
    if not forms:
        return None
    first = _without_accents(forms[0])
    return next(
        (form for form in forms if form.startswith(text) and _without_accents(form) == first),
        forms[0],
    )


def _without_accents(text: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFD", text) if not unicodedata.combining(char)
    )


def feminine(adjective: str) -> str | None:
    """The feminine singular of the French ``adjective``: the word itself
    where it is invariable or marked for both genders; ``None`` where
    Wiktionary lists no feminine or does not have the adjective."""
    found = _adjective(adjective)
    if found is None:
        return None
    entry, _ = found
    if "invariable" in entry.markers or set(GENDERS) <= entry.markers:
        return adjective
    forms = [
        form
        for form, own in entry.forms
        if "feminine" in own and "plural" not in own and is_counterpart(entry.word, form)
    ]
    return _spelled_like(adjective, forms)


def adjective_plural(text: str) -> str | None:
    """The plural of the French adjective ``text`` in its gender ("actifs",
    "actives"): ``text`` itself where the adjective is invariable, or lists
    forms but no such plural ("frais"); ``None`` where Wiktionary lists no
    forms or does not have it."""
    found = _adjective(text)
    if found is None:
        return None
    entry, gender = found
    if "invariable" in entry.markers:
        return text
    other = "feminine" if gender == "masculine" else "masculine"
    plurals = [
        form
        for form, own in entry.forms
        if "plural" in own and (gender in own or other not in own) and _related(text, form)
    ]
    if plurals:
        return _spelled_like(text, plurals)
    return text if entry.forms else None


def plural_as_written(text: str, lemma: str) -> str | None:
    """The plural of the French adjective ``lemma`` as the text has it:
    ``text`` itself where Wiktionary lists it as a plural of ``lemma``
    ("idéaux", though "idéals" comes first), else ``adjective_plural``."""
    data = word_forms("fr")
    if text != lemma and any(
        found == lemma and "plural" in tags and "feminine" not in tags
        for found, tags in data.lemmas_of(text, "adj")
    ):
        return text
    return adjective_plural(lemma)
