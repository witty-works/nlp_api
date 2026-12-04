"""Build a word-form file from a kaikki.org extract of Wiktionary.

Reads an extract (JSON lines, gzip) that was downloaded by hand, keeps the
nouns, verbs and adjectives of one language with their forms and the
markers the API uses, and writes training_data/word_forms/<lang>.tsv.gz.
The output is committed; this script only runs to update it. It sends
nothing anywhere and reads only the file it is given.

Wiktionary has an entry per origin of a word: "lead" the verb of guiding
and "lead" the verb of covering with the metal. Only the entry with the
most senses is kept, as the word's usual meaning; where several have as
many, all of them are kept and the API uses a form only where they agree.
Within an entry, forms keep Wiktionary's order, in which the usual form
comes first.

    uv run python -m bin.build_word_forms en path/to/extract.jsonl.gz \\
        --source-url https://kaikki.org/dictionary/English/kaikki.org-dictionary-English.jsonl.gz

Format, after the "#" header lines: word, part of speech, markers
(comma-separated), forms ("form:tag.tag;form:tag"), separated by tabs, one
line per entry kept, sorted by word and part of speech.
"""

import argparse
import gzip
import hashlib
import json
import unicodedata
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parents[1] / "training_data" / "word_forms"
POS = {"noun", "verb", "adj"}
# Forms that are not the standard spelling, or not a form at all.
DROP_FORM_TAGS = {
    "abbreviation",
    "alternative",
    "archaic",
    "canonical",
    "colloquial",
    "dated",
    "dialectal",
    "inflection-template",
    "misspelling",
    "nonstandard",
    "obsolete",
    "pronunciation-spelling",
    "proscribed",
    "rare",
    "romanization",
    "table-tags",
    "variant",
}
# Markers kept for a word: its countability and whether it inflects.
MARKERS = {
    "countable",
    "uncountable",
    "plural-only",
    "singular-only",
    "indeclinable",
    "invariable",
}
MARKERS_BY_LANG = {
    "en": MARKERS,
    # German Wiktionary tags the entry with the noun's gender.
    "de": MARKERS | {"masculine", "feminine", "neuter"},
    # French Wiktionary tags the entry with the noun's gender, or both
    # genders for a noun or adjective that has one form for both ("élève").
    "fr": MARKERS | {"masculine", "feminine"},
}
# Parts of speech kept per language: the API does not inflect French verbs.
POS_BY_LANG = {"fr": {"noun", "adj"}}
# The tags of the French forms kept: number and gender. Neuter forms
# ("ingéniaire") are proposals the API does not use.
FRENCH_FORM_TAGS = {"singular", "plural", "masculine", "feminine"}
# German Wiktionary's conjugation table writes each person with its pronoun
# ("ich arbeite"); the pronoun is cut off.
GERMAN_PRONOUNS = ("ich ", "du ", "er/sie/es ", "wir ", "ihr ", "sie ")
GERMAN_CASES = {"nominative", "genitive", "dative", "accusative"}
GERMAN_NUMBERS = {"singular", "plural"}
# Rows of the conjugation table that are not the plain active form the API
# uses: subordinate-clause order ("ich aufstehe"), the polite imperative, the
# perfect and passive tenses, and the subjunctive I.
GERMAN_VERB_SKIP = {
    "subordinate-clause",
    "honorific",
    "uncommon",
    "perfect",
    "subjunctive-i",
    "passive",
    "processual-passive",
    "statal-passive",
}
# Tags German Wiktionary gives every row of a verb whose helping verb is
# "sein" ("Hilfsverb sein"), and the main-clause order every row has.
GERMAN_ROW_TAGS = {"auxiliary", "auxiliary verb", "main-clause"}
# Markers that Wiktionary states only in the line that heads an entry
# ("information (usually uncountable, plural informations)").
HEAD_MARKERS = {
    "usually uncountable": "usually-uncountable",
    "not comparable": "not-comparable",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def usable(text: str) -> bool:
    return bool(text) and not any(c in text for c in "\t\n;:")


def is_form_of(word: str, pos: str, form: str, tags: list[str]) -> bool:
    """Whether ``form`` can be a form of ``word``: not text ('"Mohawks" in
    all other senses'), a suffix ("-s"), or a phrase other than a
    comparison with "more" and "most"; and a noun's plural starts with the
    noun's letter ("fathers-to-be" is listed for "parent-to-be"; a verb's
    plural "are" is a form of "be")."""
    if '"' in form or form.startswith("-"):
        return False
    if " " in form and not form.startswith(("more ", "most ")):
        return False
    if pos == "noun" and "plural" in tags and form[:1].lower() != word[:1].lower():
        return False
    return True


def _german_noun_form(text: str, tags: list[str]) -> tuple[str, list[str]] | None:
    own = set(tags)
    if own in ({"feminine"}, {"masculine"}):
        return text, tags
    one_case = len(own & GERMAN_CASES) == 1 and len(own & GERMAN_NUMBERS) == 1
    if one_case and own <= GERMAN_CASES | GERMAN_NUMBERS:
        return text, tags
    return None


def _german_adjective_form(text: str, tags: list[str]) -> tuple[str, list[str]] | None:
    own = set(tags)
    if own == {"comparative"}:
        return text, tags
    if own == {"superlative"}:
        return text.removeprefix("am "), tags
    return None


def _german_verb_form(text: str, tags: list[str]) -> tuple[str, list[str]] | None:
    own = set(tags)
    if own == {"auxiliary", "perfect"}:
        return (text, tags) if text in ("haben", "sein") else None
    if own == {"participle-2", "perfect"}:
        return text, tags
    if own in ({"imperative", "singular"}, {"imperative", "plural"}):
        return text.rstrip("!").strip(), tags
    plain = [tag for tag in tags if tag not in GERMAN_ROW_TAGS]
    if own & GERMAN_VERB_SKIP or "active" not in own:
        return None
    if {"extended", "infinitive"} <= own:
        return text, plain
    pronoun = next((p for p in GERMAN_PRONOUNS if text.startswith(p)), None)
    if pronoun is None:
        return None
    return text.removeprefix(pronoun), plain


GERMAN_FORMS = {"noun": _german_noun_form, "adj": _german_adjective_form, "verb": _german_verb_form}


def german_form(pos: str, text: str, tags: list[str]) -> tuple[str, list[str]] | None:
    """The form of a German Wiktionary entry as the API uses it, or
    ``None`` for one it does not use: a noun's cases and its gender pair; a
    verb's active present and past by person, subjunctive II, imperative,
    participle, helping verb and infinitive with "zu"; an adjective's
    comparative and superlative (without "am")."""
    form = GERMAN_FORMS.get(pos)
    return form(text, tags) if form else None


def is_german_form_of(word: str, pos: str, form: str) -> bool:
    """Whether ``form`` can be a form of the German ``word``: one word, or a
    verb form with its separable particle ("stehe auf" of "aufstehen"), or
    the infinitive with "zu"."""
    if '"' in form or form.startswith("-") or not form:
        return False
    # A noun's form starts with a capital as the noun does; a form that does
    # not is a fragment of the table ("der" listed for "Stutz").
    if pos == "noun" and form[0].isupper() != word[:1].isupper():
        return False
    parts = form.split(" ")
    if len(parts) == 1:
        return True
    if pos != "verb" or len(parts) != 2 or not all(parts):
        return False
    return parts == ["zu", word] or word.startswith(parts[1])


def french_form(pos: str, text: str, tags: list[str]) -> tuple[str, list[str]] | None:
    """The form of a French Wiktionary entry as the API uses it, or
    ``None``: a noun's plural and its feminine or masculine counterpart, an
    adjective's forms by gender and number."""
    own = set(tags)
    if pos in ("noun", "adj") and own and own <= FRENCH_FORM_TAGS:
        return text, tags
    return None


# French Wiktionary's categories of nouns that name a person. A gender pair
# does not: animals have one too ("chien", "chienne"), and "Noms collectifs"
# also holds collectives of things ("feuillage").
FRENCH_PERSON_CATEGORIES = {
    "Mots en français se référant à une personne",
    "Mots masculins en français pouvant désigner des femmes",
    "Noms de métiers féminisés en français",
    "Grades militaires en français",
    "Mots désignant une personne pouvant aussi désigner une chose en français",
}


def is_french_person_category(category: str) -> bool:
    """Whether a French Wiktionary category names people: the list above,
    or a trade ("Métiers de l’éducation en français")."""
    return category in FRENCH_PERSON_CATEGORIES or (
        category.startswith("Métiers ") and category.endswith(" en français")
    )


def french_markers(pos: str, tags: set[str]) -> set[str]:
    """The markers French tags give an entry, from the entry or from the
    table's cell for the word itself: ``invariable`` ("Invariable" in
    fr-inv; a noun of both numbers, "corps"), and both genders where they
    come together ("Masculin et féminin"). One gender alone heads a table
    ("animal") and marks nothing. An adjective of both numbers in one cell
    ("frais") still changes in the feminine."""
    markers = tags & {"invariable"}
    if {"masculine", "feminine"} <= tags:
        markers |= {"masculine", "feminine"}
    if pos == "noun" and {"singular", "plural"} <= tags:
        markers.add("invariable")
    return markers


def is_french_form_of(word: str, form: str) -> bool:
    """Whether ``form`` can be a form of the French ``word``: one word
    (hyphens allowed, "non-binaires"), not text or a suffix, nor a
    typographic abbreviation with superscript letters ("1ʳᵉ" of "1er") or a
    capital the word does not have ("Cᵉ" of "ce")."""
    if not form or '"' in form or " " in form or form.startswith("-"):
        return False
    if any(unicodedata.category(char) == "Lm" for char in form):
        return False
    return form[0].isupper() == word[:1].isupper()


def _entry_markers(entry: dict, lang: str) -> set[str]:
    """The markers of an entry from its tags, its senses' tags and the line
    that heads it."""
    markers = MARKERS_BY_LANG[lang] & set(entry.get("tags") or [])
    for sense in entry.get("senses", []):
        markers |= MARKERS_BY_LANG[lang] & set(sense.get("tags", []))
    if lang == "fr":
        markers |= french_markers(entry.get("pos", ""), set(entry.get("tags") or []))
        categories = set(entry.get("categories") or [])
        for sense in entry.get("senses", []):
            categories |= set(sense.get("categories") or [])
        if entry.get("pos") == "noun" and any(map(is_french_person_category, categories)):
            markers.add("person")
    for head in entry.get("head_templates", []):
        expansion = head.get("expansion", "")
        markers |= {m for text, m in HEAD_MARKERS.items() if text in expansion}
    return markers


def _kept_form(lang: str, word: str, pos: str, text: str, tags: list[str]) -> tuple[str, list[str]] | None:
    """The form and tags kept of a form of ``word``, or none."""
    if lang == "de":
        kept = german_form(pos, text, tags)
        if kept is None:
            return None
        text, tags = kept
        of_word = is_german_form_of(word, pos, text)
    elif lang == "fr":
        of_word = bool(french_form(pos, text, tags)) and is_french_form_of(word, text)
    else:
        of_word = is_form_of(word, pos, text, tags)
    if of_word and usable(text) and not DROP_FORM_TAGS & set(tags):
        return text, tags
    return None


def entry_of(entry: dict, lang: str = "en") -> dict:
    """The markers, forms and number of senses of a Wiktionary entry."""
    word, pos = entry.get("word", ""), entry.get("pos", "")
    markers = _entry_markers(entry, lang)
    # A sense that is a form of another word ("found" as the past of
    # "find") is not a meaning of this one.
    senses = sum("form-of" not in set(sense.get("tags", [])) for sense in entry.get("senses", []))
    # Each use of a form keeps its own tags: "chose" is the past, and,
    # colloquially only, the participle. A dict keeps Wiktionary's order.
    forms: dict[tuple[str, tuple[str, ...]], None] = {}
    for form in entry.get("forms", []):
        text, tags = form.get("form", ""), form.get("tags") or []
        if lang == "fr" and word and text == word:
            # The cell for the word itself (wiktextract #1753 and later).
            markers |= french_markers(pos, set(tags))
            continue
        kept = _kept_form(lang, word, pos, text, tags)
        if kept:
            forms.setdefault((kept[0], tuple(sorted(kept[1]))), None)
    return {"senses": senses, "markers": markers, "forms": list(forms)}


def _read_entries(path: Path, lang: str) -> dict[tuple[str, str], list[dict]]:
    """Every entry of a single word in ``lang`` and a part of speech the
    API uses, per word and part of speech, in the extract's order."""
    words: dict[tuple[str, str], list[dict]] = {}
    with gzip.open(path, "rt", encoding="utf-8") as source:
        for line in source:
            entry = json.loads(line)
            word = entry.get("word", "")
            pos = entry.get("pos")
            if entry.get("lang_code") != lang or pos not in POS_BY_LANG.get(lang, POS):
                continue
            if " " in word or not usable(word) or "form-of" in (entry.get("tags") or []):
                continue
            words.setdefault((word, pos), []).append(entry_of(entry, lang))
    return words


def _kept_entries(lang: str, pos: str, entries: list[dict]) -> list[dict] | None:
    """The entries kept of one word and part of speech, or none."""
    if (lang == "de" and pos == "noun") or lang == "fr":
        # Homonyms differ in gender and in kind ("der Kunde", the customer,
        # and "die Kunde", news; "chef" with and without "cheffe"), and
        # French adjectives in whether they change ("marron", the colour,
        # does not): every entry is kept, the one with the most senses
        # first, and the API chooses.
        ordered = sorted(entries, key=lambda item: -item["senses"])
        # A French adjective without forms or markers ("trans") does not
        # change, which the API needs to know.
        if pos == "adj" or any(item["markers"] or item["forms"] for item in ordered):
            return ordered
        return None
    most = max(item["senses"] for item in entries)
    top = [item for item in entries if item["senses"] == most]
    if lang == "de" and pos == "adj":
        # An adjective without comparison ("absolut") is still one.
        return top
    # An entry with only forms of other words, or with nothing the API
    # uses, leaves the word to the words it is a form of ("is", "be").
    return top if most and any(item["markers"] or item["forms"] for item in top) else None


def collect(path: Path, lang: str) -> dict[tuple[str, str], list[dict]]:
    """The entries kept per word and part of speech: those with the most
    senses."""
    kept = {}
    for key, entries in _read_entries(path, lang).items():
        chosen = _kept_entries(lang, key[1], entries)
        if chosen is not None:
            kept[key] = chosen
    return kept


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("lang")
    parser.add_argument("extract", type=Path)
    parser.add_argument("--source-url", required=True)
    args = parser.parse_args()

    words = collect(args.extract, args.lang)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"{args.lang}.tsv.gz"
    header = [
        f"# Word forms of the {args.lang} nouns, verbs and adjectives in Wiktionary.",
        "# Source: Wiktionary contributors, extracted by kaikki.org (wiktextract):",
        f"#   {args.source_url}",
        f"#   sha256 {sha256(args.extract)}",
        "# License: CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)",
        "#   and GFDL, as Wiktionary. Selected and reformatted by Witty Works with",
        "#   bin/build_word_forms.py: single words; per word and part of speech,",
        "#   the entry with the most senses; no forms tagged rare, archaic,",
        "#   dialectal or otherwise not standard (DROP_FORM_TAGS).",
    ]
    if args.lang == "fr":
        header[0] = "# Word forms of the fr nouns and adjectives in Wiktionary."
        header[-2:] = [
            "#   every entry, most senses first; the forms french_form() keeps,",
            "#   none tagged rare, archaic or otherwise not standard (DROP_FORM_TAGS).",
        ]
    if args.lang == "de":
        header[-2:] = [
            "#   the entry with the most senses (every noun entry, most senses",
            "#   first); the forms german_form() keeps, none tagged rare, archaic,",
            "#   dialectal or otherwise not standard (DROP_FORM_TAGS).",
        ]
    # mtime=0 makes the file depend on its content only.
    with gzip.GzipFile(out, "wb", mtime=0) as raw:
        raw.write(("\n".join(header) + "\n").encode("utf-8"))
        for (word, pos), entries in sorted(words.items()):
            for item in entries:
                forms = ";".join(
                    f"{form}:{'.'.join(tags)}" for form, tags in item["forms"]
                )
                markers = ",".join(sorted(item["markers"]))
                raw.write(f"{word}\t{pos}\t{markers}\t{forms}\n".encode("utf-8"))
    tied = sum(1 for entries in words.values() if len(entries) > 1)
    print(f"{out}: {len(words)} words, {tied} with entries of as many senses")


if __name__ == "__main__":
    main()
