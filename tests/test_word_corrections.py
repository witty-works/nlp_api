"""The hand-edited word data: corrections of a source and Witty's own noun
data (app/word_corrections.py)."""

import pytest

from app.word_corrections import (
    Correction,
    apply_corrections,
    check_corrections,
    read_corrections,
    read_witty,
)
from app.word_forms import Entry

HEADER = "source\tword\tpos\tfield\taction\tvalue\treport\treason\n"
ROW = (
    "wiktionary\tcruel\tadj\tcomparative\tremove\tcrueler"
    "\tpending https://github.com/witty-works/nlp_api/issues/1374"
    "\tUS spelling without a label\n"
)


def write(directory, text):
    path = directory / "xx.tsv"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_correction_is_read(tmp_path):
    [c] = read_corrections(write(tmp_path, HEADER + ROW))
    assert (c.source, c.word, c.pos, c.field, c.action, c.value) == (
        "wiktionary",
        "cruel",
        "adj",
        "comparative",
        "remove",
        "crueler",
    )
    assert c.pending
    assert c.line == 2


def test_a_reported_correction_is_not_pending(tmp_path):
    row = ROW.replace("pending https", "https")
    [c] = read_corrections(write(tmp_path, HEADER + row))
    assert not c.pending


def test_no_file_means_no_corrections(tmp_path):
    assert read_corrections(tmp_path / "xx.tsv") == []


@pytest.mark.parametrize(
    "change",
    [
        # Characters of the cache's encoding of forms and markers.
        ("crueler", "crue;ler"),
        ("crueler", "crue:ler"),
        ("crueler", "crue,ler"),
        ("\tcrueler\t", "\t\t"),
        ("\tremove\t", "\treplace\t"),
        # Sources come with their files; only Wiktionary has one so far.
        ("wiktionary", "oewn"),
        ("\tadj\t", "\tadverb\t"),
        ("pending https", "pending http"),
        ("pending https", "soon https"),
        ("US spelling without a label", ""),
        # Tags as in the data: sorted, dot-joined.
        ("comparative", "superlative.comparative"),
        ("comparative", "comparative..x"),
        ("\tcomparative\t", "\t\t"),
        # A missing column.
        ("\tUS spelling without a label", ""),
    ],
)
def test_an_invalid_row_names_its_line(tmp_path, change):
    path = write(tmp_path, HEADER + ROW.replace(*change, 1))
    with pytest.raises(ValueError, match=r"xx\.tsv:2: "):
        read_corrections(path)


@pytest.mark.parametrize(
    "change",
    [
        # Invisible in a diff, and a different word or form in the cache.
        ("\tcrueler\t", "\tcrueler \t"),
        ("\tcruel\t", "\tcruel\u00a0\t"),
        ("\tcruel\t", "\t cruel\t"),
        ("\tcrueler\t", "\tcrue ler\t"),
        ("\tcomparative\t", "\tcomparative \t"),
        ("pending https", " pending https"),
    ],
)
def test_spaces_around_or_in_a_word_or_value_are_rejected(tmp_path, change):
    path = write(tmp_path, HEADER + ROW.replace(*change, 1))
    with pytest.raises(ValueError, match=r"xx\.tsv:2: "):
        read_corrections(path)


def test_a_form_of_several_words_is_allowed(tmp_path):
    row = ROW.replace("\tcrueler\t", "\tmore cruel\t")
    assert read_corrections(write(tmp_path, HEADER + row))[0].value == "more cruel"


def test_a_second_set_of_the_same_field_is_rejected(tmp_path):
    # Each set replaces all forms of its tags: only one would remain.
    first = ROW.replace("\tremove\tcrueler", "\tset\tcrueller")
    second = ROW.replace("\tremove\tcrueler", "\tset\tmore cruel")
    path = write(tmp_path, HEADER + first + second)
    with pytest.raises(ValueError, match=r"xx\.tsv:3: .*set"):
        read_corrections(path)
    # Removing several forms of one field is fine.
    removals = ROW + ROW.replace("crueler", "more cruel")
    assert len(read_corrections(write(tmp_path, HEADER + removals))) == 2


def test_a_set_and_a_remove_of_one_form_are_rejected(tmp_path):
    path = write(tmp_path, HEADER + ROW + ROW.replace("\tremove\t", "\tset\t"))
    with pytest.raises(ValueError, match=r"xx\.tsv:3: "):
        read_corrections(path)


def test_a_wrong_header_is_rejected(tmp_path):
    path = write(tmp_path, HEADER.replace("reason", "why") + ROW)
    with pytest.raises(ValueError, match=r"xx\.tsv:1: "):
        read_corrections(path)


def test_a_duplicate_row_is_rejected(tmp_path):
    path = write(tmp_path, HEADER + ROW + ROW)
    with pytest.raises(ValueError, match=r"xx\.tsv:3: "):
        read_corrections(path)


