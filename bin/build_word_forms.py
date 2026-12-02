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


def entry_of(entry: dict) -> dict:
    """The markers, forms and number of senses of a Wiktionary entry."""
    markers = MARKERS & set(entry.get("tags") or [])
    senses = 0
    for sense in entry.get("senses", []):
        tags = set(sense.get("tags", []))
        markers |= MARKERS & tags
        # A sense that is a form of another word ("found" as the past of
        # "find") is not a meaning of this one.
        if "form-of" not in tags:
            senses += 1
    for head in entry.get("head_templates", []):
        expansion = head.get("expansion", "")
        markers |= {m for text, m in HEAD_MARKERS.items() if text in expansion}
    # Each use of a form keeps its own tags: "chose" is the past, and,
    # colloquially only, the participle. A dict keeps Wiktionary's order.
    forms: dict[tuple[str, tuple[str, ...]], None] = {}
    for form in entry.get("forms", []):
        text = form.get("form", "")
        tags = form.get("tags") or []
        if (
            usable(text)
            and not DROP_FORM_TAGS & set(tags)
            and is_form_of(entry.get("word", ""), entry.get("pos", ""), text, tags)
        ):
            forms.setdefault((text, tuple(sorted(tags))), None)
    return {"senses": senses, "markers": markers, "forms": list(forms)}


def collect(path: Path, lang: str) -> dict[tuple[str, str], list[dict]]:
    """The entries kept per word and part of speech: those with the most
    senses."""
    words: dict[tuple[str, str], list[dict]] = {}
    with gzip.open(path, "rt", encoding="utf-8") as source:
        for line in source:
            entry = json.loads(line)
            word = entry.get("word", "")
            pos = entry.get("pos")
            if entry.get("lang_code") != lang or pos not in POS:
                continue
            if " " in word or not usable(word):
                continue
            if "form-of" in (entry.get("tags") or []):
                continue
            words.setdefault((word, pos), []).append(entry_of(entry))
    kept = {}
    for key, entries in words.items():
        most = max(item["senses"] for item in entries)
        top = [item for item in entries if item["senses"] == most]
        # An entry with only forms of other words, or with nothing the API
        # uses, leaves the word to the words it is a form of ("is", "be").
        if most and any(item["markers"] or item["forms"] for item in top):
            kept[key] = top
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
