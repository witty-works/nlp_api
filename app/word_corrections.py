"""The hand-edited word data, applied over the sources when the word-data
cache is built (app/word_forms.py).

- ``corrections/<lang>.tsv`` overrides a source's entry until the source is
  fixed; each row links the report raised with the source, or the tracking
  issue while it is pending.
- ``witty/<lang>.tsv`` holds Witty's own noun data.

Both are plain TSV files with a header row, changed by pull request. The
format is described in training_data/word_forms/README.md.
"""

import csv
import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from app.noun_classes import CLASSES as NOUN_CLASSES, one_class

if TYPE_CHECKING:
    from collections import Counter

    from app.word_forms import Entry

# Wiktionary gives forms and markers; the others a noun's class
# (app/noun_classes.py).
CLASS_SOURCES = frozenset({"definitions", "oewn", "odenet", "wolf"})
SOURCES = frozenset({"wiktionary"}) | CLASS_SOURCES
POS = frozenset({"noun", "verb", "adj"})
ACTIONS = frozenset({"set", "remove"})
CORRECTION_COLUMNS = (
    "source",
    "word",
    "pos",
    "field",
    "action",
    "value",
    "report",
    "reason",
)
CLASSES = frozenset(NOUN_CLASSES)
GENDERS = frozenset({"masculine", "feminine", "neuter"})
WITTY_COLUMNS = ("word", "class", "collective", "feminine", "masculine", "genders", "note")
# The cache encodes forms as "form:tag.tag;form:tag" and markers as
# "marker,marker" (app/word_forms.py).
RESERVED = frozenset("\t\n\r;:,")


@dataclass(frozen=True)
class Correction:
    """One override of a source's entry: ``field`` is ``"marker"`` or a
    form's tag set as the data writes it, sorted and dot-joined
    ("comparative", "participle.past")."""

    source: str
    word: str
    pos: str
    field: str
    action: str
    value: str
    report: str
    reason: str
    line: int

    @property
    def pending(self) -> bool:
        """Whether the report is still to be raised with the source."""
        return self.report.startswith("pending ")

    @property
    def is_class(self) -> bool:
        """Whether this corrects a noun's class, not Wiktionary's entry."""
        return self.field == "class"

    @property
    def tags(self) -> frozenset[str]:
        """The tags of the forms this corrects; empty for a marker."""
        return frozenset() if self.field == "marker" else frozenset(self.field.split("."))


def _rows(path: Path, columns: tuple[str, ...]):
    """The rows of the TSV file at ``path`` with their line numbers, after
    checking its header and column count."""
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        for number, row in enumerate(reader, start=1):
            if number == 1:
                if tuple(row) != columns:
                    raise ValueError(f"{path}:1: the header must be {'<tab>'.join(columns)}")
                continue
            if len(row) != len(columns):
                raise ValueError(f"{path}:{number}: {len(columns)} columns expected, {len(row)} found")
            yield number, dict(zip(columns, row))


def _has_space(text: str) -> bool:
    return any(c.isspace() for c in text)


def _is_phrase_form(text: str) -> bool:
    """A form of several words: only a comparison with "more" or "most", as
    the data keeps (bin/build_word_forms.py), with single plain spaces."""
    words = text.split(" ")
    return words[0] in ("more", "most") and len(words) > 1 and not any(
        not word or _has_space(word) for word in words
    )


def _is_url(text: str) -> bool:
    return text.startswith("https://") and len(text) > len("https://") and " " not in text


def _key_problem(row: dict[str, str]) -> str | None:
    """A problem with what the row corrects: source, word, part of
    speech and action."""
    if row["source"] not in SOURCES:
        return f"unknown source {row['source']!r}"
    if not row["word"] or RESERVED & set(row["word"]) or _has_space(row["word"]):
        return "the word is empty or contains a space, ';', ':' or ','"
    if row["pos"] not in POS:
        return f"unknown part of speech {row['pos']!r}"
    if row["action"] not in ACTIONS:
        return f"unknown action {row['action']!r}"
    return None


def _field_problem(row: dict[str, str]) -> str | None:
    """A problem with the field and the value set or removed."""
    value = row["value"]
    if (row["field"] == "class") != (row["source"] in CLASS_SOURCES):
        return f"the field 'class' goes with a class source ({', '.join(sorted(CLASS_SOURCES))})"
    if row["field"] == "class" and (row["pos"] != "noun" or value not in CLASSES):
        return f"a class is one of {', '.join(NOUN_CLASSES)}, of a noun"
    if not value or RESERVED & set(value):
        return "the value is empty or contains a tab, ';', ':' or ','"
    if _has_space(value) and not _is_phrase_form(value):
        return "a value of several words is a 'more'/'most' comparison, with single spaces"
    if row["field"] not in ("marker", "class"):
        tags = row["field"].split(".")
        if not all(tags) or tags != sorted(tags) or RESERVED & set(row["field"]) or _has_space(row["field"]):
            return "the field is 'marker' or a form's tags, sorted and dot-joined"
    return None


