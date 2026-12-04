"""The comparison of the rule editor's noun tables with the merged word data
(bin/compare_rule_tables.py)."""

from bin.compare_rule_tables import Difference, compare


def kinds(differences):
    return {(d.word, d.column): d.kind for d in differences}


def test_a_matching_row_is_same():
    rows = [{"base_form": "teacher", "plural": "teachers", "ner": "person"}]
    found = compare("en", rows, lambda word: {"plural": "teachers"}, lambda word: "person")
    assert kinds(found) == {("teacher", "plural"): "same", ("teacher", "ner"): "same"}


def test_a_misspelt_table_value_is_different():
    rows = [{"base_form": "cuisinier", "female_form": "cuisnière", "ner": "person"}]
    found = compare("fr", rows, lambda word: {"female_form": "cuisinière"}, lambda word: "person")
    assert Difference("cuisinier", "female_form", "cuisnière", "cuisinière", "different") in found


def test_misc_matches_abstract():
    rows = [{"base_form": "année", "ner": "misc"}]
    assert kinds(compare("fr", rows, lambda word: None, lambda word: "abstract")) == {("année", "ner"): "same"}


def test_organization_matches_group():
    rows = [{"base_form": "company", "ner": "organization"}]
    assert kinds(compare("en", rows, lambda word: None, lambda word: "group")) == {("company", "ner"): "same"}


def test_a_value_only_one_side_has():
    rows = [{"base_form": "corps", "plural": "", "female_form": "x", "ner": "thing"}]
    found = kinds(compare("fr", rows, lambda word: {"plural": "corps", "female_form": None}, lambda word: None))
    assert found == {
        ("corps", "plural"): "merged only",
        ("corps", "female_form"): "table only",
        ("corps", "ner"): "table only",
    }


def test_a_word_no_source_has_is_missing():
    rows = [{"base_form": "xyzzy", "plural": "xyzzies", "ner": "person"}]
    assert kinds(compare("en", rows, lambda word: None, lambda word: None)) == {("xyzzy", "*"): "missing"}


def test_table_values_are_trimmed():
    rows = [{"base_form": "teacher ", "plural": " teachers", "ner": "person"}]
    found = kinds(compare("en", rows, lambda word: {"plural": "teachers"}, lambda word: "person"))
    assert found == {("teacher", "plural"): "same", ("teacher", "ner"): "same"}
