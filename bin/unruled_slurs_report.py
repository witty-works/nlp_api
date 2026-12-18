"""Words Wiktionary marks as slurs or insults that no active rule has as its
lemma, as a list for the rule editors to review (witty-works/rule-editor#217).

Reads a kaikki.org extract of Wiktionary (JSON lines, gzip) and the rule
data in database/dump.sql, and writes a TSV with one row per word: the word,
its parts of speech, the markers that selected it, the definition of its
first marked sense (empty where only a category on the whole page marks it
and no sense hints at which one is meant), the word it is a form of (for
plurals and spelling variants), and a link to the word on that language's
Wiktionary. A word is
listed when a sense of it, or for categories the whole entry, carries one of
these markers:

- en: the tags ``slur``, ``ethnic`` or ``offensive``, or a category such as
  "English ethnic slurs", "English religious slurs" or "English anti-LGBTQ
  slurs";
- fr: the tag ``offensive``, or a category starting with "Insultes en
  français" (which includes "Insultes en français québécois");
- de: the tag ``derogatory``, or a usage note such as "Schimpfwort",
  "beleidigend", "diskriminierend", "pejorativ" or one with "abwertend".
  Most German offensive words are only marked as derogatory, so this list is
  broader: it also holds plain negative words ("aalglatt").

``derogatory`` and ``pejorative`` are left out for English and French, as
they also mark plain negative words there. Affixes are skipped. A word
counts as covered when an active rule of its language has it, lower-cased,
as its lemma; pattern rules and inflected forms are not matched. The list
proposes candidates only: the dimension, alternatives and explanation of a
rule stay editorial work.

The extract is untrusted input: run the script with ``python -I``. Entries
and fields of an unexpected shape are skipped. Control characters in a cell
become spaces, and a cell that would start a spreadsheet formula gets a
leading apostrophe. The output is not committed. The script prints how many
marked words it found and how many of them a rule covers.

    python -I bin/unruled_slurs_report.py en kaikki.org-dictionary-English.jsonl.gz en.tsv
    python -I bin/unruled_slurs_report.py fr raw-wiktextract-data.jsonl.gz fr.tsv

The English extract is https://kaikki.org/dictionary/English/kaikki.org-dictionary-English.jsonl.gz,
the French and German ones are the raw extracts of https://kaikki.org/frwiktionary/
and https://kaikki.org/dewiktionary/.
"""

import argparse
import csv
import gzip
import json
import pathlib
import re
import sqlite3
import urllib.parse
from collections.abc import Iterable

ROOT = pathlib.Path(__file__).resolve().parents[1]
DUMP = ROOT / "database" / "dump.sql"
COLUMNS = ("word", "pos", "markers", "definition", "form_of", "wiktionary")
TAGS = {
    "en": {"slur", "ethnic", "offensive"},
    "fr": {"offensive"},
    "de": {"derogatory"},
}
RAW_TAGS = {
    "de": re.compile(
        r"schimpfwort|beleidig|rassistisch|diskriminierend|abwertend|pejorativ",
        re.IGNORECASE,
    )
}
HINT_TAGS = {"slur", "ethnic", "offensive", "derogatory", "pejorative", "vulgar"}
# A German note can deny the marker: "ursprüngliche Bedeutung, nicht pejorativ".
NEGATED = re.compile(
    r"\bnicht\s+(?:\w+\s+)?(?:pejorativ|abwertend|beleidigend)", re.IGNORECASE
)
AFFIXES = {"prefix", "suffix", "infix", "interfix", "circumfix", "affix"}
# "=" "+" "-" "@" and their fullwidth forms, which some spreadsheets read alike.
FORMULA_STARTS = ("=", "+", "-", "@", "＝", "＋", "－", "＠")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f  ]+")


def _strings(value) -> list[str]:
    """The strings of a list from the extract; anything else is skipped."""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _category_names(value) -> list[str]:
    """Category names: French gives strings, English objects with a name."""
    if not isinstance(value, list):
        return []
    names = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("name")
        if isinstance(item, str):
            names.append(item)
    return names


def is_marking_category(name: str, lang: str) -> bool:
    if lang == "en":
        return name.startswith("English ") and name.endswith(" slurs")
    if lang == "fr":
        return name.startswith("Insultes en français")
    return False


def sense_markers(sense: dict, lang: str) -> set[str]:
    """The markers of ``sense`` that make its word a candidate."""
    markers = TAGS[lang] & set(_strings(sense.get("tags")))
    raw = RAW_TAGS.get(lang)
    if raw:
        markers |= {
            tag.strip(" ,;")
            for tag in _strings(sense.get("raw_tags"))
            if raw.search(tag) and not NEGATED.search(tag)
        }
    markers |= {
        name
        for name in _category_names(sense.get("categories"))
        if is_marking_category(name, lang)
    }
    return markers


def _gloss(sense: dict) -> str:
    # A nested definition lists its parents' glosses first.
    glosses = _strings(sense.get("glosses"))
    return glosses[-1] if glosses else ""


