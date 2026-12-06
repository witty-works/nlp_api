"""German nouns and compound splitting on German Wiktionary's nouns
(app/german_compounds.py), in place of the german-nouns package."""

import pytest

from app.german_compounds import GermanNouns


@pytest.fixture(scope="module")
def nouns():
    return GermanNouns()


def test_a_noun_and_its_forms_are_known(nouns):
    assert "Kunde" in nouns
    assert "kunden" in nouns
    assert "Mitarbeitern" in nouns
    assert "zzyzzx" not in nouns


def test_a_counterpart_is_a_noun_of_its_own(nouns):
    # "Kundin" is an entry; it is not a form of "Kunde".
    assert nouns.lemmas("Kundin") == ["Kundin"]


@pytest.mark.parametrize(
    "word, parts",
    [
        ("Vermögensbildung", ["Vermögen", "Bildung"]),
        ("Stammkunde", ["Stamm", "Kunde"]),
        # The longest noun at the end first.
        ("Bergbauingenieur", ["Berg", "Bauingenieur"]),
        ("Krankenhäuser", ["Haus"]),
        ("Konzernverantwortlicher", ["Konzern", "Verantwortliche"]),
        # A word the data lacks before a known noun.
        ("Zzyzzxkunde", ["Kunde"]),
    ],
)
def test_a_compound_splits_into_nouns(nouns, word, parts):
    assert nouns.parse_compound(word)[-len(parts):] == parts


def test_a_word_of_its_own_does_not_end_in_another(nouns):
    # "Sekunde" is no compound of "Kunde": "Se" is no part.
    assert nouns.parse_compound("Sekunde") == ["Sekunde"]


def test_a_word_without_a_known_part_gives_nothing(nouns):
    assert nouns.parse_compound("Zzyzzx") == []


@pytest.mark.parametrize("word", ["Schülerin", "Professorin", "Chemikerin"])
def test_short_nouns_and_acronyms_are_no_parts(nouns, word):
    # "Ri" (a Japanese measure) and "RI" are nouns, but no part of these.
    assert "Ri" not in nouns.parse_compound(word)
    assert all(len(part) > 2 for part in nouns.parse_compound(word))


@pytest.mark.parametrize(
    "word, last",
    [("Bearbeiterin", "Arbeiterin"), ("Abdichter", "Dichter")],
)
def test_a_word_the_data_lacks_ends_in_its_longest_noun(nouns, word, last):
    assert nouns.parse_compound(word)[-1] == last


def test_a_known_word_does_not_split_into_unknown_parts(nouns):
    assert nouns.parse_compound("Angriff") == ["Angriff"]


def test_a_short_part_must_name_a_person(nouns):
    # "Sin" is a noun, but "Podcastsin" is no compound with it; "Rat" names
    # persons ("Stadtrat", "Rätin").
    assert nouns.parse_compound("Podcastsin") == []
    assert nouns.parse_compound("Zzyzzxrat")[-1] == "Rat"


def test_a_word_of_many_overlapping_nouns_splits_quickly(nouns):
    # Every "hausfrau" also ends in "frau": without remembering what it has
    # split, the splitter tried each combination, and one made-up word in a
    # request held the worker for hours.
    import time

    for word in ("Xq" + "hausfrau" * 7, "Xq" + "hausfrau" * 20):
        start = time.perf_counter()
        nouns.parse_compound(word)
        assert time.perf_counter() - start < 1, word
