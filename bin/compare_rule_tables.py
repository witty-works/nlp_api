"""Compare the rule editor's noun tables with the merged word data.

For every row of rules_englishnoun, rules_germannoun and rules_frenchnoun
in database/dump.sql, compares each column the API reads with what the API
would take from the word data for a noun the table lacks (english_forms,
german_forms, french_forms), and the table's ner with the noun's merged
class (app/noun_classes.py). Writes one TSV per language and prints the
counts per column and kind. The output is not committed; it is the basis
for sorting the tables' values before the API stops reading them.

    uv run python -m bin.compare_rule_tables OUT_DIR

Collective nouns are not compared: only the tables have them, and Witty's
files take them over as they are.
"""

import argparse
import collections
import csv
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

TABLES = {"en": "rules_englishnoun", "de": "rules_germannoun", "fr": "rules_frenchnoun"}
COLUMNS = {
    # plural_2 is a second plural the data does not single out.
    "en": ["plural"],
    "de": [
        "gender_1",
        "sg_nom",
        "sg_acc",
        "sg_dat",
        "sg_gen",
        "pl_nom",
        "pl_acc",
        "pl_dat",
        "pl_gen",
        "sg_dat_2",
        "sg_gen_2",
        "female_form",
        "male_form",
    ],
    "fr": ["gender_1", "gender_2", "plural", "female_form", "male_form"],
}
# The table's ner against the merged classes that mean the same.
NER_CLASSES = {
    "person": {"person"},
    "group": {"group"},
    # Not group: a group word is a person word, an organization is not.
    "organization": {"organization"},
    "location": {"location"},
    "misc": {"abstract"},
    "thing": {"thing"},
    "animal": {"animal"},
}


@dataclass(frozen=True)
class Difference:
    word: str
    column: str
    table: str | None
    merged: str | None
    kind: str


def _value(text) -> str | None:
    text = (text or "").strip()
    return text or None


def compare(
    lang: str,
    table_rows: list[dict],
    row_of: Callable[[str], dict | None],
    class_of: Callable[[str], str | None],
) -> list[Difference]:
    """Each compared column of each table row: ``same``, ``different``,
    ``table only`` or ``merged only``; a word for which the merged data has
    neither a row nor a class is one ``missing`` difference."""
    differences = []
    for row in table_rows:
        word = _value(row.get("base_form"))
        if word is None:
            continue
        merged_row = row_of(word)
        merged_class = class_of(word)
        if merged_row is None and merged_class is None:
            differences.append(Difference(word, "*", None, None, "missing"))
            continue
        for column in COLUMNS[lang]:
            if column not in row:
                continue
            table = _value(row[column])
            merged = _value((merged_row or {}).get(column))
            differences.append(Difference(word, column, table, merged, _kind(table, merged, table == merged)))
        if "ner" in row:
            table = _value(row["ner"])
            same = table is not None and merged_class in NER_CLASSES.get(table, {table})
            differences.append(Difference(word, "ner", table, merged_class, _kind(table, merged_class, same)))
    return differences


def _kind(table, merged, same: bool) -> str:
    if table is None and merged is None or same:
        return "same"
    if merged is None:
        return "table only"
    if table is None:
        return "merged only"
    return "different"


def _merged(lang: str) -> tuple[Callable[[str], dict | None], Callable[[str], str | None]]:
    from app.english_forms import noun_plural
    # As the API (app/db.py): a French noun the table lacks gets a row only
    # where it names a person.
    from app.french_forms import person_declension as french_declension
    from app.german_forms import declension as german_declension
    from app.models import BasicWordType
    from app.word_forms import word_forms

    data = word_forms(lang)
    if lang == "en":

        def row_of(word):
            plural = noun_plural(word) if data.entries(word, "noun") else None
            return {"plural": plural} if plural else None

    elif lang == "de":

        def row_of(word):
            return german_declension(word, BasicWordType.NOUN)

    else:
        row_of = french_declension
    # As the API looks nouns up for its person check: in lower case
    # (WordForms.noun_classes).
    classes = data.noun_classes()
    return row_of, lambda word: classes.get(word.lower())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--dump", type=Path, default=Path("database/dump.sql"))
    args = parser.parse_args()
    db = sqlite3.connect(":memory:")
    db.executescript(args.dump.read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    for lang, table in TABLES.items():
        cursor = db.execute(f"SELECT * FROM {table} ORDER BY base_form")
        names = [description[0] for description in cursor.description]
        rows = [dict(zip(names, values)) for values in cursor]
        differences = compare(lang, rows, *_merged(lang))
        with open(args.out / f"{lang}.tsv", "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, delimiter="\t", lineterminator="\n")
            writer.writerow(["word", "column", "table", "merged", "kind"])
            for d in differences:
                if d.kind != "same":
                    writer.writerow([d.word, d.column, d.table or "", d.merged or "", d.kind])
        counts = collections.Counter((d.column, d.kind) for d in differences)
        print(f"{lang}: {len(rows)} rows, {counts[('*', 'missing')]} no source has")
        for column in [*COLUMNS[lang], "ner"]:
            line = "  ".join(f"{kind} {counts[(column, kind)]}" for kind in ("same", "different", "table only", "merged only"))
            print(f"  {column:12} {line}")


if __name__ == "__main__":
    main()