def _form_of(sense: dict) -> list[str]:
    words = []
    for key in ("form_of", "alt_of"):
        value = sense.get(key)
        for item in value if isinstance(value, list) else []:
            word = item.get("word") if isinstance(item, dict) else None
            if isinstance(word, str):
                words.append(word)
    return words


def _entry_sense(hits: list[tuple[dict, set[str]]], senses: list[dict]) -> dict:
    """The sense to show for a word marked by a category on its whole entry:
    a marked sense, else one with a hint of offence, else none, since
    Wiktionnaire puts such categories on every entry of the page and the
    first sense is often a neutral one ("mongol")."""
    if hits:
        return hits[0][0]
    hinted = (s for s in senses if HINT_TAGS & set(_strings(s.get("tags"))))
    return next(hinted, {})


def _entries(extract: pathlib.Path) -> Iterable[dict]:
    with gzip.open(extract, "rt", encoding="utf-8") as f:
        for line in f:
            entry = json.loads(line)
            if isinstance(entry, dict):
                yield entry


def _is_candidate_entry(entry: dict, lang: str) -> bool:
    """Whether ``entry`` is a word of ``lang`` that is not an affix."""
    word, pos = entry.get("word"), entry.get("pos")
    if entry.get("lang_code") != lang or not isinstance(word, str) or not word:
        return False
    if not isinstance(pos, str) or pos in AFFIXES:
        return False
    return not (word.startswith("-") or word.endswith("-"))


def _hits(entry: dict, lang: str) -> list[tuple[dict, set[str]]]:
    """The senses of ``entry`` that make it a candidate, with their markers;
    a category on the whole entry counts for the sense ``_entry_sense``
    picks."""
    senses = [s for s in entry.get("senses") or [] if isinstance(s, dict)]
    hits = [(s, sense_markers(s, lang)) for s in senses]
    hits = [(s, m) for s, m in hits if m]
    entry_markers = {
        name
        for name in _category_names(entry.get("categories"))
        if is_marking_category(name, lang)
    }
    if entry_markers:
        hits.append((_entry_sense(hits, senses), entry_markers))
    return hits


def _add(row: dict, pos: str, sense: dict, markers: set[str]) -> None:
    if pos not in row["pos"]:
        row["pos"].append(pos)
    row["markers"] |= markers
    row["form_of"] += [w for w in _form_of(sense) if w not in row["form_of"]]


def marked(extract: pathlib.Path, lang: str) -> list[dict[str, str]]:
    """Every word of ``lang`` in ``extract`` with a marked sense or a marked
    entry, sorted."""
    found: dict[str, dict] = {}
    for entry in _entries(extract):
        if not _is_candidate_entry(entry, lang):
            continue
        for sense, markers in _hits(entry, lang):
            row = found.setdefault(
                entry["word"],
                {
                    "pos": [],
                    "markers": set(),
                    "definition": _gloss(sense),
                    "form_of": [],
                },
            )
            _add(row, entry["pos"], sense, markers)
    return [
        {
            "word": word,
            "pos": " ".join(row["pos"]),
            "markers": ", ".join(sorted(row["markers"])),
            "definition": row["definition"],
            "form_of": ", ".join(row["form_of"]),
            "wiktionary": f"https://{lang}.wiktionary.org/wiki/"
            + urllib.parse.quote(word.replace(" ", "_")),
        }
        for word, row in sorted(found.items(), key=lambda item: item[0].casefold())
    ]


def candidates(rows: list[dict[str, str]], rules: set[str]) -> list[dict[str, str]]:
    """The rows whose word is not among ``rules``, lower-cased rule lemmas."""
    return [row for row in rows if row["word"].lower() not in rules]


def rule_lemmas(dump: pathlib.Path, lang: str) -> set[str]:
    """The lemmas of the active rules of ``lang``, lower-cased."""
    db = sqlite3.connect(":memory:")
    db.executescript(dump.read_text(encoding="utf-8"))
    return {
        lemma.lower()
        for (lemma,) in db.execute(
            "SELECT lemma FROM rules_rule WHERE language = ? AND is_active", (lang,)
        )
        if lemma
    }


def cell(value: str) -> str:
    """``value`` as a safe spreadsheet cell: one line, and no formula."""
    value = CONTROL.sub(" ", value).strip()
    return "'" + value if value.startswith(FORMULA_STARTS) else value


def write(rows: list[dict[str, str]], out: pathlib.Path) -> None:
    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow([cell(row[column]) for column in COLUMNS])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("lang", choices=sorted(TAGS))
    parser.add_argument("extract", type=pathlib.Path)
    parser.add_argument("out", type=pathlib.Path)
    args = parser.parse_args()

    words = marked(args.extract, args.lang)
    listed = candidates(words, rule_lemmas(DUMP, args.lang))
    write(listed, args.out)
    print(
        f"{args.lang}: {len(words)} marked words, {len(words) - len(listed)} "
        f"covered by a rule, {len(listed)} listed in {args.out}"
    )


if __name__ == "__main__":
    main()
