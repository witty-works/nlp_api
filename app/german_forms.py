"""German word forms from German Wiktionary, in the shape of a row of the
rule data's German tables (``rules_germannoun``, ``rules_germanverb``,
``rules_germanadjective``), for words those tables do not have.

The data is training_data/word_forms/de.tsv.gz (app/word_forms.py). Where
Wiktionary lists no form for a column, the column is ``None``, as an empty
cell of a table row would be; nothing is guessed.
"""

from app.helper import upperfirst
from app.models import BasicWordType, LangType
from app.query_definitions import declensions_config
from app.word_forms import Entry, word_forms

POS = {
    BasicWordType.NOUN: "noun",
    BasicWordType.VERB: "verb",
    BasicWordType.ADJECTIVE: "adj",
}
GENDERS = ("masculine", "feminine", "neuter")
CASES = {
    "nom": "nominative",
    "gen": "genitive",
    "dat": "dative",
    "acc": "accusative",
}
NUMBERS = {"sg": "singular", "pl": "plural"}


def _tags(*tags: str) -> frozenset[str]:
    return frozenset(tags)


VERB_COLUMNS = {
    "present_ich": _tags("active", "first-person", "indicative", "present", "singular"),
    "present_du": _tags("active", "second-person", "indicative", "present", "singular"),
    "present_pronoun": _tags("active", "third-person", "indicative", "present", "singular"),
    "past_tense_ich": _tags("active", "first-person", "indicative", "past", "singular"),
    "conjunctive_ich": _tags("active", "first-person", "past", "singular", "subjunctive-ii"),
    "past_participle": _tags("participle-2", "perfect"),
    "imperativ_singular": _tags("imperative", "singular"),
    "imperativ_plural": _tags("imperative", "plural"),
    "helping_verb": _tags("auxiliary", "perfect"),
    "infinitiv_zu": _tags("active", "extended", "infinitive"),
}


def _forms_of(entry: Entry, tags: frozenset[str]) -> list[str]:
    return [form for form, own in entry.forms if own == tags]


def _first(entry: Entry, tags: frozenset[str], index: int = 0) -> str | None:
    forms = _forms_of(entry, tags)
    return forms[index] if len(forms) > index else None


def _is_person(entry: Entry) -> bool:
    """Whether the entry lists a feminine or masculine counterpart: a
    person noun ("Kunde", "Kundin")."""
    return any(own in ({"feminine"}, {"masculine"}) for _, own in entry.forms)


def _entries(text: str, pos: str) -> tuple[Entry, ...]:
    data = word_forms("de")
    entries = data.entries(text, pos)
    if entries:
        return entries
    # A form given instead of the word ("Kunden", "arbeitete"). A noun's
    # feminine or masculine counterpart ("Controllerin" of "Controller") is
    # another word, not one of its forms.
    for lemma, tags in data.lemmas_of(text, pos):
        if tags in ({"feminine"}, {"masculine"}):
            continue
        entries = data.entries(lemma, pos)
        if entries:
            return entries
    return ()


_PLAIN = str.maketrans("äöüàâèéêëîïôû", "aouaaeeeeiiou")
_ADJECTIVE_ENDINGS = ("er", "es", "en", "e")
# Words that are each other's counterpart, also as the last part of a
# compound with the same first part ("Großvater", "Großmutter"). Not
# "Pfleger" and "Schwester": the counterpart of "Pfleger" is "Pflegerin".
GENDER_PAIRS = {
    ("mann", "frau"),
    ("herr", "frau"),
    ("vater", "mutter"),
    ("sohn", "tochter"),
    ("bruder", "schwester"),
    ("junge", "madchen"),
    ("knabe", "madchen"),
    ("knecht", "magd"),
    ("onkel", "tante"),
    ("neffe", "nichte"),
    ("opa", "oma"),
    ("papa", "mama"),
    ("vati", "mutti"),
    ("brautigam", "braut"),
    ("monch", "nonne"),
    ("hengst", "stute"),
    ("hahn", "henne"),
    ("mannchen", "weibchen"),
    ("mannlein", "weiblein"),
    ("boy", "girl"),
    ("leute", "frauen"),
}