def test_rows_out_of_order_are_rejected(tmp_path):
    later = ROW.replace("crueler", "cruelest").replace("comparative", "superlative")
    path = write(tmp_path, HEADER + later + ROW)
    with pytest.raises(ValueError, match=r"xx\.tsv:3: "):
        read_corrections(path)


C = frozenset({"comparative"})
P = frozenset({"plural"})
CRUEL = Entry(
    "cruel",
    "adj",
    frozenset(),
    (("crueler", C), ("crueller", C), ("more cruel", C)),
)
PENDING = "pending https://github.com/witty-works/nlp_api/issues/1374"


def corr(word="cruel", pos="adj", field="comparative", action="remove", value="crueler", report=PENDING):
    return Correction("wiktionary", word, pos, field, action, value, report, "a reason", 2)


def test_removing_a_form_makes_the_next_one_first():
    [entry] = apply_corrections("cruel", "adj", [CRUEL], [corr()])
    assert entry.forms == (("crueller", C), ("more cruel", C))


def test_a_form_with_other_tags_is_not_removed():
    entry = Entry("cruel", "adj", frozenset(), (("crueler", frozenset({"comparative", "US"})),))
    assert apply_corrections("cruel", "adj", [entry], [corr()]) == [entry]


def test_setting_a_form_replaces_all_forms_of_its_tags_in_place():
    superlative = ("cruelest", frozenset({"superlative"}))
    entry = Entry("cruel", "adj", frozenset(), (superlative,) + CRUEL.forms)
    [corrected] = apply_corrections("cruel", "adj", [entry], [corr(action="set", value="crueller")])
    assert corrected.forms == (superlative, ("crueller", C))


def test_setting_a_new_form_adds_it_at_the_end():
    entry = Entry("cruel", "adj", frozenset(), (("cruelest", frozenset({"superlative"})),))
    [corrected] = apply_corrections("cruel", "adj", [entry], [corr(action="set", value="crueller")])
    assert corrected.forms[-1] == ("crueller", C)


def test_a_marker_is_removed_or_set():
    life = Entry("life", "noun", frozenset({"countable", "usually-uncountable"}), (("lives", P),))
    [entry] = apply_corrections(
        "life", "noun", [life], [corr("life", "noun", "marker", "remove", "usually-uncountable")]
    )
    assert entry.markers == {"countable"}
    [entry] = apply_corrections("life", "noun", [entry], [corr("life", "noun", "marker", "set", "uncountable")])
    assert entry.markers == {"countable", "uncountable"}
    assert entry.forms == life.forms


def test_every_entry_of_as_many_senses_is_corrected():
    sun = [
        Entry("sun", "noun", frozenset(), (("suns", P),)),
        Entry("sun", "noun", frozenset(), (("sun", P),)),
    ]
    out = apply_corrections("sun", "noun", sun, [corr("sun", "noun", "plural", "set", "suns")])
    assert [entry.forms for entry in out] == [(("suns", P),), (("suns", P),)]


def test_a_set_on_a_missing_entry_creates_it():
    [entry] = apply_corrections("zzyzzx", "noun", [], [corr("zzyzzx", "noun", "plural", "set", "zzyzzxes")])
    assert entry == Entry("zzyzzx", "noun", frozenset(), (("zzyzzxes", P),))
    [entry] = apply_corrections("zzyzzx", "noun", [], [corr("zzyzzx", "noun", "marker", "set", "uncountable")])
    assert entry == Entry("zzyzzx", "noun", frozenset({"uncountable"}), ())


def test_a_remove_on_a_missing_entry_creates_nothing():
    assert apply_corrections("zzyzzx", "noun", [], [corr("zzyzzx", "noun", "plural", "remove", "x")]) == []


def test_corrections_of_other_words_are_ignored():
    assert apply_corrections("cruel", "adj", [CRUEL], [corr("kind")]) == [CRUEL]


def kinds(rows, entries):
    by_key = {(entry.word, entry.pos): [] for entry in entries}
    for entry in entries:
        by_key[(entry.word, entry.pos)].append(entry)
    return [(f.kind, f.correction.value) for f in check_corrections(rows, lambda w, p: by_key.get((w, p), []))]


def test_a_correction_that_changes_something_is_only_pending():
    assert kinds([corr()], [CRUEL]) == [("pending", "crueler")]
    assert kinds([corr(report="https://example.org/r")], [CRUEL]) == []


def test_a_row_the_source_already_agrees_with_is_stale():
    assert kinds([corr(value="cruelish", report="https://example.org/r")], [CRUEL]) == [
        ("stale", "cruelish")
    ]
    only = Entry("cruel", "adj", frozenset(), (("crueller", C),))
    assert kinds([corr(action="set", value="crueller")], [only]) == [
        ("stale", "crueller"),
        ("pending", "crueller"),
    ]