def _report_problem(row: dict[str, str]) -> str | None:
    """A problem with the report and the reason."""
    if not _is_url(row["report"].removeprefix("pending ")):
        return "the report is an https URL, or 'pending' and the tracking issue's URL"
    if not row["reason"].strip():
        return "the reason is empty"
    return None


def _correction_problem(row: dict[str, str]) -> str | None:
    """What is wrong with a correction row, in column order; none if
    nothing is."""
    return _key_problem(row) or _field_problem(row) or _report_problem(row)


def read_corrections(path: Path) -> list[Correction]:
    """The corrections in ``path``, in file order; none where the file does
    not exist. Raises ``ValueError`` naming the file and line of the first
    invalid row."""
    if not path.exists():
        return []
    corrections = []
    previous = None
    sets = set()
    for number, row in _rows(path, CORRECTION_COLUMNS):
        problem = _correction_problem(row)
        if problem:
            raise ValueError(f"{path}:{number}: {problem}")
        key = (row["word"], row["pos"], row["field"], row["value"], row["source"])
        if previous is not None and key == previous:
            raise ValueError(f"{path}:{number}: the same correction as the line before")
        if previous is not None and key < previous:
            raise ValueError(f"{path}:{number}: rows are sorted by word, pos, field and value")
        previous = key
        if row["action"] == "set":
            field = (row["word"], row["pos"], row["field"], row["source"])
            if field in sets:
                raise ValueError(
                    f"{path}:{number}: a second set of the same field would replace the first;"
                    " use set for one form and leave or remove the others"
                )
            sets.add(field)
        corrections.append(Correction(**row, line=number))
    return corrections


def _apply(entry: "Entry", correction: Correction) -> "Entry":
    if correction.field == "marker":
        markers = (
            entry.markers | {correction.value}
            if correction.action == "set"
            else entry.markers - {correction.value}
        )
        return dataclasses.replace(entry, markers=markers)
    tags = correction.tags
    if correction.action == "remove":
        forms = tuple(f for f in entry.forms if f != (correction.value, tags))
    else:
        forms = []
        placed = False
        for form in entry.forms:
            if form[1] != tags:
                forms.append(form)
            elif not placed:
                forms.append((correction.value, tags))
                placed = True
        if not placed:
            forms.append((correction.value, tags))
        forms = tuple(forms)
    return dataclasses.replace(entry, forms=forms)


def apply_corrections(
    word: str, pos: str, entries: list["Entry"], corrections: list[Correction]
) -> list["Entry"]:
    """The ``entries`` of ``word`` as ``pos`` with the corrections of that
    word applied in file order, to every entry. A ``set`` on a word without
    entries creates one."""
    # Imported here: app.word_forms applies corrections when it builds its
    # cache, so it imports this module.
    from app.word_forms import Entry

    mine = [c for c in corrections if (c.word, c.pos) == (word, pos)]
    if not entries and any(c.action == "set" for c in mine):
        entries = [Entry(word, pos)]
    result = list(entries)
    for correction in mine:
        result = [_apply(entry, correction) for entry in result]
    return result


@dataclass(frozen=True)
class Finding:
    """What the check of a correction found: ``"stale"`` (it changes
    nothing in the source), ``"added"`` (it adds an entry the source does
    not have), ``"case"`` (it adds an entry the source has in another case,
    which is an error), ``"shadowed"`` (it corrects a capitalised entry the
    API never reaches, as it looks up the lower-case one first; an error),
    ``"unknown"`` (it sets tags or a marker the source never uses; an
    error), or ``"pending"`` (its report is still to be raised)."""

    kind: str
    correction: Correction


def _unknown(correction: Correction, known: dict[str, tuple[set, set]] | None) -> bool:
    """Whether a ``set`` names tags or a marker the source never uses for
    the part of speech (``known`` maps it to its tags and markers): a
    misspelling that would change nothing the API reads."""
    if known is None or correction.action != "set":
        return False
    tags, markers = known.get(correction.pos, (set(), set()))
    if correction.field == "marker":
        return correction.value not in markers
    return not correction.tags <= tags


def _class_finding(correction: Correction, counts) -> str | None:
    """What the check of a class correction finds against the senses per
    class its source gives the word (``None`` where it has no entry)."""
    if counts is None:
        return "added" if correction.action == "set" else "stale"
    agrees = one_class(counts) == correction.value
    if correction.action == "set":
        return "stale" if agrees else None
    return None if agrees else "stale"


