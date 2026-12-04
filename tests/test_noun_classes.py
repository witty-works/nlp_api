"""One class per noun, merged from the class sources, corrections and
Witty's data (app/noun_classes.py, the word-data cache)."""

import gzip
import sqlite3
from collections import Counter

from app.noun_classes import one_class
from app.word_corrections import CORRECTION_COLUMNS, WITTY_COLUMNS, check_corrections, read_corrections
from app.word_forms import WordForms


def test_most_senses_win():
    assert one_class(Counter({"abstract": 3, "person": 2})) == "abstract"


def test_a_tie_goes_to_person():
    # "Leiter": the leader and the ladder.
    assert one_class(Counter({"person": 1, "thing": 1})) == "person"
    assert one_class(Counter({"group": 2, "abstract": 2})) == "group"


def write_gz(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write("# header\n" + "".join(line + "\n" for line in lines))


def data(tmp_path, lang, wiktionary=(), classes=None, corrections=(), witty=()):
    """A data directory: Wiktionary rows (word, pos, markers, forms), class
    rows per source (word, "class:count;…"), correction rows and Witty rows
    as tab-joined strings without their header."""
    write_gz(tmp_path / f"{lang}.tsv.gz", ["\t".join(row) for row in wiktionary])
    for source, rows in (classes or {}).items():
        write_gz(tmp_path / source / f"{lang}.tsv.gz", [f"{word}\tnoun\t{senses}" for word, senses in rows])
    if corrections:
        (tmp_path / "corrections").mkdir(exist_ok=True)
        (tmp_path / "corrections" / f"{lang}.tsv").write_text(
            "\t".join(CORRECTION_COLUMNS) + "\n" + "".join(row + "\n" for row in corrections), encoding="utf-8"
        )
    if witty:
        (tmp_path / "witty").mkdir(exist_ok=True)
        (tmp_path / "witty" / f"{lang}.tsv").write_text(
            "\t".join(WITTY_COLUMNS) + "\n" + "".join(row + "\n" for row in witty), encoding="utf-8"
        )
    return WordForms(lang, tmp_path)


def test_one_source_gives_the_class(tmp_path):
    forms = data(tmp_path, "en", classes={"oewn": [("teacher", "person:2"), ("idea", "abstract:3;thing:1")]})
    assert forms.noun_class("teacher") == "person"
    assert forms.noun_class("idea") == "abstract"
    assert forms.noun_class("xyzzy") is None


def test_french_sources_in_order(tmp_path):
    forms = data(
        tmp_path,
        "fr",
        wiktionary=[("capitaine", "noun", "masculine,person", "capitaines:plural")],
        classes={
            "wikidata": [("équipe", "group:1")],
            "wolf": [("capitaine", "thing:3"), ("équipe", "thing:2"), ("idée", "abstract:2")],
        },
    )
    # Wiktionary's person marker before WOLF; Wikidata before WOLF; WOLF
    # where neither answers.
    assert forms.noun_class("capitaine") == "person"
    assert forms.noun_class("équipe") == "group"
    assert forms.noun_class("idée") == "abstract"


def test_wikidata_other_lets_wolf_answer(tmp_path):
    forms = data(tmp_path, "fr", classes={"wikidata": [("année", "thing:2")], "wolf": [("année", "abstract:3")]})
    assert forms.noun_class("année") == "abstract"


ROW = "{source}\t{word}\tnoun\tclass\t{action}\t{value}\tpending https://github.com/example/issues/1\treason"


def test_a_correction_sets_a_class(tmp_path):
    row = ROW.format(source="oewn", word="fan", action="set", value="thing")
    forms = data(tmp_path, "en", classes={"oewn": [("fan", "person:1;thing:1")]}, corrections=[row])
    assert forms.noun_class("fan") == "thing"


def test_a_correction_removes_a_class_so_the_next_source_answers(tmp_path):
    row = ROW.format(source="wikidata", word="chien", action="remove", value="person")
    forms = data(
        tmp_path,
        "fr",
        classes={"wikidata": [("chien", "person:1")], "wolf": [("chien", "thing:6;person:3")]},
        corrections=[row],
    )
    assert forms.noun_class("chien") == "thing"


def test_witty_class_wins(tmp_path):
    forms = data(
        tmp_path,
        "en",
        classes={"oewn": [("staff", "group:3")]},
        witty=["staff\tperson\t\t\t\t\tused for one person in the rules"],
    )
    assert forms.noun_class("staff") == "person"


def test_a_capitalised_entry_does_not_class_the_lower_case_word(tmp_path):
    forms = data(tmp_path, "en", classes={"oewn": [("Bush", "person:2"), ("bush", "thing:3")]})
    assert forms.noun_classes()["bush"] == "thing"
    assert "Bush" not in forms.noun_classes()


def test_german_classes_are_keyed_in_lower_case(tmp_path):
    forms = data(tmp_path, "de", classes={"odenet": [("Leiter", "person:2;thing:2"), ("Arzt", "person:1")]})
    assert forms.noun_classes() == {"leiter": "person", "arzt": "person"}


def test_a_class_correction_leaves_the_forms_unchanged(tmp_path):
    wiktionary = [("fan", "noun", "", "fans:plural")]
    classes = {"oewn": [("fan", "person:1;thing:1")]}
    plain = tmp_path / "plain"
    corrected = tmp_path / "corrected"
    data(plain, "en", wiktionary=wiktionary, classes=classes)
    data(
        corrected,
        "en",
        wiktionary=wiktionary,
        classes=classes,
        corrections=[ROW.format(source="oewn", word="fan", action="set", value="thing")],
    )

    def rows(directory):
        db = sqlite3.connect(directory / "en.sqlite")
        return [db.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall() for table in ("words", "forms")]

    assert rows(plain) == rows(corrected)


def test_a_stale_class_correction_fails(tmp_path):
    path = tmp_path / "en.tsv"
    path.write_text(
        "\t".join(CORRECTION_COLUMNS)
        + "\n"
        + ROW.format(source="oewn", word="teacher", action="set", value="person")
        + "\n",
        encoding="utf-8",
    )
    corrections = read_corrections(path)
    found = check_corrections(
        corrections, lambda word, pos: [], classes=lambda source, word: Counter({"person": 2})
    )
    assert [finding.kind for finding in found] == ["stale", "pending"]


def test_a_class_correction_on_a_word_the_source_lacks_is_added(tmp_path):
    path = tmp_path / "en.tsv"
    path.write_text(
        "\t".join(CORRECTION_COLUMNS) + "\n" + ROW.format(source="oewn", word="xyzzy", action="set", value="person") + "\n",
        encoding="utf-8",
    )
    found = check_corrections(read_corrections(path), lambda word, pos: [], classes=lambda source, word: None)
    assert [finding.kind for finding in found] == ["added", "pending"]


def test_a_class_row_needs_a_class_source(tmp_path):
    import pytest

    path = tmp_path / "en.tsv"
    path.write_text(
        "\t".join(CORRECTION_COLUMNS)
        + "\n"
        + ROW.format(source="wiktionary", word="teacher", action="set", value="person")
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="class"):
        read_corrections(path)
