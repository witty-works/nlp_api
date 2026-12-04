"""The committed hand-edited word data (training_data/word_forms/corrections
and witty): valid, and every correction still needed."""

import gzip
import warnings

import pytest

from app.noun_classes import class_files, read_classes
from app.word_corrections import check_corrections, read_corrections, read_witty
from app.word_forms import DATA_DIR, Entry, _parse_forms, inputs

LANGUAGES = sorted(path.name.split(".")[0] for path in DATA_DIR.glob("*.tsv.gz"))


def source_entries(path, keys):
    """The uncorrected entries of the Wiktionary file at ``path`` for each
    of ``keys`` (word, part of speech), and the tags and markers the file
    uses per part of speech, in one pass over the file."""
    entries = {}
    known = {}
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        for line in lines:
            if line.startswith("#"):
                continue
            word, pos, markers, forms = line.rstrip("\n").split("\t")
            entry = Entry(word, pos, frozenset(m for m in markers.split(",") if m), _parse_forms(forms))
            tags, used = known.setdefault(pos, (set(), set()))
            used |= entry.markers
            for _, own in entry.forms:
                tags |= own
            if (word, pos) in keys:
                entries.setdefault((word, pos), []).append(entry)
    return entries, known


def findings(lang):
    files = inputs(lang)
    corrections = read_corrections(files["corrections"])
    # The other cases of each word, for the check of a word in the wrong case.
    keys = {
        (variant, c.pos)
        for c in corrections
        for variant in (c.word, c.word.lower(), c.word[:1].upper() + c.word[1:].lower())
    }
    entries, known = source_entries(files["wiktionary"], keys)
    sources = class_files(lang, DATA_DIR)
    loaded = {}

    def classes(source, word):
        if source not in loaded:
            loaded[source] = read_classes(sources[source]) if source in sources else {}
        return loaded[source].get(word)

    return check_corrections(
        corrections, lambda word, pos: entries.get((word, pos), []), known=known, classes=classes
    )


def describe(finding):
    c = finding.correction
    return f"{finding.kind}: line {c.line} {c.word} ({c.pos}) {c.field} {c.action} {c.value}, {c.report}"


def test_there_is_word_data():
    assert "en" in LANGUAGES


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_hand_edited_files_are_valid(lang):
    files = inputs(lang)
    read_corrections(files["corrections"])
    read_witty(files["witty"])


@pytest.mark.parametrize("lang", LANGUAGES)
def test_no_correction_is_stale_or_in_the_wrong_case(lang):
    # A stale correction is one Wiktionary now agrees with: remove the row.
    # A shadowed one corrects a capitalised entry the API never reaches; an
    # unknown one names tags or a marker the source never uses (a typo).
    problems = [f for f in findings(lang) if f.kind in ("stale", "case", "shadowed", "unknown")]
    assert problems == [], "\n".join(map(describe, problems))


@pytest.mark.parametrize("lang", LANGUAGES)
def test_pending_and_added_corrections_are_listed(lang):
    # Shown in the warnings summary, so that none is forgotten.
    for finding in findings(lang):
        if finding.kind in ("pending", "added"):
            warnings.warn(f"{lang} correction {describe(finding)}", stacklevel=1)