def _stem(word: str) -> str:
    for ending in _ADJECTIVE_ENDINGS:
        if word.endswith(ending):
            return word[: -len(ending)]
    return word


def _derived(m: str, f: str) -> bool:
    """Whether the feminine ``f`` is derived from the masculine ``m`` (both
    lower case, without accents and umlauts)."""
    if f.endswith("in") and m in (f[:-2], f[:-2] + "e", f[:-2] + "er"):
        return True  # Lehrerin, Kollegin, Beamtin, Ärztin
    if m.endswith("eur") and f == m[:-3] + "euse":
        return True  # Friseuse
    if f.endswith("a") and f[:-1] in (m[:-1], m[:-2], m[:-2] + "r"):
        return True  # Ballerina, Gondoliera, Bakkalaurea, Magistra
    if f in (m + "e", m + "ne", m + "essin"):
        return True  # Bijoutière, Bohémienne, Prinzessin
    if any(m.endswith(a) and f == m[: -len(a)] + b for a, b in GENDER_PAIRS):
        return True  # Kauffrau, Großmutter, Freifrau
    return _stem(m) == _stem(f)  # Angestellte, Witwe


def is_counterpart(masculine: str, feminine: str) -> bool:
    """Whether ``feminine`` is the counterpart of ``masculine`` as a form of
    the same word: derived from it ("Lehrerin", "Ärztin", "Friseuse",
    "Ballerina"), the same adjective ("Angestellte"), or the same first part
    with a word of GENDER_PAIRS ("Kauffrau", "Großmutter"); hyphenated words
    part by part. Wiktionary also names another word ("Krankenpfleger" for
    "Krankenschwester", "Entbindungspfleger" for "Hebamme"), which is
    none."""
    m = masculine.lower().translate(_PLAIN)
    f = feminine.lower().translate(_PLAIN)
    m_parts, f_parts = m.split("-"), f.split("-")
    if len(m_parts) > 1 and len(m_parts) == len(f_parts):
        return all(a == b or _derived(a, b) for a, b in zip(m_parts, f_parts))
    return _derived(m, f)


def _counterpart(entry: Entry, tag: str) -> str | None:
    form = _first(entry, _tags(tag))
    if form is None:
        return None
    masculine, feminine = (entry.word, form) if tag == "feminine" else (form, entry.word)
    return form if is_counterpart(masculine, feminine) else None


def _chosen_noun(entries: tuple[Entry, ...]) -> Entry:
    """Of several noun entries, the person noun, else the one with the most
    senses ("der Kunde", the customer, over "die Kunde", news)."""
    return next((entry for entry in entries if _is_person(entry)), entries[0])


def _noun(entry: Entry) -> dict:
    genders = [gender for gender in GENDERS if gender in entry.markers]
    gender = genders[0] if genders else None
    forms = {
        "gender_1": gender,
        "base_form": entry.word,
        "female_form": _counterpart(entry, "feminine") if gender == "masculine" else None,
        "male_form": _counterpart(entry, "masculine") if gender == "feminine" else None,
        # Witty's own data (witty/de.tsv) fills these in the person/group PR.
        "collective_noun": None,
        "collective_noun_2": None,
    }
    for number, number_tag in NUMBERS.items():
        for case, case_tag in CASES.items():
            forms[f"{number}_{case}"] = _first(entry, _tags(case_tag, number_tag))
    forms["sg_dat_2"] = _first(entry, _tags("dative", "singular"), 1)
    forms["sg_gen_2"] = _first(entry, _tags("genitive", "singular"), 1)
    return forms


def _present_ich(entry: Entry) -> str | None:
    """The first person singular present. Wiktionary lists a short form of
    verbs in "-ern" and "-eln" first ("steuer", "steuere", "steure"); the
    form in "-e" on the whole stem is the standard one."""
    forms = _forms_of(entry, VERB_COLUMNS["present_ich"])
    standard = {entry.word[:-1] + "e", entry.word[:-2] + "e"}
    return next((form for form in forms if form in standard), forms[0] if forms else None)