def test_each_row_is_checked_on_its_own():
    # The second row would change nothing after the first, but does alone.
    rows = [corr(value="crueler"), corr(value="crueller")]
    assert [kind for kind, _ in kinds(rows, [CRUEL])] == ["pending", "pending"]


def test_a_set_on_a_missing_entry_is_added():
    rows = [corr("zzyzzx", "noun", "plural", "set", "zzyzzxes", "https://example.org/r")]
    assert kinds(rows, [CRUEL]) == [("added", "zzyzzxes")]


def test_a_remove_on_a_missing_entry_is_stale():
    rows = [corr("zzyzzx", "noun", "plural", "remove", "zzyzzxes", "https://example.org/r")]
    assert kinds(rows, [CRUEL]) == [("stale", "zzyzzxes")]


def test_a_set_in_another_case_is_an_error():
    muslim = Entry("Muslim", "noun", frozenset(), (("Muslims", P),))
    rows = [corr("muslim", "noun", "plural", "set", "muslims", "https://example.org/r")]
    assert kinds(rows, [muslim]) == [("case", "muslims")]


W_HEADER = "word\tclass\tcollective\tfeminine\tmasculine\tgenders\tnote\n"


def test_a_witty_noun_is_read(tmp_path):
    rows = read_witty(
        write(
            tmp_path,
            W_HEADER
            + "Mitarbeiter\tperson\tMitarbeitende;Mitarbeiterschaft\t\t\t\tcollectives from the rules\n"
            + "ingénieur\tperson\t\tingénieure\t\tfeminine;masculine\tingénieure over ingénieuse\n",
        )
    )
    noun = rows["ingénieur"]
    assert (noun.noun_class, noun.feminine, noun.masculine, noun.genders) == (
        "person",
        "ingénieure",
        None,
        {"masculine", "feminine"},
    )
    assert rows["Mitarbeiter"].collective == ("Mitarbeitende", "Mitarbeiterschaft")
    assert rows["Mitarbeiter"].feminine is None


def test_an_empty_class_leaves_it_to_the_sources(tmp_path):
    rows = read_witty(write(tmp_path, W_HEADER + "x\t\tXe\t\t\t\tnote\n"))
    assert rows["x"].noun_class is None


@pytest.mark.parametrize(
    "row",
    [
        "x\tpeople\t\t\t\t\tnote\n",  # unknown class
        "x\tperson\t\t\t\t\t\n",  # no note
        "x\t\t\t\t\t\tnote\n",  # nothing but a note
        "x\t\t\t\t\tplural\tnote\n",  # unknown gender
        "x\t\tA;;B\t\t\t\tnote\n",  # an empty collective
        "x\t\t\tX:e\t\t\tnote\n",  # a reserved character
        "x\tperson\t\t\t\tnote\n",  # a missing column
        "x \tperson\t\t\t\t\tnote\n",  # a space after the word
        "x\tperson\tA; B\t\t\t\tnote\n",  # a space in a list
    ],
)
def test_an_invalid_witty_row_names_its_line(tmp_path, row):
    path = write(tmp_path, W_HEADER + row)
    with pytest.raises(ValueError, match=r"xx\.tsv:2: "):
        read_witty(path)


def test_witty_rows_are_sorted_and_unique(tmp_path):
    row = "x\tperson\t\t\t\t\tnote\n"
    path = write(tmp_path, W_HEADER + row + row)
    with pytest.raises(ValueError, match=r"xx\.tsv:3: "):
        read_witty(path)
    path = write(tmp_path, W_HEADER + row.replace("x", "y", 1) + row)
    with pytest.raises(ValueError, match=r"xx\.tsv:3: "):
        read_witty(path)


def test_no_witty_file_means_no_rows(tmp_path):
    assert read_witty(tmp_path / "xx.tsv") == {}


def test_a_correction_of_a_capitalised_word_the_api_never_reaches_fails():
    # The API looks a capitalised word up in lower case first: a correction
    # of "Black" changes nothing while "black" has an entry.
    black = Entry("black", "noun", frozenset(), (("blacks", frozenset({"plural"})),))
    capital = Entry("Black", "noun", frozenset(), (("Blacks", frozenset({"plural"})),))
    row = corr("Black", "noun", "plural", "set", "Black people")
    assert ("shadowed", "Black people") in kinds([row], [black, capital])
    assert ("shadowed", "Black people") not in kinds([row], [capital])


def test_an_unknown_tag_or_marker_fails():
    known = {"adj": ({"comparative", "superlative"}, {"not-comparable"})}

    def found(row):
        return [
            f.kind
            for f in check_corrections([row], lambda w, p: [CRUEL] if (w, p) == ("cruel", "adj") else [], known)
        ]

    assert "unknown" in found(corr(field="comparitive", action="set", value="crueller"))
    assert "unknown" in found(corr(field="marker", action="set", value="uncountible"))
    assert "unknown" not in found(corr(field="comparative", action="set", value="crueller"))
    assert "unknown" not in found(corr(field="marker", action="set", value="not-comparable"))