def check_corrections(
    corrections: list[Correction],
    source: Callable[[str, str], list["Entry"]],
    known: dict[str, tuple[set, set]] | None = None,
    classes: Callable[[str, str], "Counter | None"] | None = None,
) -> list[Finding]:
    """The findings of each correction, checked on its own against the
    uncorrected entries ``source(word, pos)`` returns and, given ``known``,
    against the tags and markers the source uses per part of speech; a
    class correction against the senses per class ``classes(source,
    word)`` returns."""
    findings = []
    for correction in corrections:
        if correction.is_class:
            if classes is None:
                raise ValueError("class corrections are checked against the class sources")
            kinds = [_class_finding(correction, classes(correction.source, correction.word))]
        else:
            kinds = _entry_findings(correction, source, known)
        findings += [Finding(kind, correction) for kind in kinds if kind]
        if correction.pending:
            findings.append(Finding("pending", correction))
    return findings


def _entry_findings(
    correction: Correction,
    source: Callable[[str, str], list["Entry"]],
    known: dict[str, tuple[set, set]] | None,
) -> list[str | None]:
    """The findings of a correction of a word's entries: an unknown tag or
    marker, a capitalised word the API never reaches (it looks up the
    lower-case one first), and what _entry_finding finds."""
    word, pos = correction.word, correction.pos
    lower = word.lower()
    shadowed = word != lower and word == word[:1].upper() + word[1:].lower() and source(lower, pos)
    return [
        "unknown" if _unknown(correction, known) else None,
        "shadowed" if shadowed else None,
        _entry_finding(correction, source),
    ]


def _entry_finding(correction: Correction, source: Callable[[str, str], list["Entry"]]) -> str | None:
    """``"added"`` for a set on a word the source lacks, ``"case"`` where
    it has the word in another case, ``"stale"`` where the correction
    changes nothing; otherwise none."""
    word, pos = correction.word, correction.pos
    entries = source(word, pos)
    if not entries and correction.action == "set":
        others = {word.lower(), word[:1].upper() + word[1:].lower()} - {word}
        return "case" if any(source(other, pos) for other in others) else "added"
    if apply_corrections(word, pos, entries, [correction]) == list(entries):
        return "stale"
    return None


@dataclass(frozen=True)
class WittyNoun:
    """Witty's own data on a noun: where a value is empty, the sources
    decide."""

    word: str
    noun_class: str | None
    collective: tuple[str, ...]
    feminine: str | None
    masculine: str | None
    genders: frozenset[str]
    note: str


def _list(text: str) -> list[str]:
    return text.split(";") if text else []


def _witty_problem(row: dict[str, str]) -> str | None:
    if not row["word"]:
        return "the word is empty"
    # The note is free text.
    if any(set(row[column]) & (RESERVED - {";"}) for column in WITTY_COLUMNS[:-1]):
        return "a value contains a tab, ':' or ','"
    if any(";" in row[column] for column in ("word", "class", "feminine", "masculine")):
        return "only collective and genders take several values"
    if any(_has_space(row[column]) for column in ("word", "class", "feminine", "masculine", "genders")):
        return "a word, class, form or gender contains a space"
    if any(item != item.strip() or "  " in item for item in _list(row["collective"])):
        return "a collective noun has spaces around it or two in a row"
    if row["class"] and row["class"] not in CLASSES:
        return f"unknown class {row['class']!r}"
    if not all(_list(row["collective"])) or not all(_list(row["genders"])):
        return "an empty value in a ';'-separated list"
    if not set(_list(row["genders"])) <= GENDERS:
        return f"genders are {', '.join(sorted(GENDERS))}"
    if not row["note"].strip():
        return "the note is empty"
    if not any(row[column] for column in WITTY_COLUMNS[1:-1]):
        return "the row holds nothing but a note"
    return None


def read_witty(path: Path) -> dict[str, WittyNoun]:
    """Witty's nouns in ``path`` by word; none where the file does not
    exist. Raises ``ValueError`` naming the file and line of the first
    invalid row."""
    if not path.exists():
        return {}
    nouns: dict[str, WittyNoun] = {}
    previous = None
    for number, row in _rows(path, WITTY_COLUMNS):
        problem = _witty_problem(row)
        if problem:
            raise ValueError(f"{path}:{number}: {problem}")
        if previous is not None and row["word"] <= previous:
            raise ValueError(f"{path}:{number}: rows are sorted by word, each word once")
        previous = row["word"]
        nouns[row["word"]] = WittyNoun(
            word=row["word"],
            noun_class=row["class"] or None,
            collective=tuple(_list(row["collective"])),
            feminine=row["feminine"] or None,
            masculine=row["masculine"] or None,
            genders=frozenset(_list(row["genders"])),
            note=row["note"],
        )
    return nouns
