"""The list bin/unruled_slurs_report.py writes for the rule editors: words
Wiktionary marks as slurs or insults that no active rule has as its lemma."""

import csv
import gzip
import importlib.util
import json
import pathlib

REPORT = pathlib.Path(__file__).parents[1] / "bin" / "unruled_slurs_report.py"


def load():
    spec = importlib.util.spec_from_file_location("unruled_slurs_report", REPORT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


report = load()


def entry(word, *senses, lang="en", pos="noun", categories=()):
    return {
        "word": word,
        "pos": pos,
        "lang_code": lang,
        "senses": list(senses),
        "categories": list(categories),
    }


def sense(gloss, tags=(), categories=()):
    return {"glosses": [gloss], "tags": list(tags), "categories": list(categories)}


def extract(tmp_path, *entries):
    path = tmp_path / "extract.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for item in entries:
            f.write(json.dumps(item) + "\n")
    return path


def rows_of(path, lang, rules=frozenset()):
    return report.candidates(report.marked(path, lang), rules)


def words(rows):
    return [row["word"] for row in rows]


def test_an_english_slur_without_a_rule_is_listed(tmp_path):
    path = extract(
        tmp_path,
        entry("crow", sense("A black person.", ["ethnic", "offensive", "slur"])),
    )
    [row] = rows_of(path, "en")
    assert row["word"] == "crow"
    assert row["markers"] == "ethnic, offensive, slur"
    assert row["definition"] == "A black person."
    assert row["form_of"] == ""
    assert row["wiktionary"] == "https://en.wiktionary.org/wiki/crow"


def test_a_word_with_a_rule_is_not_listed(tmp_path):
    path = extract(tmp_path, entry("Crow", sense("A black person.", ["slur"])))
    assert rows_of(path, "en", {"crow"}) == []


def test_only_the_specific_english_markers_count(tmp_path):
    # "derogatory" also covers plain negative words.
    path = extract(tmp_path, entry("cat", sense("A spiteful person.", ["derogatory"])))
    assert rows_of(path, "en") == []


def test_an_english_slur_category_counts(tmp_path):
    gringo = sense(
        "A foreigner.", categories=[{"name": "English ethnic slurs", "kind": "other"}]
    )
    [row] = rows_of(extract(tmp_path, entry("gringo", gringo)), "en")
    assert row["markers"] == "English ethnic slurs"


def test_a_french_insult_counts_by_its_category(tmp_path):
    path = extract(
        tmp_path,
        entry(
            "thon",
            sense("Personne laide.", ["familiar"], ["Insultes en français"]),
            lang="fr",
        ),
        entry("bavard", sense("Qui parle trop.", ["pejorative"]), lang="fr"),
    )
    [row] = rows_of(path, "fr")
    assert row["word"] == "thon"
    assert row["markers"] == "Insultes en français"
    assert row["wiktionary"] == "https://fr.wiktionary.org/wiki/thon"


def test_a_french_insult_category_on_the_whole_entry_counts(tmp_path):
    # Wiktionnaire puts "Insultes en français québécois" only on entries.
    path = extract(
        tmp_path,
        entry(
            "niaiseux",
            sense("Niais."),
            lang="fr",
            categories=["Insultes en français québécois"],
        ),
        entry(
            "catin",
            sense("Prostituée.", ["vulgar"]),
            lang="fr",
            categories=["Insultes en français"],
        ),
    )
    rows = rows_of(path, "fr")
    assert words(rows) == ["catin", "niaiseux"]
    assert rows[0]["definition"] == "Prostituée."
    assert rows[1]["markers"] == "Insultes en français québécois"


def test_german_takes_the_broader_derogatory_marker(tmp_path):
    path = extract(
        tmp_path,
        entry("Schreiberling", sense("Schriftsteller.", ["derogatory"]), lang="de"),
    )
    [row] = rows_of(path, "de")
    assert row["markers"] == "derogatory"
    assert row["wiktionary"] == "https://de.wiktionary.org/wiki/Schreiberling"


def test_german_raw_markers_count_but_not_plain_vulgarity(tmp_path):
    path = extract(
        tmp_path,
        entry(
            "Hornochse",
            {"glosses": ["dummer Mensch"], "raw_tags": ["Schimpfwort"]},
            lang="de",
        ),
        entry(
            "Assi",
            {
                "glosses": ["asozialer Mensch"],
                "raw_tags": ["umgangssprachlich, abwertend"],
            },
            lang="de",
        ),
        entry(
            "Kacke",
            {"glosses": ["Kot"], "raw_tags": ["umgangssprachlich, derb"]},
            lang="de",
        ),
    )
    rows = rows_of(path, "de")
    assert words(rows) == ["Assi", "Hornochse"]
    assert rows[0]["markers"] == "umgangssprachlich, abwertend"


def test_entries_of_other_languages_are_skipped(tmp_path):
    path = extract(
        tmp_path, entry("crow", sense("A black person.", ["slur"]), lang="fr")
    )
    assert rows_of(path, "en") == []


def test_an_entry_with_an_affix_part_of_speech_is_skipped(tmp_path):
    path = extract(
        tmp_path, entry("tard", sense("A stupid person.", ["offensive"]), pos="suffix")
    )
    assert rows_of(path, "en") == []


def test_a_word_written_as_an_affix_is_skipped(tmp_path):
    path = extract(tmp_path, entry("-tard", sense("A stupid person.", ["offensive"])))
    assert rows_of(path, "en") == []


def test_one_row_per_word_with_all_its_parts_of_speech(tmp_path):
    path = extract(
        tmp_path,
        entry("spaz", sense("A clumsy person.", ["offensive"])),
        entry("spaz", sense("To act clumsily.", ["offensive", "slur"]), pos="verb"),
        entry("spaz", sense("A spasm.")),
    )
    [row] = rows_of(path, "en")
    assert row["pos"] == "noun verb"
    assert row["markers"] == "offensive, slur"
    assert row["definition"] == "A clumsy person."


def test_the_specific_gloss_of_a_nested_definition_is_shown(tmp_path):
    nested = {
        "glosses": ["Terms relating to people.", "An angry person."],
        "tags": ["offensive"],
    }
    [row] = rows_of(extract(tmp_path, entry("cat", nested)), "en")
    assert row["definition"] == "An angry person."


def test_a_form_names_the_word_it_is_a_form_of(tmp_path):
    negros = sense("Pluriel de négro.", ["offensive"])
    negros["form_of"] = [{"word": "négro"}]
    [row] = rows_of(extract(tmp_path, entry("négros", negros, lang="fr")), "fr")
    assert row["form_of"] == "négro"


def test_malformed_entries_and_fields_are_skipped(tmp_path):
    path = extract(
        tmp_path,
        ["not", "an", "entry"],
        {
            "word": "x",
            "pos": ["noun"],
            "lang_code": "en",
            "senses": [sense("X.", ["slur"])],
        },
        entry(
            "y",
            "not a sense",
            {
                "glosses": ["Y."],
                "tags": {"slur": 1},
                "categories": [None, {"name": None}],
            },
        ),
        entry("z", {"glosses": "An insult", "tags": ["slur"]}),
    )
    [row] = rows_of(path, "en")
    assert row["word"] == "z"
    assert row["definition"] == ""


def test_rule_lemmas_are_the_active_ones_of_the_language_in_lower_case(tmp_path):
    dump = tmp_path / "dump.sql"
    dump.write_text(
        'CREATE TABLE "rules_rule" ("id" integer, "language" varchar, "lemma" varchar, "is_active" bool);\n'
        "INSERT INTO \"rules_rule\" VALUES(1,'en','Window Licker',1);\n"
        "INSERT INTO \"rules_rule\" VALUES(2,'en','spaz',0);\n"
        "INSERT INTO \"rules_rule\" VALUES(3,'de','Spast',1);\n",
        encoding="utf-8",
    )
    assert report.rule_lemmas(dump, "en") == {"window licker"}


def test_written_cells_hold_no_tabs_and_start_no_formula(tmp_path):
    rows = [
        {
            "word": "x",
            "pos": "noun",
            "markers": "slur",
            "definition": '=HYPERLINK("http://example.invalid")\tand\nmore',
            "form_of": "",
            "wiktionary": "https://en.wiktionary.org/wiki/x",
        }
    ]
    out = tmp_path / "en.tsv"
    report.write(rows, out)
    with out.open(encoding="utf-8", newline="") as f:
        [header, line] = list(csv.reader(f, delimiter="\t"))
    assert header == list(report.COLUMNS)
    assert line[3] == '\'=HYPERLINK("http://example.invalid") and more'


def test_formulas_behind_whitespace_or_in_fullwidth_are_escaped():
    assert report.cell("\t=1+1") == "'=1+1"
    assert report.cell("\x0b@SUM(A1)") == "'@SUM(A1)"
    assert report.cell("＝1+1") == "'＝1+1"
    assert report.cell("-tard") == "'-tard"
    assert report.cell("plain text") == "plain text"


def test_an_entry_category_shows_a_sense_with_a_hint_or_none(tmp_path):
    # The category sits on the page, so the first sense may be a neutral one.
    path = extract(
        tmp_path,
        entry(
            "mongol",
            sense("Qui a rapport avec la Mongolie."),
            sense("Personne stupide.", ["pejorative"]),
            lang="fr",
            pos="adj",
            categories=["Insultes en français québécois"],
        ),
        entry(
            "cave",
            {"glosses": ["Creux."], "form_of": [{"word": "caver"}]},
            lang="fr",
            pos="verb",
            categories=["Insultes en français québécois"],
        ),
    )
    rows = rows_of(path, "fr")
    assert [(r["word"], r["definition"], r["form_of"]) for r in rows] == [
        ("cave", "", ""),
        ("mongol", "Personne stupide.", ""),
    ]


def test_a_german_note_that_denies_the_marker_does_not_count(tmp_path):
    wildschuetz = {
        "glosses": ["Wilderer"],
        "raw_tags": ["ursprüngliche Bedeutung, nicht pejorativ"],
    }
    path = extract(tmp_path, entry("Wildschütz", wildschuetz, lang="de"))
    assert rows_of(path, "de") == []


def test_a_spelling_variant_names_its_word(tmp_path):
    variant = sense("Alternative form of spaz.", ["offensive"])
    variant["alt_of"] = [{"word": "spaz"}]
    [row] = rows_of(extract(tmp_path, entry("spazz", variant)), "en")
    assert row["form_of"] == "spaz"
