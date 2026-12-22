"""One class per noun, merged from the class sources, corrections and
Witty's data (app/noun_classes.py, the word-data cache)."""

import gzip

import pytest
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


def test_persons_come_from_the_definitions_and_other_classes_from_the_wordnet(tmp_path):
    forms = data(
        tmp_path,
        "en",
        classes={
            "definitions": [("teacher", "person:1")],
            "oewn": [("teacher", "person:2"), ("idea", "abstract:3;thing:1")],
        },
    )
    assert forms.noun_class("teacher") == "person"
    assert forms.noun_class("idea") == "abstract"
    assert forms.noun_class("xyzzy") is None


def test_a_wordnet_person_majority_gives_no_class(tmp_path):
    # "computer": one person and one thing sense in Open English WordNet;
    # a rare person sense made things person words.
    forms = data(tmp_path, "en", classes={"oewn": [("computer", "person:1;thing:1"), ("clerk", "person:3")]})
    assert forms.noun_class("computer") is None
    assert forms.noun_class("clerk") is None


def test_french_definitions_before_wolf(tmp_path):
    forms = data(
        tmp_path,
        "fr",
        classes={
            "definitions": [("capitaine", "person:1"), ("équipe", "group:1")],
            "wolf": [("capitaine", "thing:3"), ("équipe", "thing:2"), ("idée", "abstract:2"), ("huile", "person:2")],
        },
    )
    assert forms.noun_class("capitaine") == "person"
    assert forms.noun_class("équipe") == "group"
    assert forms.noun_class("idée") == "abstract"
    assert forms.noun_class("huile") is None


ROW = "{source}\t{word}\tnoun\tclass\t{action}\t{value}\tpending https://github.com/example/issues/1\treason"


def test_a_correction_sets_a_class(tmp_path):
    row = ROW.format(source="oewn", word="fan", action="set", value="thing")
    forms = data(tmp_path, "en", classes={"oewn": [("fan", "person:1;thing:1")]}, corrections=[row])
    assert forms.noun_class("fan") == "thing"


def test_a_correction_removes_a_class_so_the_next_source_answers(tmp_path):
    row = ROW.format(source="definitions", word="chien", action="remove", value="person")
    forms = data(
        tmp_path,
        "fr",
        classes={"definitions": [("chien", "person:1")], "wolf": [("chien", "thing:6;person:3")]},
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
    forms = data(tmp_path, "de", classes={"definitions": [("Leiter", "person:1"), ("Arzt", "person:1")]})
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


# The person check's lists (app/db.py): the rule tables' ner first, the
# merged classes for nouns the tables lack.

_DB = {}


def loaded_db():
    if not _DB:
        from fastapi.testclient import TestClient

        from app.main import app

        with TestClient(app):
            _DB["db"] = app.state.context.db
    return _DB["db"]


def test_a_person_noun_the_table_lacks_is_a_person_word():
    assert "glassblower" in loaded_db().person_words["en"]


def test_an_abstract_noun_the_table_lacks_is_a_misc_word():
    assert "serendipity" in loaded_db().misc_words["en"]


def test_a_table_value_wins():
    # The table has "staff" as a group; OEWN ties abstract, group and thing.
    db = loaded_db()
    assert "staff" in db.person_words["en"]
    assert "staff" not in db.misc_words["en"]


def test_a_table_row_of_another_class_keeps_the_word_out_of_both_lists():
    # "check" is a thing in the table, abstract in OEWN.
    db = loaded_db()
    assert "check" not in db.person_words["en"]
    assert "check" not in db.misc_words["en"]


def test_the_inklusivum_check_reads_an_added_person_noun():
    # Both readers of person_words (check_person_noun and the Inklusivum
    # check, app/rule_check.py) look German nouns up lower-cased.
    assert "abenteurer" in loaded_db().person_words["de"]


def test_the_lists_are_sets():
    db = loaded_db()
    assert isinstance(db.person_words["en"], set)
    assert isinstance(db.misc_words["fr"], set)


def test_an_animal_beats_person_on_a_tie():
    # "lion": the animal, and figuratively a celebrity.
    assert one_class(Counter({"animal": 1, "person": 1})) == "animal"


def test_animals_are_not_person_words():
    # As many animal as person senses: the animal wins the tie. A word with
    # more person senses ("wolf" in OEWN, "a man who is aggressive with
    # women") stays a person.
    db = loaded_db()
    assert not {"lion", "louve"} & db.person_words["fr"]
    assert not {"lion", "bear"} & db.person_words["en"]
    assert "löwe" not in db.person_words["de"]


def test_a_named_person_does_not_make_a_common_noun_a_person_word():
    assert "baum" not in loaded_db().person_words["de"]


@pytest.mark.parametrize(
    ("lang", "word"),
    [
        ("en", "computer"),
        ("en", "data"),
        ("en", "school"),
        ("de", "flugzeug"),
        ("de", "schule"),
        ("fr", "machine"),
        ("fr", "huile"),
        # Agent nouns that are mostly a program, a device or a company;
        # Witty's data classes them.
        ("en", "browser"),
        ("en", "receiver"),
        ("en", "publisher"),
        ("de", "anbieter"),
        ("de", "betreiber"),
        ("de", "veranstalter"),
    ],
)
def test_a_thing_with_a_rare_person_sense_is_no_person_word(lang, word):
    # These made rules meant for people fire on "The computer is too slow."
    assert word not in loaded_db().person_words[lang]


@pytest.mark.parametrize(("lang", "word"), [("en", "glassblower"), ("de", "abenteurer"), ("fr", "pâtissier")])
def test_a_person_the_tables_lack_is_a_person_word(lang, word):
    assert word in loaded_db().person_words[lang]