def _verb(entry: Entry) -> dict:
    forms = {column: _first(entry, tags) for column, tags in VERB_COLUMNS.items()}
    forms["present_ich"] = _present_ich(entry)
    forms["base_form"] = entry.word
    return forms


def _adjective(entry: Entry) -> dict:
    comparative = _first(entry, _tags("comparative"))
    superlative = _first(entry, _tags("superlative"))
    # Wiktionary lists no comparison for most adjectives ("vereinbar"),
    # which still take an ending: such an adjective is not absolute, its
    # comparison is unknown.
    return {
        "comparative": comparative,
        "superlative": superlative,
        "is_absolute": False,
        "base_form": entry.word,
    }


def declension(text: str, word_type: BasicWordType) -> dict | None:
    """The forms of the German ``text`` (a word or one of its forms) as a
    row of the rule data's table for ``word_type``, with exactly the
    columns the API reads; ``None`` where Wiktionary does not have it.

    Of several noun entries, a person noun is preferred, else the one with
    the most senses ("der Kunde", the customer, over "die Kunde", news)."""
    pos = POS.get(word_type)
    if pos is None or not text.strip():
        return None
    text = upperfirst(text) if word_type == BasicWordType.NOUN else text.lower()
    entries = _entries(text, pos)
    if not entries:
        return None
    if word_type == BasicWordType.NOUN:
        forms = _noun(_chosen_noun(entries))
    elif word_type == BasicWordType.VERB:
        forms = _verb(entries[0])
    else:
        forms = _adjective(entries[0])
    columns = declensions_config[LangType.DE][word_type]["columns"]
    return {column: forms.get(column) for column in columns}


def is_participle_noun(word: str) -> bool:
    """Whether the German noun ``word`` is made from a present participle
    ("Programmierende", "Lehrender"): it ends in "-ende", "-ender" or
    "-enden", and what comes before "-end" ends in a verb's stem of at
    least three letters in the word data ("programmieren", "geben" in
    "Auftraggebende"). "Projektende" and "Wochenende" are not."""
    lower = word.lower()
    data = word_forms("de")
    for ending in ("ende", "ender", "enden"):
        if lower.endswith(ending) and len(lower) > len(ending) + 2:
            stem = lower[: -len(ending)]
            return any(
                data.entries(stem[start:] + "en", "verb") for start in range(len(stem) - 2)
            )
    return False


def is_adjectival(word: str) -> bool:
    """Whether the German noun ``word`` is declined like an adjective
    ("Angestellter"; #1380): the entry the API takes for it is marked so,
    or it is a form of a marked noun, or the feminine or masculine of one
    with the same adjective stem ("Mitarbeitende" of "Mitarbeitender"; not
    "Beamtin" of "Beamter"). A noun the data lacks is one if it is made
    from a participle ("Programmierende"; not "Projektende")."""
    data = word_forms("de")
    word = upperfirst(word)
    entries = data.entries(word, "noun")
    if entries:
        return "adjectival" in _chosen_noun(entries).markers
    lemmas = data.lemmas_of(word, "noun")
    for lemma, tags in lemmas:
        lemma_entries = data.entries(lemma, "noun")
        if not lemma_entries or "adjectival" not in _chosen_noun(lemma_entries).markers:
            continue
        if tags not in ({"feminine"}, {"masculine"}) or _stem(word.lower()) == _stem(lemma.lower()):
            return True
    return not lemmas and is_participle_noun(word)


def adjectival_gender(word: str) -> str | None:
    """The gender of the German noun ``word`` in the word data: its own
    entry's, or that of the counterpart it is ("Mitarbeitende", the
    feminine of "Mitarbeitender")."""
    data = word_forms("de")
    word = upperfirst(word)
    for entry in data.entries(word, "noun"):
        for gender in GENDERS:
            if gender in entry.markers:
                return gender
    for _, tags in data.lemmas_of(word, "noun"):
        for gender in ("feminine", "masculine"):
            if tags == {gender}:
                return gender
    return None
